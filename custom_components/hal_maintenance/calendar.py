"""Project service records into a read-only calendar with stable event IDs."""

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .entity import MaintenanceEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ServiceCalendar(entry.runtime_data, "history")])


class ServiceCalendar(MaintenanceEntity, CalendarEntity):
    _attr_translation_key = "history"

    @property
    def event(self):
        # Completed maintenance has no upcoming occurrence.
        return None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self.journal.signal, self._refresh)
        )

    @callback
    def _refresh(self, _):
        self.async_update_event_listeners()

    async def async_get_events(self, hass, start_date, end_date):
        events = []
        for r in self.journal.records:
            at = datetime.fromisoformat(r["occurred_at"])
            end = at + timedelta(minutes=1)
            if at >= end_date or end <= start_date:
                continue
            lines = [r["model"]]
            if r.get("meter_m3") is not None:
                lines.append(f"{r['meter_m3']} m³")
            if "salt_kg" in r:
                lines.append(f"{r['salt_kg']} kg")
            lines.append(r["note"])
            summary = f"{self.journal.entry.title} · {r['action'].replace('_', ' ')}"
            events.append(
                CalendarEvent(
                    start=at,
                    end=end,
                    summary=summary,
                    description="\n".join(filter(None, lines)),
                    uid=r["id"],
                )
            )
        return events
