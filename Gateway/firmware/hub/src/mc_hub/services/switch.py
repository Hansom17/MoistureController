"""Plain Zigbee on/off devices used as a pump (a Sonoff water valve or smart plug on a pump).

Such a device has no firmware of ours: no configuration, no sample counter, no command acks. The hub treats it as a
device with one pump slot (slot 0) and
  - sends `{"state": "ON", "on_time": s}` and `{"state": "OFF"}`; the hub's own timer (`due_off`) ends every run, the
    `on_time` is only a backup for a hub that dies mid-run (not every valve firmware honours it),
  - reads the command lifecycle from the reported `state` (ON = running, OFF = done),
  - enforces the run limit itself, and switches OFF what runs past it (also what somebody switched on by hand).
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mc_hub.db.models import Command, Device

from .effects import Effects

BOARD = "zb-switch"
SLOT = 0
DEFAULT_MAX_RUN_S = 120
OFF_GRACE_S = 5              # a pump switched on by hand: past the run limit before the hub switches it off
OFF_RESEND_S = 15
LOW_PCT, CRITICAL_PCT = 20, 10   # the valve reports its battery in percent
MANUAL_MAX_S = 3600          # the longest a valve is held open from the app
DEFAULT_OPEN_S = 600
DEFAULT_TTL_S = 120          # a plain switch has no device-side expiry: a late start of the pump is worse than none


def is_switch(d: Device | None) -> bool:
    return d is not None and d.board == BOARD


def is_switch_entry(e: dict) -> bool:
    """A Zigbee2MQTT device-list entry that exposes a binary `state` with ON/OFF (a `switch` or a plain binary)."""
    def binary_state(x: dict) -> bool:
        return x.get("property") == "state" and x.get("value_on", "ON") == "ON" and x.get("type") in (None, "binary")

    for x in (e.get("definition") or {}).get("exposes") or []:
        if x.get("type") == "switch" and any(binary_state(f) for f in x.get("features") or []):
            return True
        if binary_state(x) and x.get("type") == "binary":
            return True
    return False


def adopt(d: Device) -> None:
    """Give the device the one pump slot it stands for; the hub, not the device, holds its limits."""
    d.board = BOARD
    d.reported_config = {"slots": [{"slot": SLOT, "module": "pump", "port": "ON/OFF", "max_run_s": DEFAULT_MAX_RUN_S,
                                    "min_pause_s": 0, "active_high": True}]}


def max_run_s(d: Device) -> int:
    from .commands import HARD_LIMIT_S  # commands imports this module
    for sl in (d.reported_config or {}).get("slots", []):
        if sl.get("slot") == SLOT:
            return min(int(sl.get("max_run_s", DEFAULT_MAX_RUN_S)), HARD_LIMIT_S)
    return DEFAULT_MAX_RUN_S


def is_on(d: Device) -> bool:
    return bool(((d.slots or {}).get(str(SLOT)) or {}).get("raw"))


def battery_state(pct: int) -> str:
    return "critical" if pct <= CRITICAL_PCT else "low" if pct <= LOW_PCT else "ok"


def run_payload(c: Command) -> dict:
    """The /set payload for a command to a switch."""
    if c.action == "pump.run":
        return {"state": "ON", "on_time": int((c.args or {})["seconds"])}
    if c.action in ("pump.stop", "cmd.cancel"):
        return {"state": "OFF"}
    raise ValueError(c.action)


async def apply_state(s: AsyncSession, fx: Effects, now: int, d: Device, on: bool, attrs: dict | None = None) -> None:
    """A reported state: remember it and move the commands of the device along."""
    from .commands import command_view
    prev = (d.slots or {}).get(str(SLOT)) or {}
    changed = bool(prev.get("raw")) != on or not prev
    d.slots = {**(d.slots or {}), str(SLOT): {"type": "pump", "value": 1 if on else 0, "raw": 1 if on else 0,
                                              "error": "ok", "ts": now if changed else prev.get("ts", now)}}
    if attrs:
        d.diagnostics = {**(d.diagnostics or {}), **attrs}
    cmds = (await s.execute(select(Command).where(
        Command.device_id == d.id, Command.action.in_(("pump.run", "pump.stop", "cmd.cancel")),
        Command.status.in_(("queued", "delivered", "cancelling"))))).scalars().all()
    for c in cmds:
        before = c.status
        if on:
            if c.action == "pump.run" and c.status == "queued" and c.sent_at is not None:
                c.status, c.delivered_at = "delivered", now
                c.ends_at = now + int(c.args["seconds"])
        else:
            if c.action == "pump.run" and c.status == "delivered":
                c.status, c.finished_at = "done", now
            elif c.action == "pump.run" and c.status == "cancelling":
                c.status, c.finished_at = "cancelled", now
            elif c.action in ("pump.stop", "cmd.cancel") and c.status == "queued" and c.sent_at is not None:
                c.status, c.finished_at = "done", now
        if c.status != before:
            c.updated_at = now
            fx.emit("command", command_view(c))
    fx.kick(d.id)


async def due_off(s: AsyncSession, now: int, d: Device) -> bytes | None:
    """The hub's run timer: the `/set` payload that switches the pump off now, or None.

    The hub, not the valve, ends a run: it sends OFF when the run's time is up (the time starts when ON is sent, and
    restarts when the valve confirms ON). It also ends what no command started (somebody switched it on by hand) once
    the run limit has passed. An OFF that is not confirmed is repeated every OFF_RESEND_S."""
    slot = (d.slots or {}).get(str(SLOT))
    if slot is None:
        return None                      # no state seen yet: nothing to switch off
    runs = (await s.execute(select(Command).where(
        Command.device_id == d.id, Command.action == "pump.run", Command.status.in_(("queued", "delivered")),
        Command.sent_at.is_not(None)))).scalars().all()
    over = any(c.ends_at is not None and now >= c.ends_at for c in runs)
    if not over and not runs and is_on(d):
        over = now >= slot.get("ts", now) + max_run_s(d) + OFF_GRACE_S
    if not over or now - slot.get("off_sent_at", 0) < OFF_RESEND_S:
        return None
    d.slots = {**d.slots, str(SLOT): {**slot, "off_sent_at": now}}
    return b'{"state":"OFF"}'
