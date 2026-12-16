"""Start real HA Core against a private, disposable configuration."""

from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from homeassistant import bootstrap, config_entries, loader
from homeassistant.auth import auth_manager_from_config
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component


@pytest.fixture
async def hass(tmp_path, monkeypatch):
    async with core(tmp_path, monkeypatch) as instance:
        yield instance


@asynccontextmanager
async def core(tmp_path, monkeypatch):
    monkeypatch.setattr("ifaddr.get_adapters", lambda: [])
    if not (tmp_path / "custom_components").exists():
        (tmp_path / "custom_components").symlink_to(
            Path(__file__).resolve().parents[1] / "custom_components",
            target_is_directory=True,
        )
    instance = HomeAssistant(str(tmp_path))
    instance.config.skip_pip = True
    loader.async_setup(instance)
    instance.config_entries = config_entries.ConfigEntries(instance, {})
    await loader.async_get_custom_components(instance)
    assert await bootstrap.async_load_base_functionality(instance)
    instance.auth = await auth_manager_from_config(instance, [], [])
    try:
        assert await async_setup_component(instance, "homeassistant", {})
        assert await async_setup_component(
            instance, "calendar", {"http": {"server_host": ["127.0.0.1"]}}
        )
        yield instance
    finally:
        await instance.async_block_till_done()
        await instance.async_stop(force=True)
