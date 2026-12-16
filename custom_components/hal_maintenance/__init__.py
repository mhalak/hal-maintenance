"""HAL Maintenance, local service history for Home Assistant."""

import probatio as vol
from homeassistant.const import Platform
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .journal import Journal
from .model import ACTIONS

DOMAIN = "hal_maintenance"
PLATFORMS = [Platform.SENSOR, Platform.CALENDAR, Platform.EVENT, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass, config):
    def lookup(call):
        key = call.data["equipment"]
        for entry in hass.config_entries.async_entries(DOMAIN):
            if (
                entry.unique_id == key
                and (journal := getattr(entry, "runtime_data", None))
                and journal.active
            ):
                return journal
        raise ServiceValidationError("Unknown or unavailable equipment ID.")

    async def record(call):
        if not call.data["confirm"]:
            raise ServiceValidationError("Confirm the service record first.")
        saved = await lookup(call).record(call.data)
        if call.return_response:
            return {"record": dict(saved)}
        return None

    async def history(call):
        return {"records": [dict(r) for r in lookup(call).records]}

    common = {vol.Required("equipment"): cv.slug}
    async_register_admin_service(
        hass,
        DOMAIN,
        "record",
        record,
        schema=vol.Schema(
            {
                **common,
                vol.Required("action"): vol.In(sorted(set().union(*ACTIONS.values()))),
                vol.Required("confirm"): bool,
                vol.Optional("meter_m3"): vol.Coerce(float),
                vol.Optional("salt_kg"): vol.Coerce(float),
                vol.Optional("occurred_at"): cv.datetime,
                vol.Optional("note"): vol.All(str, vol.Length(max=500)),
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        "history",
        history,
        schema=vol.Schema(common),
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass, entry):
    journal = Journal(hass, entry)
    await journal.load()
    entry.runtime_data = journal
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    journal = entry.runtime_data
    async with journal.lock:
        journal.active = False
        ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
        journal.active = not ok
        return ok
