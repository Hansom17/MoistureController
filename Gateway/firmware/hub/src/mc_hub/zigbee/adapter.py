"""Zigbee2MQTT state JSON -> normalized messages (Gateway/specs.md 7.5)."""
import re

from .messages import CmdAck, ConfigState, Event, SlotReading, Status, SwitchState, Telemetry

SLOT = re.compile(r"^slot(\d)_(type|value|raw|error)$")
# what a Zigbee valve (Sonoff SWV) reports besides its state -> the key it is kept under in the device's diagnostics
VALVE_ATTRS = {"battery": "battery_pct", "valve_abnormal_state": "valve_state", "child_lock": "child_lock",
               "real_time_irrigation_duration": "run_min", "real_time_irrigation_volume": "volume_l",
               "actual_irrigation_amount": "session_volume_l", "hour_irrigation_duration": "hour_min",
               "hour_irrigation_volume": "hour_volume_l", "valve_alarm_settings": "alarm_settings",
               "24_hours_records": "rec_24h", "30_days_records": "rec_30d", "180_days_records": "rec_6m"}
RESETTABLE = ("actual_irrigation_amount",)      # reported as null when a new run starts: that clears the old value
DIAG = ("uptime_s", "boot_reason", "reset_count", "rejoin_count", "last_error", "free_heap",
        "wake_reason", "awake_ms", "poll_fail_count", "next_wake_s")


def normalize(p: dict) -> list:
    out: list = []
    if "seq" in p and p["seq"] is not None:
        slots: dict[int, dict] = {}
        for k, v in p.items():
            m = SLOT.match(k)
            if m:
                slots.setdefault(int(m.group(1)), {})[m.group(2)] = v
        readings = [
            SlotReading(slot=i, type=str(d.get("type", "empty")), value=d.get("value"),
                        raw=d.get("raw"), error=str(d.get("error", "ok")))
            for i, d in sorted(slots.items()) if d.get("type") not in (None, "empty")
        ]
        out.append(Telemetry(seq=int(p["seq"]), boot_id=p.get("boot_id"), slots=readings,
                             voltage_mv=p.get("voltage_mv"), linkquality=p.get("linkquality"),
                             batt_mv=p.get("batt_mv"), batt_state=p.get("batt_state")))
    elif "linkquality" in p and len(p) <= 2:
        out.append(Telemetry(seq=-1, boot_id=None, slots=[], voltage_mv=p.get("voltage_mv"),
                             linkquality=p.get("linkquality")))
    if "status" in p and isinstance(p["status"], str):
        out.append(Status(status=p["status"], safe_reason=p.get("safe_reason"), fast_mode=bool(p.get("fast_mode")),
                          board=p.get("board"), interface=p.get("interface"), config_schema=p.get("config_schema"),
                          diagnostics={k: p[k] for k in DIAG if k in p}))
    ev = p.get("event")
    if isinstance(ev, dict) and "n" in ev and "code" in ev:
        out.append(Event(n=int(ev["n"]), code=str(ev["code"]), slot=ev.get("slot"), arg=ev.get("arg")))
    ack = p.get("cmd_ack")
    if isinstance(ack, dict) and "n" in ack and "cmd_id" in ack:
        out.append(CmdAck(n=int(ack["n"]), cmd_id=int(ack["cmd_id"]), state=str(ack.get("state", "")),
                          reason=str(ack.get("reason", "none")), ends_in_s=ack.get("ends_in_s")))
    if p.get("state") in ("ON", "OFF"):
        out.append(SwitchState(on=p["state"] == "ON", linkquality=p.get("linkquality"),
                               attrs={VALVE_ATTRS[k]: p[k] for k in VALVE_ATTRS if p.get(k) is not None or (k in RESETTABLE and k in p)}))
    if "cfg_rev" in p and p["cfg_rev"] is not None:
        out.append(ConfigState(cfg_rev=int(p["cfg_rev"]), cfg_result=p.get("cfg_result"), cfg_error=p.get("cfg_error")))
    return out


def is_newer_u16(new: int, old: int | None) -> bool:
    """Serial-number arithmetic for the module's 16-bit sample counter."""
    if old is None:
        return True
    d = (new - old) % 65536
    return 1 <= d < 32768
