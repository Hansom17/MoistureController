"""A plain Zigbee on/off device (Sonoff valve or plug) used as a pump."""
from sqlalchemy import select

from mc_hub.db.models import Command

from .conftest import add_device, sent

IEEE = "0x00124b00aa01"


def switch_entry(interview="SUCCESSFUL"):
    return {"ieee_address": IEEE, "friendly_name": IEEE, "type": "Router", "supported": True,
            "interview_state": interview, "model_id": "SWV",
            "definition": {"model": "SWV", "vendor": "SONOFF", "exposes": [
                {"type": "switch", "features": [{"type": "binary", "property": "state", "value_on": "ON",
                                                  "value_off": "OFF"}]}]}}


async def commands(rig):
    async with rig.sessions() as s:
        return (await s.execute(select(Command).order_by(Command.created_at, Command.id))).scalars().all()


async def ready_switch(rig):
    dev = await add_device(rig, entry=switch_entry())
    await rig.z2m.state(dev, {"state": "OFF", "linkquality": 90})
    await rig.api.settle()
    plant = (await rig.api.request("plant_create", {"name": "Basil", "pump": {"device_id": dev, "slot": 0}}))["body"]["plant"]
    return dev, plant


async def test_switch_joins_as_a_pump_without_configuration(rig):
    dev = await add_device(rig, entry=switch_entry())
    d = rig.api.state["state/devices"][0]
    assert d["status"] == "ready" and d["board"] == "zb-switch"
    assert d["reported_config"]["slots"][0]["module"] == "pump" and d["config_sync"] == "in_sync"
    await rig.z2m.state(dev, {"state": "OFF", "linkquality": 90})
    await rig.api.settle()
    d = rig.api.state["state/devices"][0]
    assert d["status"] == "online" and d["link_quality"] == 90
    res = await rig.api.request("device_config_put", {"device_id": dev, "base_rev": 0, "config": {"slots": []}})
    assert res["error"]["type"] == "conflict"
    res = await rig.api.request("device_action", {"device_id": dev, "action": "reboot"})
    assert res["error"]["type"] == "validation"


async def test_water_runs_timed_on_and_follows_the_reported_state(rig):
    dev, plant = await ready_switch(rig)
    res = await rig.api.request("water", {"plant_id": plant["id"], "seconds": 20}, role="member")
    assert res["body"]["command"]["status"] == "queued"
    assert sent(rig, dev)[-1] == {"state": "ON", "on_time": 20}
    await rig.z2m.state(dev, {"state": "ON"})
    await rig.api.settle()
    c = (await commands(rig))[0]
    assert c.status == "delivered" and c.ends_at == int(rig.clock.now()) + 20
    rig.clock.advance(20)
    await rig.z2m.state(dev, {"state": "OFF"})
    await rig.api.settle()
    assert (await commands(rig))[0].status == "done"
    assert len(sent(rig, dev)) == 1                         # never resent


async def test_limits_and_stop(rig):
    dev, plant = await ready_switch(rig)
    res = await rig.api.request("water", {"plant_id": plant["id"], "seconds": 999}, role="member")
    assert res["error"]["type"] == "safety_limit"
    res = await rig.api.request("water", {"plant_id": plant["id"], "seconds": 60}, role="member")
    cmd = res["body"]["command"]
    await rig.z2m.state(dev, {"state": "ON"})
    await rig.api.settle()
    await rig.api.request("command_cancel", {"command_id": cmd["id"]})
    assert sent(rig, dev)[-1] == {"state": "OFF"}
    await rig.z2m.state(dev, {"state": "OFF"})
    await rig.api.settle()
    assert {c.action: c.status for c in await commands(rig)} == {"pump.run": "cancelled", "pump.stop": "done"}


async def test_the_hub_ends_the_run(rig):
    dev, plant = await ready_switch(rig)
    await rig.api.request("water", {"plant_id": plant["id"], "seconds": 10}, role="member")
    await rig.z2m.state(dev, {"state": "ON"})
    await rig.api.settle()
    rig.clock.advance(9)
    await rig.hub.tick(); await rig.api.settle()
    assert sent(rig, dev)[-1] == {"state": "ON", "on_time": 10}
    rig.clock.advance(1)                                    # the end of the run: the hub switches it off itself
    await rig.hub.tick(); await rig.api.settle()
    assert sent(rig, dev)[-1] == {"state": "OFF"}
    n = len(sent(rig, dev))
    await rig.hub.tick(); await rig.api.settle()
    assert len(sent(rig, dev)) == n                         # not repeated before the pause


async def test_a_pump_switched_on_by_hand_is_limited_too(rig):
    dev, _ = await ready_switch(rig)
    await rig.z2m.state(dev, {"state": "ON"})
    await rig.api.settle()
    rig.clock.advance(100)
    await rig.hub.tick(); await rig.api.settle()
    assert [p for p in sent(rig, dev) if p == {"state": "OFF"}] == []
    rig.clock.advance(30)
    await rig.hub.tick(); await rig.api.settle()
    assert sent(rig, dev)[-1] == {"state": "OFF"}


async def test_the_timer_runs_even_when_on_is_never_confirmed(rig):
    dev, plant = await ready_switch(rig)
    await rig.api.request("water", {"plant_id": plant["id"], "seconds": 10}, role="member")
    rig.clock.advance(10)                                   # the valve never reported ON (a sleepy device)
    await rig.hub.tick(); await rig.api.settle()
    assert sent(rig, dev)[-1] == {"state": "OFF"}
    n = len(sent(rig, dev))
    rig.clock.advance(5)
    await rig.hub.tick(); await rig.api.settle()
    assert len(sent(rig, dev)) == n                         # an unconfirmed OFF waits before it is repeated
    rig.clock.advance(11)
    await rig.hub.tick(); await rig.api.settle()
    assert len(sent(rig, dev)) == n + 1


async def test_valve_statistics_and_battery_are_kept(rig):
    dev = await add_device(rig, entry=switch_entry())
    await rig.z2m.state(dev, {"state": "OFF", "linkquality": 90, "battery": 8, "valve_abnormal_state": "normal",
                              "real_time_irrigation_volume": 12.5, "real_time_irrigation_duration": 3})
    await rig.api.settle()
    d = rig.api.state["state/devices"][0]
    assert d["diagnostics"] == {"battery_pct": 8, "valve_state": "normal", "volume_l": 12.5, "run_min": 3, "closes_at": None}
    assert d["battery"]["percent"] == 8 and d["battery"]["state"] == "critical" and d["battery"]["present"]
    assert sorted(a["kind"] for a in rig.api.state["state/alerts_open"]) == ["battery_critical", "battery_low"]
    await rig.z2m.state(dev, {"state": "OFF", "battery": 90})
    await rig.api.settle()
    assert rig.api.state["state/alerts_open"] == []


async def test_open_and_close_from_the_device_page(rig):
    dev, _ = await ready_switch(rig)
    res = await rig.api.request("device_action", {"device_id": dev, "action": "open", "seconds": 1800}, role="member")
    assert res["body"]["command"]["status"] == "queued"
    assert sent(rig, dev)[-1] == {"state": "ON", "on_time": 1800}
    await rig.z2m.state(dev, {"state": "ON"})
    await rig.api.settle()
    assert (await commands(rig))[0].status == "delivered"
    assert rig.api.state["state/devices"][0]["diagnostics"]["closes_at"] == int(rig.clock.now()) + 1800
    rig.clock.advance(300)
    await rig.hub.tick(); await rig.api.settle()
    assert sent(rig, dev)[-1] == {"state": "ON", "on_time": 1800}          # held open, no timer ran out
    res = await rig.api.request("device_action", {"device_id": dev, "action": "close"}, role="member")
    assert sent(rig, dev)[-1] == {"state": "OFF"}
    await rig.z2m.state(dev, {"state": "OFF"})
    await rig.api.settle()
    assert {c.action: c.status for c in await commands(rig)} == {"pump.run": "done", "pump.stop": "done"}
    assert rig.api.state["state/devices"][0]["diagnostics"]["closes_at"] is None


async def test_open_is_limited_to_an_hour(rig):
    dev, _ = await ready_switch(rig)
    res = await rig.api.request("device_action", {"device_id": dev, "action": "open", "seconds": 7200}, role="member")
    assert res["error"]["type"] == "safety_limit"
    res = await rig.api.request("device_action", {"device_id": dev, "action": "open"}, role="member")
    assert sent(rig, dev)[-1] == {"state": "ON", "on_time": 600}           # the default


def gets(rig, dev):
    import json
    return [json.loads(p) for t, p in rig.broker.log if t == f"zigbee2mqtt/{dev}/get"]


async def test_the_hub_polls_the_valve(rig):
    dev, plant = await ready_switch(rig)
    await rig.hub.tick(); await rig.api.settle()
    first = gets(rig, dev)
    assert len(first) == 1 and {"battery", "valve_alarm_settings", "real_time_irrigation_volume"} <= set(first[0])
    rig.clock.advance(60)
    await rig.hub.tick(); await rig.api.settle()
    assert len(gets(rig, dev)) == 1                         # idle: once an hour
    await rig.api.request("water", {"plant_id": plant["id"], "seconds": 100}, role="member")
    await rig.z2m.state(dev, {"state": "ON"})
    await rig.api.settle()
    await rig.hub.tick(); await rig.api.settle()
    assert set(gets(rig, dev)[-1]) == {"state", "real_time_irrigation_duration", "real_time_irrigation_volume",
                                       "irrigation_schedule_status"}
    n = len(gets(rig, dev))
    rig.clock.advance(5)
    await rig.hub.tick(); await rig.api.settle()
    assert len(gets(rig, dev)) == n                         # running: every 15 s
    rig.clock.advance(11)
    await rig.hub.tick(); await rig.api.settle()
    assert len(gets(rig, dev)) == n + 1
    await rig.z2m.state(dev, {"state": "OFF"})
    await rig.api.settle()
    rig.clock.advance(15)
    await rig.hub.tick(); await rig.api.settle()
    assert len(gets(rig, dev)) == n + 2                     # one more look after it stopped
    rig.clock.advance(15)
    await rig.hub.tick(); await rig.api.settle()
    assert len(gets(rig, dev)) == n + 2


async def test_the_water_of_the_run_resets_with_the_next_run(rig):
    dev, plant = await ready_switch(rig)
    await rig.api.request("water", {"plant_id": plant["id"], "seconds": 10}, role="member")
    await rig.z2m.state(dev, {"state": "ON"})
    await rig.z2m.state(dev, {"state": "ON", "actual_irrigation_amount": 4.5, "real_time_irrigation_volume": 4})
    await rig.api.settle()
    assert rig.api.state["state/devices"][0]["diagnostics"]["session_volume_l"] == 4.5
    await rig.z2m.state(dev, {"state": "OFF", "actual_irrigation_amount": 4.5})
    await rig.api.settle()
    rig.clock.advance(700)
    await rig.api.request("water", {"plant_id": plant["id"], "seconds": 10}, role="member")
    await rig.z2m.state(dev, {"state": "ON", "actual_irrigation_amount": None})
    await rig.api.settle()
    diag = rig.api.state["state/devices"][0]["diagnostics"]
    assert diag["session_volume_l"] is None and diag["volume_l"] is None


async def test_history_is_requested_and_kept(rig):
    dev, _ = await ready_switch(rig)
    await rig.api.request("installation_set", {"timezone": "Europe/Berlin"})
    res = await rig.api.request("valve_history", {"device_id": dev, "range": "24_hours"}, role="member")
    assert res["body"] == {}
    req = sent(rig, dev)[-1]["read_swvzf_records"]
    assert req["type"] == "24_hours" and req["time_start"].endswith(("+01:00", "+02:00")) and req["time_end"] > req["time_start"]
    assert (await rig.api.request("valve_history", {"device_id": dev, "range": "week"}))["error"]["type"] == "validation"
    rec = [{"duration": 5, "volume": 12, "start": "2026-12-07T10:00:00+01:00", "end": "2026-12-07T11:00:00+01:00"}]
    await rig.z2m.state(dev, {"state": "OFF", "24_hours_records": rec})
    await rig.api.settle()
    assert rig.api.state["state/devices"][0]["diagnostics"]["rec_24h"] == rec


async def test_alarm_settings_are_validated_and_written_whole(rig):
    dev, _ = await ready_switch(rig)
    full = {"enable_alarm_water_shortage": True, "enable_alarm_water_leak": True,
            "enable_water_shortage_auto_close": False, "alarm_water_shortage_duration": 5, "alarm_water_leak_duration": 2}
    res = await rig.api.request("valve_alarms", {"device_id": dev, "settings": {"enable_alarm_water_leak": True}})
    assert res["error"]["type"] == "validation"             # nothing reported yet, so a partial change is refused
    res = await rig.api.request("valve_alarms", {"device_id": dev, "settings": {**full, "alarm_water_leak_duration": 9}})
    assert res["error"]["type"] == "validation"
    res = await rig.api.request("valve_alarms", {"device_id": dev, "settings": full})
    assert sent(rig, dev)[-1] == {"valve_alarm_settings": full}
    await rig.z2m.state(dev, {"state": "OFF", "valve_alarm_settings": full})
    await rig.api.settle()
    await rig.api.request("valve_alarms", {"device_id": dev, "settings": {"enable_water_shortage_auto_close": True}})
    assert sent(rig, dev)[-1]["valve_alarm_settings"] == {**full, "enable_water_shortage_auto_close": True}


async def test_valve_alarms_raise_and_clear_alerts(rig):
    dev, _ = await ready_switch(rig)
    await rig.z2m.state(dev, {"state": "OFF", "valve_abnormal_state": "water_shortage,fail_safe"})
    await rig.api.settle()
    assert sorted(a["kind"] for a in rig.api.state["state/alerts_open"]) == ["valve_fail_safe", "valve_water_shortage"]
    await rig.z2m.state(dev, {"state": "OFF", "valve_abnormal_state": "normal"})
    await rig.api.settle()
    assert rig.api.state["state/alerts_open"] == []
