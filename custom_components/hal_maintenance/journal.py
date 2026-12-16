"""Durable per-equipment journal. Publish only verified commits."""

import asyncio
from datetime import datetime
from math import isfinite
from pathlib import Path

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.exceptions import (
    ConfigEntryError,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .model import ACTIONS, make_record, meter_value


class Journal:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.key = entry.unique_id
        self.cfg = {**entry.data, **entry.options}
        self.signal = f"hal_maintenance.{self.key}"
        self.store = Store(hass, 1, self.signal, private=True, atomic_writes=True)
        self.lock = asyncio.Lock()
        self.records = []
        self._committed = None
        self.active = True

    async def load(self):
        path = Path(self.store.path)
        existing = await self.hass.async_add_executor_job(
            lambda: path.exists() or any(path.parent.glob(path.name + ".corrupt.*"))
        )
        data = await self.store.async_load()
        if data is None and not existing:
            return
        try:
            if data["kind"] != self.cfg["kind"] or not isinstance(
                data["records"], list
            ):
                raise ValueError
            ids = set()
            for record in data["records"]:
                if (
                    not record["id"]
                    or record["id"] in ids
                    or not isinstance(record["note"], str)
                    or not isinstance(record["model"], str)
                    or record["action"] not in ACTIONS[self.cfg["kind"]]
                    or datetime.fromisoformat(record["occurred_at"]).tzinfo is None
                ):
                    raise ValueError
                ids.add(record["id"])
                reading = record.get("meter_m3")
                if reading is not None and (not isfinite(reading) or reading < 0):
                    raise ValueError
                if record["action"] == "salt_refilled" and (
                    not isfinite(record["salt_kg"]) or record["salt_kg"] <= 0
                ):
                    raise ValueError
            self._committed = data
            self.records = sorted(data["records"], key=lambda r: r["occurred_at"])
        except (ValueError, TypeError, KeyError) as err:
            raise ConfigEntryError(
                "Invalid history or equipment type mismatch. Check the saved journal and restore a backup if needed."
            ) from err

    def meter(self):
        if (entity := self.cfg.get("meter")) and (
            state := self.hass.states.get(entity)
        ):
            return meter_value(
                state.state, state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
            )
        return None

    async def record(self, data):
        async with self.lock:
            if not self.active or self.hass.is_stopping:
                raise HomeAssistantError(
                    "Equipment is unloading. Try again after startup."
                )
            now = dt_util.now()
            if "occurred_at" in data and data["occurred_at"].tzinfo is None:
                data = {
                    **data,
                    "occurred_at": data["occurred_at"].replace(tzinfo=now.tzinfo),
                }
            try:
                new = make_record(self.cfg, data, now, self.meter())
            except ValueError as err:
                raise ServiceValidationError(str(err)) from err
            records = sorted([*self.records, new], key=lambda r: r["occurred_at"])
            payload = {"kind": self.cfg["kind"], "records": records}
            # Store can log an I/O failure without raising it to the caller.
            if await self.store.async_load() != self._committed:
                raise HomeAssistantError(
                    "Stored journal changed. Verify the history and reload this entry before writing."
                )
            await self.store.async_save(payload)
            if await self.store.async_load() != payload:
                raise HomeAssistantError(
                    "Could not verify the saved journal. Check disk and backups."
                )
            self._committed = payload
            self.records = records
            async_dispatcher_send(self.hass, self.signal, new)
            return new
