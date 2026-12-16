"""Usage and most recent service."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.util import dt as dt_util

from .entity import MaintenanceEntity
from .model import snapshot


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([MaintenanceSensor(entry.runtime_data)])


class MaintenanceSensor(MaintenanceEntity, SensorEntity):
    _attr_name = None

    def __init__(self, journal):
        super().__init__(journal, "status")
        if journal.cfg["kind"] == "filter":
            self._attr_native_unit_of_measurement = "%"
            self._attr_icon = "mdi:air-filter"
        else:
            self._attr_icon = "mdi:tools"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        j = self.journal
        self.async_on_remove(
            async_dispatcher_connect(self.hass, j.signal, self._refresh)
        )
        if meter := j.cfg.get("meter"):
            self.async_on_remove(
                async_track_state_change_event(self.hass, [meter], self._refresh)
            )
        if j.cfg["kind"] == "filter":
            self.async_on_remove(
                async_track_time_change(
                    self.hass, self._refresh, hour=0, minute=0, second=0
                )
            )
        self._calculate()

    @callback
    def _refresh(self, _):
        self._calculate()
        self.async_write_ha_state()

    def _calculate(self):
        j = self.journal
        attrs = snapshot(j.cfg, j.records, dt_util.now(), j.meter())
        self._attr_native_value = attrs.pop("value")
        self._attr_extra_state_attributes = {"equipment": j.key, **attrs}
