"""Periodic work (Gateway/specs.md 9.2, 11): command expiry, late devices, sender retries."""
import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mc_hub.clock import Clock
from mc_hub.db.models import Command, Device

from . import alerts, power, switch
from .commands import command_view
from .effects import Effects
from .views import alert_view, device_view

LATE_AFTER_REPORTS = 3
DEFAULT_REPORT_INTERVAL_S = 300
ZIGBEE_DOWN_ALERT_S = 300
EXPIRY_GRACE_S = 30
NO_FINAL_ACK_S = 60
JOIN_RETRIES = 2
JOIN_RETRY_PAUSE_S = 30
BACKUP_EVERY_S = 86400


class Jobs:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], clock: Clock, topics, join, backup=None) -> None:
        self.sessions, self.clock, self.topics, self.join, self.backup = sessions, clock, topics, join, backup
        self.join_retries: dict[str, int] = {}
        self.last_backup_at: float | None = None
        self.zigbee_down_since: float | None = None
        self.polled: dict[str, list] = {}       # switch device id -> [time of the last poll, was on at that poll]

    @property
    def zigbee_up(self) -> bool:
        return self.zigbee_down_since is None

    def bridge_state(self, state: str) -> None:
        if state == "online":
            self.zigbee_down_since = None
        elif self.zigbee_down_since is None:
            self.zigbee_down_since = self.clock.now()

    async def tick(self) -> Effects:
        fx = Effects()
        now = int(self.clock.now())
        async with self.sessions() as s:
            await self._zigbee_alert(s, fx, now)
            await self._join(s, fx, now)
            await self._expire(s, fx, now)
            if self.zigbee_up:        # a silent device proves nothing while Zigbee2MQTT is down
                await self._late(s, fx, now)
                await self._switches_off(s, fx, now)
                self._poll_switches(await self._switch_devices(s), fx, now)
            for did in await self._devices_with_work(s):
                fx.kick(did)
            await s.commit()
        return fx

    async def _join(self, s: AsyncSession, fx: Effects, now: int) -> None:
        if self.join.expired(now):
            self.join.close()
            fx.emit("join", dict(self.join.state)); fx.touch("join")
        # a failed interview is retried twice with a pause, then the device stays join_failed
        for d in (await s.execute(select(Device).where(Device.deleted_at.is_(None)))).scalars():
            if d.status != "join_failed":
                if d.status in ("ready", "online"):
                    self.join_retries.pop(d.id, None)
                continue
            since = d.updated_at          # set when the interview failed
            if self.join_retries.get(d.id, 0) < JOIN_RETRIES and now - since >= JOIN_RETRY_PAUSE_S and self.zigbee_up:
                self.join_retries[d.id] = self.join_retries.get(d.id, 0) + 1
                d.status, d.updated_at = "joining", now
                fx.publish(self.topics.request("device/interview"), json.dumps({"id": d.ieee}).encode())
                fx.emit("device", device_view(d)); fx.touch("devices")

    async def nightly_backup(self, now: int) -> None:
        if self.backup is None or not (self.last_backup_at is None or now - self.last_backup_at >= BACKUP_EVERY_S):
            return
        self.last_backup_at = now
        try:
            await self.backup.run(now)
        except Exception:
            import logging
            logging.getLogger("mc_hub.jobs").exception("nightly backup failed")

    async def _zigbee_alert(self, s: AsyncSession, fx: Effects, now: int) -> None:
        if self.zigbee_down_since is not None and now - self.zigbee_down_since > ZIGBEE_DOWN_ALERT_S:
            a, new = await alerts.open_alert(s, now, "zigbee_offline", "installation", "zigbee2mqtt", "Zigbee",
                                             severity="critical")
            if new:
                fx.emit("alert", alert_view(a)); fx.touch("alerts_open")
                fx.notify("Zigbee2MQTT or the coordinator is not reachable", [], "alert", alert_kind="zigbee_offline")
        elif self.zigbee_down_since is None:
            for a in await alerts.resolve_alerts(s, now, "zigbee_offline", "installation", "zigbee2mqtt"):
                fx.emit("alert", alert_view(a)); fx.touch("alerts_open")

    async def _expire(self, s: AsyncSession, fx: Effects, now: int) -> None:
        rows = (await s.execute(select(Command).where(
            Command.status.in_(("queued", "cancelling", "delivered"))))).scalars().all()
        for c in rows:
            new = reason = None
            if c.status in ("queued", "cancelling"):
                if (c.sent_at is None and now >= c.exp) or (c.sent_at is not None and now > c.exp + EXPIRY_GRACE_S):
                    new, reason = "expired", "expired"
            elif c.ends_at is not None and now > c.ends_at + NO_FINAL_ACK_S:
                new, reason = "failed", "no_final_ack"
            if new is None:
                continue
            c.status, c.reason, c.finished_at, c.updated_at = new, reason, now, now
            fx.emit("command", command_view(c))
            if new == "failed" and c.action == "pump.run":
                d = await s.get(Device, c.device_id)
                a, opened = await alerts.open_alert(s, now, "command_failed", "command", c.id,
                                                    (d.name or d.id) if d else c.device_id, detail={"reason": reason})
                if opened:
                    fx.emit("alert", alert_view(a)); fx.touch("alerts_open")
                    fx.notify(f"Watering failed: {reason}", [], "alert", alert_kind="command_failed")

    @staticmethod
    async def _switch_devices(s: AsyncSession) -> list[Device]:
        return list((await s.execute(select(Device).where(Device.board == switch.BOARD, Device.deleted_at.is_(None),
                                                          Device.status.in_(("ready", "online", "late"))))).scalars())

    def _poll_switches(self, devices: list[Device], fx: Effects, now: int) -> None:
        """Ask a valve for its figures: often while it runs (and once after), otherwise every hour."""
        for d in devices:
            last, was_on = self.polled.get(d.id, [0, False])
            on = switch.is_on(d)
            if on or was_on:
                due, asks = now - last >= switch.ACTIVE_POLL_S, switch.ACTIVE_GET
            else:
                due, asks = now - last >= switch.IDLE_POLL_S, switch.IDLE_GET
            if due:
                self.polled[d.id] = [now, on]
                fx.publish(self.topics.get(d.id), json.dumps(asks).encode())

    async def _switches_off(self, s: AsyncSession, fx: Effects, now: int) -> None:
        """The run timer of the pumps behind plain switches (see switch.due_off)."""
        for d in (await s.execute(select(Device).where(Device.board == switch.BOARD,
                                                       Device.deleted_at.is_(None)))).scalars():
            payload = await switch.due_off(s, now, d)
            if payload is not None:
                fx.publish(self.topics.set(d.id), payload)

    async def _late(self, s: AsyncSession, fx: Effects, now: int) -> None:
        rows = (await s.execute(select(Device).where(Device.status.in_(("online", "sleeping")),
                                                     Device.deleted_at.is_(None)))).scalars()
        for d in rows:
            if switch.is_switch(d):
                continue                # a mains switch reports when it changes; its availability check decides
            limit = LATE_AFTER_REPORTS * (d.report_interval_s or DEFAULT_REPORT_INTERVAL_S)
            if d.last_seen_at is not None and now - d.last_seen_at > limit:
                d.status, d.updated_at = "late", now
                fx.emit("device", device_view(d)); fx.touch("devices")
            elif d.status == "online" and power.is_deep(d) and power.window_closed(d, now, power.SLEEP_AFTER_MARGIN_S):
                d.status, d.updated_at = "sleeping", now     # between two check-ins: asleep, not late
                fx.emit("device", device_view(d)); fx.touch("devices")

    async def _devices_with_work(self, s: AsyncSession) -> set[str]:
        ids = {c.device_id for c in (await s.execute(select(Command).where(Command.status == "queued"))).scalars()}
        for d in (await s.execute(select(Device).where(Device.deleted_at.is_(None), Device.desired_rev > 0))).scalars():
            if d.reported_rev != d.desired_rev and d.rejected_rev != d.desired_rev:
                ids.add(d.id)
        return ids
