"""One independently configurable HA entry per maintainable item."""

from math import isfinite

import probatio as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.util import slugify

from . import DOMAIN
from .model import ACTIONS


def number():
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0, step="any", mode=selector.NumberSelectorMode.BOX
        )
    )


def fields(kind):
    data = {vol.Optional("model"): selector.TextSelector()}
    if kind == "filter":
        data.update(
            {
                vol.Optional("meter"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional("capacity_l"): number(),
                vol.Optional("days"): number(),
            }
        )
    if kind == "softener":
        data[vol.Optional("bag_kg")] = number()
    return vol.Schema(data)


def validate(kind, data):
    if any(
        not isfinite(data[k]) or data[k] <= 0
        for k in ("days", "capacity_l", "bag_kg")
        if k in data
    ):
        return "positive"
    if kind == "filter":
        if not (data.get("days") or data.get("capacity_l")):
            return "limit"
        if data.get("days") and not float(data["days"]).is_integer():
            return "days"
        if bool(data.get("meter")) != bool(data.get("capacity_l")):
            return "meter_pair"
    return None


class MaintenanceFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MaintenanceOptions()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            self.name = user_input["name"].strip()
            self.kind = user_input["kind"]
            key = slugify(self.name)
            if key and len(key) <= 64 and self.kind in ACTIONS:
                await self.async_set_unique_id(key)
                self._abort_if_unique_id_configured()
                return await self.async_step_details()
            errors["base"] = "name"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("name"): selector.TextSelector(),
                    vol.Required("kind", default="filter"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=list(ACTIONS), translation_key="kind"
                        )
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_details(self, user_input=None):
        errors = {}
        if user_input is not None:
            if err := validate(self.kind, user_input):
                errors["base"] = err
            else:
                return self.async_create_entry(
                    title=self.name, data={"kind": self.kind}, options=user_input
                )
        return self.async_show_form(
            step_id="details", data_schema=fields(self.kind), errors=errors
        )


class MaintenanceOptions(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        kind = self.config_entry.data["kind"]
        errors = {}
        if user_input is not None:
            if err := validate(kind, user_input):
                errors["base"] = err
            else:
                return self.async_create_entry(title="", data=user_input)
        schema = self.add_suggested_values_to_schema(
            fields(kind), self.config_entry.options
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
