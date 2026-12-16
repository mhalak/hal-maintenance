from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

D = "hal_maintenance"


async def add(hass, name="Water filter 1", kind="filter", options=None):
    flow = hass.config_entries.flow
    result = await flow.async_init(D, context={"source": SOURCE_USER})
    result = await flow.async_configure(result["flow_id"], {"name": name, "kind": kind})
    assert result["step_id"] == "details"
    result = await flow.async_configure(
        result["flow_id"],
        options
        if options is not None
        else {"days": 180, "capacity_l": 5000, "meter": "sensor.meter"},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.state == ConfigEntryState.LOADED
    return entry


def write(hass, key="water_filter_1", action="replaced", **fields):
    return hass.services.async_call(
        D,
        "record",
        {"equipment": key, "action": action, "confirm": True, **fields},
        blocking=True,
        return_response=True,
    )


def get(hass, key="water_filter_1"):
    return hass.services.async_call(
        D, "history", {"equipment": key}, blocking=True, return_response=True
    )


def meter(hass, value):
    hass.states.async_set("sensor.meter", str(value), {"unit_of_measurement": "m³"})


async def test_real_store(hass):
    meter(hass, 100)
    entry = await add(hass)
    assert len(hass.states.async_all("calendar")) == 1
    assert len(hass.states.async_all("button")) == 1
    result = await write(hass)
    assert result["record"]["meter_m3"] == 100
    meter(hass, 104)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.water_filter_1").state == "80.0"
    assert hass.states.async_all("event")[0].attributes["event_type"] == "replaced"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert (await get(hass))["records"] == [result["record"]]
    assert hass.states.get("sensor.water_filter_1").attributes["status"] == "warning"
    cal = hass.states.async_all("calendar")[0].entity_id
    now = dt_util.utcnow()
    data = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": cal,
            "start_date_time": (now - timedelta(days=1)).isoformat(),
            "end_date_time": (now + timedelta(days=1)).isoformat(),
        },
        blocking=True,
        return_response=True,
    )
    assert "100" in data[cal]["events"][0]["description"]
    with patch.object(entry.runtime_data.store, "async_save"):
        with pytest.raises(HomeAssistantError):
            await write(hass, action="inspected")
    assert len((await get(hass))["records"]) == 1
    await hass.config_entries.async_unload(entry.entry_id)


async def test_four_devices(hass):
    import asyncio

    meter(hass, 120.8)
    entries = [await add(hass, f"Water filter {n}") for n in (1, 2, 3)]
    entries.append(
        await add(hass, "Water softener", "softener", {"bag_kg": 25, "model": "Aqua"})
    )
    assert len(hass.states.async_all("calendar")) == 4
    assert len(hass.states.async_all("button")) == 4
    keys = [e.unique_id for e in entries]
    await asyncio.gather(*(write(hass, k, "installed") for k in keys))
    await asyncio.gather(
        *(write(hass, keys[0], "inspected", note=str(i)) for i in range(5))
    )
    await write(hass, keys[-1], "salt_refilled", salt_kg=10)
    await hass.async_block_till_done()
    assert [len((await get(hass, k))["records"]) for k in keys] == [6, 1, 1, 2]
    assert hass.states.get("sensor.water_softener").attributes["total_salt_kg"] == 10
    for entry in entries:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_confirmation(hass):
    entry = await add(hass, "Softener", "softener", {"bag_kg": 25})
    button = hass.states.async_all("button")[0].entity_id

    async def press():
        await hass.services.async_call(
            "button", "press", {"entity_id": button}, blocking=True
        )

    with patch(
        "custom_components.hal_maintenance.button.monotonic",
        side_effect=[1, 1.5, 35, 38],
    ):
        await press()
        assert hass.states.get(button).attributes["awaiting_confirmation"]
        await press()
        await press()
        assert not (await get(hass, "softener"))["records"]
        await press()
        assert (await get(hass, "softener"))["records"][0]["salt_kg"] == 25
        assert not hass.states.get(button).attributes["awaiting_confirmation"]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_reject_and_backfill(hass):
    entry = await add(hass)
    with pytest.raises(HomeAssistantError):
        await write(hass)
    with pytest.raises(HomeAssistantError):
        await write(hass, confirm=False, meter_m3=0)
    with pytest.raises(HomeAssistantError):
        await write(hass, "unknown")
    assert not (await get(hass))["records"]
    await write(hass, meter_m3=15, occurred_at="2025-01-02 12:00:00")
    await write(hass, meter_m3=10, occurred_at="2024-01-02T12:00:00+01:00")
    meter(hass, 16)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.water_filter_1").attributes["consumed_l"] == 1000
    assert [x["meter_m3"] for x in (await get(hass))["records"]] == [10, 15]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_options(hass):
    entry = await add(hass, "Spare", options={"days": 60})
    await write(hass, "spare", "installed")
    flow = hass.config_entries.options
    result = await flow.async_init(entry.entry_id)
    for data, err in [
        ({}, "limit"),
        ({"days": 2.5}, "days"),
        ({"days": 0}, "positive"),
        ({"capacity_l": 100}, "meter_pair"),
    ]:
        result = await flow.async_configure(result["flow_id"], data)
        assert result["errors"]["base"] == err
    result = await flow.async_configure(result["flow_id"], {"days": 300})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("sensor.spare").attributes["lifetime_days"] == 300
    assert len((await get(hass, "spare"))["records"]) == 1
    await hass.config_entries.async_unload(entry.entry_id)


async def test_service_descriptions(hass):
    from homeassistant.helpers.service import async_get_all_descriptions
    from homeassistant.helpers.translation import async_get_translations

    entry = await add(hass, "Fan", "equipment", {})
    await write(hass, "fan", "serviced", note="Clean")
    desc = await async_get_all_descriptions(hass)
    assert "confirm" in desc[D]["record"]["fields"]
    translations = await async_get_translations(hass, "hr", "config", {D})
    assert "Dodaj opremu" in translations.values()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_bad_store(hass):
    entry = await add(hass)
    await entry.runtime_data.store.async_save({"kind": "filter", "records": [{}]})
    assert not await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state == ConfigEntryState.SETUP_ERROR


async def test_user_flow(hass):
    result = await hass.config_entries.flow.async_init(
        "hal_maintenance", context={"source": SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM


async def test_source_change_and_days(hass):
    meter(hass, 1)
    entry = await add(hass)
    await write(hass)
    hass.states.async_set("sensor.second", "9", {"unit_of_measurement": "m³"})
    flow = hass.config_entries.options
    result = await flow.async_init(entry.entry_id)
    await flow.async_configure(
        result["flow_id"], {"meter": "sensor.second", "capacity_l": 5000}
    )
    await hass.async_block_till_done()
    state = hass.states.get("sensor.water_filter_1")
    assert (
        state.state == "unknown"
        and state.attributes["meter_quality"] == "source_changed"
    )
    await hass.config_entries.async_unload(entry.entry_id)


async def test_duplicate_and_invalid_setup(hass):
    entry = await add(hass)
    flow = hass.config_entries.flow
    result = await flow.async_init(D, context={"source": SOURCE_USER})
    result = await flow.async_configure(
        result["flow_id"], {"name": "Water filter 1", "kind": "filter"}
    )
    assert result["reason"] == "already_configured"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_record_without_response_and_restart_calendar(hass):
    entry = await add(hass, "Omekšivač", "softener", {})
    assert not hass.states.async_all("button")
    await hass.services.async_call(
        D,
        "record",
        {
            "equipment": entry.unique_id,
            "action": "salt_refilled",
            "salt_kg": 12.5,
            "confirm": True,
            "occurred_at": "2020-05-01T10:00:00+02:00",
        },
        blocking=True,
    )
    await write(hass, entry.unique_id, "inspected")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    cal = hass.states.async_all("calendar")[0].entity_id
    data = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": cal,
            "start_date_time": "2020-01-01T00:00:00Z",
            "end_date_time": "2021-01-01T00:00:00Z",
        },
        blocking=True,
        return_response=True,
    )
    assert len(data[cal]["events"]) == 1
    assert "12.5 kg" in data[cal]["events"][0]["description"]
    await hass.config_entries.async_unload(entry.entry_id)
