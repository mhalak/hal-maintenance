"""One device per serviceable item."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import DOMAIN


class MaintenanceEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, journal, suffix):
        self.journal = journal
        self._attr_unique_id = f"{journal.key}:{suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, journal.key)},
            name=journal.entry.title,
            model=journal.cfg.get("model") or journal.cfg["kind"].title(),
        )
