"""Plain Zigbee on/off devices used as a pump (a Sonoff water valve or smart plug on a pump).

Such a device has no firmware of ours: no configuration, no sample counter, no command acks. The hub treats it as a
device with one pump slot (slot 0) and
  - sends `{"state": "ON", "on_time": s}` and `{"state": "OFF"}`; the hub's own timer (`due_off`) ends every run, the
    `on_time` is only a backup for a hub that dies mid-run (not every valve firmware honours it),
  - reads the command lifecycle from the reported `state` (ON = running, OFF = done),
  - enforces the run limit itself, and switches OFF what runs past it (also what somebody switched on by hand).
"""
import datetime as dt
from zoneinfo import ZoneInfo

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


HISTORY = {"24_hours": "rec_24h", "30_days": "rec_30d", "6_months": "rec_6m"}
ALARM_FIELDS = {"enable_alarm_water_shortage": bool, "enable_alarm_water_leak": bool, "enable_water_shortage_auto_close": bool,
                "alarm_water_shortage_duration": (1, 10), "alarm_water_leak_duration": (1, 3)}
ABNORMAL_ALERTS = {"water_shortage": "valve_water_shortage", "water_leakage": "valve_water_leakage",
                   "fail_safe": "valve_fail_safe"}
# what the hub asks the valve for (`/get`): while it runs every few seconds, otherwise now and then
ACTIVE_GET = {"state": "", "real_time_irrigation_duration": "", "real_time_irrigation_volume": "",
              "irrigation_schedule_status": ""}
IDLE_GET = {**ACTIVE_GET, "battery": "", "valve_alarm_settings": "", "hour_irrigation_duration": "",
            "hour_irrigation_volume": ""}
ACTIVE_POLL_S, IDLE_POLL_S = 15, 3600


def history_payload(kind: str, now: int, timezone: str) -> dict:
    """The `/set` payload that makes the valve send its irrigation records for the last day, 30 days or 6 months."""
    if kind not in HISTORY:
        raise ValueError(f"range must be one of {sorted(HISTORY)}")
    end = dt.datetime.fromtimestamp(now, ZoneInfo(timezone))
    if kind == "24_hours":
        end = end.replace(minute=0, second=0, microsecond=0)
        start = end - dt.timedelta(hours=24)
    elif kind == "30_days":
        end = end.replace(hour=0, minute=0, second=0, microsecond=0)
        start = end - dt.timedelta(days=30)
    else:
        end = end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        start = (end - dt.timedelta(days=170)).replace(day=1)
    return {"read_swvzf_records": {"type": kind, "time_start": start.isoformat(timespec="seconds"),
                                   "time_end": end.isoformat(timespec="seconds")}}


def alarm_settings(current: dict | None, new: dict) -> dict:
    """The complete valve_alarm_settings to write: what the valve reports now, changed by `new`; raises ValueError."""
    merged = {**(current or {}), **new}
    out = {}
    for k, rule in ALARM_FIELDS.items():
        v = merged.get(k)
        if v is None:
            raise ValueError("the valve has not reported its alarm settings yet: send all five values")
        if rule is bool:
            if not isinstance(v, bool):
                raise ValueError(f"{k} must be true or false")
        elif isinstance(v, bool) or not isinstance(v, int) or not rule[0] <= v <= rule[1]:
            raise ValueError(f"{k} must be {rule[0]}..{rule[1]} minutes")
        out[k] = v
    return out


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
    if on and not prev.get("raw"):       # a new run: the figures of the last one are history
        d.diagnostics = {**(d.diagnostics or {}), "session_volume_l": None, "volume_l": None, "run_min": None}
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
    # when the hub closes the valve (the app counts down to it); nothing while it is closed or opened by hand
    closes_at = next((c.ends_at for c in cmds if on and c.action == "pump.run" and c.status == "delivered"), None)
    d.diagnostics = {**(d.diagnostics or {}), "closes_at": closes_at}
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
