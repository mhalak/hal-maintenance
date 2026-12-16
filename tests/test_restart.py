"""Fresh HA object and registries against the same directory, without Recorder."""

import pytest
from homeassistant.exceptions import HomeAssistantError

from .conftest import core
from .test_setup import add, get, meter, write


async def test_restart(tmp_path, monkeypatch):
    async with core(tmp_path, monkeypatch) as hass:
        entry = await add(hass)
        saved = await write(hass, occurred_at="2023-02-14T07:30:00+01:00", meter_m3=0)
        assert "recorder" not in hass.config.components
        await hass.config_entries.async_unload(entry.entry_id)
    async with core(tmp_path, monkeypatch) as hass:
        meter(hass, 3)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert (await get(hass))["records"] == [saved["record"]]
        assert hass.states.get("sensor.water_filter_1").attributes["consumed_l"] == 3000
        assert (
            hass.states.get("sensor.water_filter_1").attributes["status"] == "overdue"
        )
        assert "recorder" not in hass.config.components
        await hass.config_entries.async_unload(entry.entry_id)


async def test_changed_store_is_not_overwritten(hass):
    entry = await add(hass)
    await write(hass, meter_m3=100)
    journal = entry.runtime_data
    await journal.store.async_save({"kind": "filter", "records": []})
    with pytest.raises(HomeAssistantError):
        await write(hass, meter_m3=200)
    assert (await journal.store.async_load())["records"] == []
    await hass.config_entries.async_unload(entry.entry_id)
