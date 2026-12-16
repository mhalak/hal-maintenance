"""Two presses confirm a new record. Never command physical equipment."""

from time import monotonic

from homeassistant.components.button import ButtonEntity
from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later

from .entity import MaintenanceEntity


async def async_setup_entry(hass, entry, async_add_entities):
    j = entry.runtime_data
    if j.cfg["kind"] != "softener" or j.cfg.get("bag_kg"):
        async_add_entities([RecordButton(j)])


class RecordButton(MaintenanceEntity, ButtonEntity):
    _armed = None
    _cancel = None

    def __init__(self, journal):
        super().__init__(journal, "button")
        self.action = {
            "filter": "replaced",
            "softener": "salt_refilled",
            "equipment": "serviced",
        }[journal.cfg["kind"]]
        self._attr_translation_key = self.action
        self._attr_extra_state_attributes = {
            "awaiting_confirmation": False,
            "salt_kg": journal.cfg.get("bag_kg"),
        }

    @callback
    def _clear(self, _=None):
        if self._cancel:
            self._cancel()
            self._cancel = None
        self._armed = None
        self._attr_extra_state_attributes = {
            **self._attr_extra_state_attributes,
            "awaiting_confirmation": False,
        }
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self):
        if self._cancel:
            self._cancel()
        await super().async_will_remove_from_hass()

    async def async_press(self):
        now = monotonic()
        if self._armed is None or now - self._armed >= 30:
            if self._cancel:
                self._cancel()
            self._armed = now
            self._cancel = async_call_later(self.hass, 30, self._clear)
            self._attr_extra_state_attributes = {
                **self._attr_extra_state_attributes,
                "awaiting_confirmation": True,
            }
            self.async_write_ha_state()
            return
        if now - self._armed < 2:
            return
        self._clear()
        data = {"action": self.action}
        if self.action == "salt_refilled":
            data["salt_kg"] = self.journal.cfg["bag_kg"]
        await self.journal.record(data)
