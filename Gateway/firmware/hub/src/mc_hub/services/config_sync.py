"""Device configuration revisions (Gateway/specs.md section 10)."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mc_hub.db.models import ConfigRevision, Device
from mc_hub.errors import HubError
from mc_hub.params import CONFIG

from . import alerts, battery, boards
from .effects import Effects
from .views import alert_view

SCALARS = tuple(CONFIG)                      # the device-level attributes, in interface order
DEFAULTS = {k: v["default"] for k, v in CONFIG.items()}
BATTERY_KEYS = ("batt_low_mv", "batt_critical_mv", "batt_cal_permille")
KEPT_KEYS = BATTERY_KEYS + ("power_mode", "poll_interval_ms", "awake_s")   # an editor that does not know them leaves them alone
MODULES = ("moisture", "pump")


def _int(v, name, lo, hi):
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise HubError("validation", detail=f"{name} must be an integer {lo}..{hi}")
    return v


def validate(body: dict, board: dict, current: dict | None = None) -> dict:
    """Returns the normalized configuration (without `rev`); raises validation errors.

    A battery or power value the caller leaves out keeps the one of `current` (the installation's thresholds, the
    calibration and the power mode of the device must not be reset by an editor that does not know them)."""
    base = {k: (current or {}).get(k, DEFAULTS[k]) for k in KEPT_KEYS}
    cfg = {k: _int(body.get(k, base.get(k, c["default"])), k, c["min"], c["max"]) for k, c in CONFIG.items()}
    if cfg["batt_critical_mv"] >= cfg["batt_low_mv"]:
        raise HubError("validation", detail="batt_critical_mv must be below batt_low_mv")
    if cfg["power_mode"] == 2 and (cfg["report_interval_s"] < 30 or cfg["report_interval_s"] <= cfg["awake_s"] + 10):
        raise HubError("validation", detail="deep sleep needs report_interval_s of at least 30 s and more than awake_s + 10")
    ports = {p["id"]: p for p in board["ports"]}
    used_slots: set[int] = set()
    used_ports: set[str] = set()
    slots = []
    for sl in body.get("slots", []):
        n = _int(sl.get("slot"), "slot", 0, 5)
        if n in used_slots:
            raise HubError("validation", detail=f"slot {n} appears twice")
        used_slots.add(n)
        module = sl.get("module")
        if module == "empty":
            continue
        if module not in MODULES:
            raise HubError("validation", detail=f"slot {n}: module must be one of {list(MODULES) + ['empty']}")
        port = sl.get("port")
        if port not in ports:
            raise HubError("validation", detail=f"slot {n}: port {port!r} does not exist on {board['name']}")
        if module not in ports[port]["roles"]:
            raise HubError("validation", detail=f"slot {n}: port {port} cannot be a {module}")
        if port in used_ports:
            raise HubError("validation", detail=f"slot {n}: port {port} is used by another slot")
        used_ports.add(port)
        out = {"slot": n, "module": module, "port": port}
        if module == "moisture":
            out["cal_dry"] = _int(sl.get("cal_dry", 3000), f"slot {n} cal_dry", 0, 4095)
            out["cal_wet"] = _int(sl.get("cal_wet", 1200), f"slot {n} cal_wet", 0, 4095)
            if out["cal_dry"] == out["cal_wet"]:
                raise HubError("validation", detail=f"slot {n}: cal_dry and cal_wet must differ")
            out["samples"] = _int(sl.get("samples", 16), f"slot {n} samples", 1, 64)
        else:
            out["max_run_s"] = _int(sl.get("max_run_s", 60), f"slot {n} max_run_s", 1, 300)
            out["min_pause_s"] = _int(sl.get("min_pause_s", 600), f"slot {n} min_pause_s", 0, 65535)
            out["active_high"] = bool(sl.get("active_high", True))
        slots.append(out)
    cfg["slots"] = sorted(slots, key=lambda x: x["slot"])
    return cfg


async def put(s: AsyncSession, fx: Effects, now: int, d: Device | None, base_rev: int, body: dict,
              created_by: str | None) -> int:
    if d is None or d.deleted_at is not None:
        raise HubError("not_found", "Device not found")
    if d.status in ("joining", "join_failed", "unsupported"):
        raise HubError("device_not_ready", detail=f"device is {d.status}")
    if d.board == "zb-switch":
        raise HubError("conflict", "This device has no configuration", "A plain Zigbee switch is used as it is.")
    board = boards.get(d.board)
    if board is None:
        raise HubError("device_not_ready", detail="the device has not reported a known board yet")
    if base_rev != d.desired_rev:
        raise HubError("conflict", "Configuration changed meanwhile", f"current revision is {d.desired_rev}")
    cfg = validate(body, board, d.desired_config)
    d.desired_rev += 1
    cfg = {"rev": d.desired_rev, **cfg}
    d.desired_config = cfg
    d.rejected_rev = None
    d.config_error = None
    d.updated_at = now
    s.add(ConfigRevision(device_id=d.id, rev=d.desired_rev, kind="desired", body=cfg, created_at=now,
                         created_by=created_by))
    fx.kick(d.id)
    fx.touch("devices")
    return d.desired_rev


def initial(d: Device, now: int, s: AsyncSession, low: int = battery.DEFAULT_LOW_MV,
            critical: int = battery.DEFAULT_CRITICAL_MV) -> None:
    """Revision 1 for a new device: no slots, default intervals, the installation's battery thresholds."""
    cfg = {"rev": 1, **DEFAULTS, "batt_low_mv": low, "batt_critical_mv": critical, "slots": []}
    d.desired_rev, d.desired_config = 1, cfg
    s.add(ConfigRevision(device_id=d.id, rev=1, kind="initial", body=cfg, created_at=now))


async def _adopt_foreign_revision(s: AsyncSession, now: int, d: Device, cfg_rev: int, unknown: bool) -> None:
    """A new device whose untouched initial configuration is at or below the revision its module runs: the module still
    carries the configuration of an earlier life (it was removed while out of reach and never erased itself). The
    hub owns the configuration, so the initial one moves above the module's revision and replaces the old one;
    otherwise the module would refuse it as stale and keep the old slots."""
    if not unknown or d.desired_rev <= 0 or cfg_rev < d.desired_rev:
        return
    first = await s.get(ConfigRevision, (d.id, d.desired_rev))
    if first is None or first.kind != "initial":
        return
    new_rev = cfg_rev + 1
    body = {**first.body, "rev": new_rev}
    s.add(ConfigRevision(device_id=d.id, rev=new_rev, kind="initial", body=body, created_at=now))
    d.desired_rev, d.desired_config = new_rev, body


async def apply_state(s: AsyncSession, fx: Effects, now: int, d: Device, cfg_rev: int, result: str | None,
                      error) -> None:
    """The device reported its configuration state."""
    d.reported_rev = cfg_rev
    rev = await s.get(ConfigRevision, (d.id, cfg_rev))
    d.reported_config = rev.body if rev is not None else None
    await _adopt_foreign_revision(s, now, d, cfg_rev, rev is None)
    if rev is not None and rev.confirmed_at is None and result == "ok":
        rev.confirmed_at, rev.result = now, "ok"
    if result == "rejected" and d.desired_rev > cfg_rev:
        d.rejected_rev = d.desired_rev
        d.config_error = {"raw": error}
        pending = await s.get(ConfigRevision, (d.id, d.desired_rev))
        if pending is not None:
            pending.result, pending.error = "rejected", {"raw": error}
        a, new = await alerts.open_alert(s, now, "config_rejected", "device", d.id, d.name or d.id,
                                         detail={"rev": d.desired_rev, "error": error})
        if new:
            fx.emit("alert", alert_view(a)); fx.touch("alerts_open")
            fx.notify(f"{d.name or d.id}: configuration rejected", [], "alert", alert_kind="config_rejected")
    elif d.reported_rev == d.desired_rev:
        d.config_error = None
        for a in await alerts.resolve_alerts(s, now, "config_rejected", "device", d.id):
            fx.emit("alert", alert_view(a)); fx.touch("alerts_open")
    fx.kick(d.id)


async def push_battery(s: AsyncSession, fx: Effects, now: int, low: int, critical: int, created_by: str | None) -> int:
    """The installation's thresholds become a new revision of every device whose configuration differs."""
    n = 0
    rows = (await s.execute(select(Device).where(Device.deleted_at.is_(None)))).scalars().all()
    for d in rows:
        cfg = d.desired_config
        if not cfg or d.status in ("joining", "join_failed", "unsupported"):
            continue
        if cfg.get("batt_low_mv") == low and cfg.get("batt_critical_mv") == critical:
            continue
        d.desired_rev += 1
        new = {**cfg, "rev": d.desired_rev, "batt_low_mv": low, "batt_critical_mv": critical}
        d.desired_config, d.rejected_rev, d.config_error, d.updated_at = new, None, None, now
        s.add(ConfigRevision(device_id=d.id, rev=d.desired_rev, kind="desired", body=new, created_at=now,
                             created_by=created_by))
        fx.kick(d.id)
        n += 1
    if n:
        fx.touch("devices")
    return n


async def calibrate(s: AsyncSession, fx: Effects, now: int, d: Device | None, measured_mv: int,
                    created_by: str | None) -> int:
    """New `batt_cal_permille` from a multimeter reading (PlantModule/specs.md 6.1.6)."""
    if d is None or d.deleted_at is not None:
        raise HubError("not_found", "Device not found")
    cfg = d.desired_config
    if not cfg:
        raise HubError("device_not_ready", detail="the device has no configuration yet")
    current = int((d.reported_config or cfg).get("batt_cal_permille") or 1000)
    try:
        permille = battery.calibrate_permille(int(d.voltage_mv or 0), current, int(measured_mv))
    except ValueError as e:
        raise HubError("validation", detail=str(e))
    d.desired_rev += 1
    new = {**cfg, "rev": d.desired_rev, "batt_cal_permille": permille}
    d.desired_config, d.rejected_rev, d.config_error, d.updated_at = new, None, None, now
    s.add(ConfigRevision(device_id=d.id, rev=d.desired_rev, kind="desired", body=new, created_at=now,
                         created_by=created_by))
    fx.kick(d.id)
    fx.touch("devices")
    return permille
