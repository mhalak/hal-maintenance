"""Only newly committed actions produce events, including explicit backfills."""

from homeassistant.components.event import EventEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .entity import MaintenanceEntity
from .model import ACTIONS


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([MaintenanceEvent(entry.runtime_data)])


class MaintenanceEvent(MaintenanceEntity, EventEntity):
    _attr_translation_key = "maintenance"

    def __init__(self, journal):
        super().__init__(journal, "event")
        self._attr_event_types = list(ACTIONS[journal.cfg["kind"]])

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self.journal.signal, self._new)
        )

    @callback
    def _new(self, record):
        self._trigger_event(record["action"], dict(record))
        self.async_write_ha_state()
