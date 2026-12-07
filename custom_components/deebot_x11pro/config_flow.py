"""Config flow for Deebot X11 Pro Support."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import CONF_PROFILE, DOMAIN, PROFILE_AUTO
from .hardware import DeebotClientMissing, ProfileError, resolve_profile
from .profiles import PROFILE_ORDER

_LOGGER = logging.getLogger(__name__)

PROFILE_VALUES: list[str] = [PROFILE_AUTO, *PROFILE_ORDER]


def _schema(default: str = PROFILE_AUTO) -> vol.Schema:
    """Dropdown; labels live in ``strings.json`` -> selector.profile."""
    return vol.Schema(
        {
            vol.Required(CONF_PROFILE, default=default): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=PROFILE_VALUES,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key=CONF_PROFILE,
                )
            )
        }
    )


async def _async_validate(hass: HomeAssistant, profile: str) -> dict[str, str]:
    """Return a dict of flow errors for the chosen profile."""
    try:
        await hass.async_add_executor_job(resolve_profile, profile)
    except DeebotClientMissing:
        return {"base": "deebot_client_missing"}
    except ProfileError:
        _LOGGER.warning("Selected profile is unavailable", exc_info=True)
        return {"base": "profile_unavailable"}
    return {}


class DeebotX11ProConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the single setup step."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        selected = (
            user_input.get(CONF_PROFILE, PROFILE_AUTO) if user_input else PROFILE_AUTO
        )

        if user_input is not None:
            errors = await _async_validate(self.hass, selected)
            if not errors:
                resolved = await self.hass.async_add_executor_job(
                    resolve_profile, selected
                )
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Deebot X11 Pro ({resolved.model})",
                    data={CONF_PROFILE: selected},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_schema(selected),
            errors=errors,
            description_placeholders={"device_class": "a6hvwf"},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        return DeebotX11ProOptionsFlow()


class DeebotX11ProOptionsFlow(OptionsFlowWithReload):
    """Change the donor profile later on."""

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = self.config_entry.options.get(CONF_PROFILE, PROFILE_AUTO)

        if user_input is not None:
            current = user_input[CONF_PROFILE]
            errors = await _async_validate(self.hass, current)
            if not errors:
                # OptionsFlowWithReload reloads this entry, which re-registers
                # the class and reloads Ecovacs with the new capabilities.
                return self.async_create_entry(data={CONF_PROFILE: current})

        return self.async_show_form(
            step_id="init",
            data_schema=_schema(current),
            errors=errors,
            description_placeholders={"device_class": "a6hvwf"},
        )
