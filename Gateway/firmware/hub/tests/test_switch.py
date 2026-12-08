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
    assert d["diagnostics"] == {"battery_pct": 8, "valve_state": "normal", "volume_l": 12.5, "run_min": 3}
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
    rig.clock.advance(300)
    await rig.hub.tick(); await rig.api.settle()
    assert sent(rig, dev)[-1] == {"state": "ON", "on_time": 1800}          # held open, no timer ran out
    res = await rig.api.request("device_action", {"device_id": dev, "action": "close"}, role="member")
    assert sent(rig, dev)[-1] == {"state": "OFF"}
    await rig.z2m.state(dev, {"state": "OFF"})
    await rig.api.settle()
    assert {c.action: c.status for c in await commands(rig)} == {"pump.run": "done", "pump.stop": "done"}


async def test_open_is_limited_to_an_hour(rig):
    dev, _ = await ready_switch(rig)
    res = await rig.api.request("device_action", {"device_id": dev, "action": "open", "seconds": 7200}, role="member")
    assert res["error"]["type"] == "safety_limit"
    res = await rig.api.request("device_action", {"device_id": dev, "action": "open"}, role="member")
    assert sent(rig, dev)[-1] == {"state": "ON", "on_time": 600}           # the default
