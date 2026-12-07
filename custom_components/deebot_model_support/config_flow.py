"""Config flow for Deebot Model Support."""

from __future__ import annotations

import logging
import re

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_AUTO_UNKNOWN,
    CONF_DEVICE_CLASS,
    CONF_PROFILE,
    DEFAULT_DEVICE_CLASS,
    DOMAIN,
    LOG_FILE,
    PROFILE_AUTO,
)
from .discovery import scan_log
from .hardware import DeebotClientMissing, ProfileError, resolve_profile
from .profiles import PROFILE_ORDER

_LOGGER = logging.getLogger(__name__)

#: Ecovacs classes are short lowercase alphanumeric ids (a6hvwf, tquqs3, ...).
DEVICE_CLASS_PATTERN = re.compile(r"^[a-z0-9]{4,32}$")


def _profile_selector() -> selector.SelectSelector:
    """Dropdown of ``auto`` plus every known donor profile."""
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[PROFILE_AUTO, *PROFILE_ORDER],
            mode=selector.SelectSelectorMode.DROPDOWN,
            translation_key=CONF_PROFILE,
        )
    )


async def _async_validate_profile(hass: HomeAssistant, profile: str) -> dict[str, str]:
    """Return flow errors for the chosen profile."""
    try:
        await hass.async_add_executor_job(resolve_profile, profile)
    except DeebotClientMissing:
        return {"base": "deebot_client_missing"}
    except ProfileError:
        _LOGGER.warning("Selected profile is unavailable", exc_info=True)
        return {"base": "profile_unavailable"}
    return {}


async def _async_detected_classes(hass: HomeAssistant) -> str:
    """Read the log and render the classes Ecovacs already complained about.

    A read-only hint: it never changes anything, it just saves the user from
    grepping ``homeassistant.log`` for a six character id.
    """
    found = await hass.async_add_executor_job(scan_log, hass.config.path(LOG_FILE))
    if not found:
        return ""
    return ", ".join(
        f"{item['device_class']} ({item['name']})"
        if item["name"]
        else str(item["device_class"])
        for item in found[:3]
    )


class DeebotModelSupportConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry per device class."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        device_class = DEFAULT_DEVICE_CLASS
        profile = PROFILE_AUTO

        if user_input is not None:
            device_class = str(user_input.get(CONF_DEVICE_CLASS, "")).strip().lower()
            profile = user_input.get(CONF_PROFILE, PROFILE_AUTO)

            if not DEVICE_CLASS_PATTERN.match(device_class):
                errors["base"] = "invalid_device_class"
            else:
                errors = await _async_validate_profile(self.hass, profile)

            if not errors:
                await self.async_set_unique_id(device_class)
                self._abort_if_unique_id_configured()
                resolved = await self.hass.async_add_executor_job(
                    resolve_profile, profile
                )
                return self.async_create_entry(
                    title=f"{device_class} → {resolved.model}",
                    data={
                        CONF_DEVICE_CLASS: device_class,
                        CONF_PROFILE: profile,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE_CLASS, default=device_class): (
                        selector.TextSelector()
                    ),
                    vol.Required(CONF_PROFILE, default=profile): _profile_selector(),
                }
            ),
            errors=errors,
            description_placeholders={
                "example": DEFAULT_DEVICE_CLASS,
                "detected": await _async_detected_classes(self.hass),
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        return DeebotModelSupportOptionsFlow()

    async def async_step_reconfigure(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        """Change class or profile without deleting the entry."""
        entry = self._get_reconfigure_entry()
        device_class = (
            entry.options.get(CONF_DEVICE_CLASS)
            or entry.data.get(CONF_DEVICE_CLASS)
            or DEFAULT_DEVICE_CLASS
        )
        profile = (
            entry.options.get(CONF_PROFILE)
            or entry.data.get(CONF_PROFILE)
            or PROFILE_AUTO
        )
        errors: dict[str, str] = {}

        if user_input is not None:
            device_class = str(user_input.get(CONF_DEVICE_CLASS, "")).strip().lower()
            profile = user_input.get(CONF_PROFILE, PROFILE_AUTO)

            if not DEVICE_CLASS_PATTERN.match(device_class):
                errors["base"] = "invalid_device_class"
            else:
                for other in self._async_current_entries():
                    if (
                        other.entry_id != entry.entry_id
                        and other.unique_id == device_class
                    ):
                        return self.async_abort(reason="already_configured")
                errors = await _async_validate_profile(self.hass, profile)

            if not errors:
                resolved = await self.hass.async_add_executor_job(
                    resolve_profile, profile
                )
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=device_class,
                    title=f"{device_class} → {resolved.model}",
                    data={CONF_DEVICE_CLASS: device_class, CONF_PROFILE: profile},
                    options={
                        CONF_PROFILE: profile,
                        CONF_AUTO_UNKNOWN: entry.options.get(CONF_AUTO_UNKNOWN, False),
                    },
                    reason="reconfigure_successful",
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE_CLASS, default=device_class): (
                        selector.TextSelector()
                    ),
                    vol.Required(CONF_PROFILE, default=profile): _profile_selector(),
                }
            ),
            errors=errors,
            description_placeholders={"example": DEFAULT_DEVICE_CLASS},
        )


class DeebotModelSupportOptionsFlow(OptionsFlowWithReload):
    """Change the profile / catch-all of an existing device class."""

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = self.config_entry.options.get(
            CONF_PROFILE, self.config_entry.data.get(CONF_PROFILE, PROFILE_AUTO)
        )
        auto_unknown = self.config_entry.options.get(
            CONF_AUTO_UNKNOWN, self.config_entry.data.get(CONF_AUTO_UNKNOWN, False)
        )
        device_class = self.config_entry.options.get(
            CONF_DEVICE_CLASS
        ) or self.config_entry.data.get(CONF_DEVICE_CLASS, DEFAULT_DEVICE_CLASS)

        if user_input is not None:
            current = user_input[CONF_PROFILE]
            auto_unknown = user_input[CONF_AUTO_UNKNOWN]
            errors = await _async_validate_profile(self.hass, current)
            if not errors:
                # OptionsFlowWithReload reloads this entry, which re-registers
                # the class and reloads Ecovacs with the new capabilities.
                return self.async_create_entry(
                    data={CONF_PROFILE: current, CONF_AUTO_UNKNOWN: auto_unknown}
                )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PROFILE, default=current): _profile_selector(),
                    vol.Required(
                        CONF_AUTO_UNKNOWN, default=auto_unknown
                    ): selector.BooleanSelector(),
                }
            ),
            errors=errors,
            description_placeholders={"device_class": device_class},
        )
