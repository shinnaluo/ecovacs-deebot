"""The fix behind the repair cards.

Only one repair is actionable: ``model_refused``. Everything else the
integration reports is informational, and pretending otherwise would give the
user a button that cannot do what it says.

"Fix" here means the smallest thing that can actually work: write the class into
``deebot_classes.json`` with the profile the user picked, then reload. The file
is the same one the services write, so the fix is not a second mechanism with
its own bugs - it is a shortcut to the documented one.
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .class_map import set_class
from .const import (
    CLASS_MAP_FILE,
    CONF_DEVICE_CLASS,
    CONF_PROFILE,
    DOMAIN,
    ISSUE_REFUSED_PREFIX,
    PROFILE_AUTO,
)
from .profiles import PROFILES

_LOGGER = logging.getLogger(__name__)


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str] | None
) -> RepairsFlow:
    """Build the flow Home Assistant opens from the repair card."""
    data = data or {}
    device_class = data.get(CONF_DEVICE_CLASS)
    if not device_class and issue_id.startswith(ISSUE_REFUSED_PREFIX):
        device_class = issue_id.removeprefix(ISSUE_REFUSED_PREFIX)
    return AdoptModelFixFlow(
        issue_id,
        str(device_class or ""),
        str(data.get("detail") or "unknown reason"),
    )


class AdoptModelFixFlow(RepairsFlow):
    """Pin one refused class and let the robot be set up."""

    def __init__(self, issue_id: str, device_class: str, detail: str = "") -> None:
        self._issue_id = issue_id
        self._device_class = device_class
        self._detail = detail

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Ask which capability profile to borrow, then write it."""
        errors: dict[str, str] = {}

        if user_input is not None:
            path = self.hass.config.path(CLASS_MAP_FILE)
            try:
                await self.hass.async_add_executor_job(
                    set_class, path, self._device_class, user_input[CONF_PROFILE]
                )
            except (OSError, ValueError):
                # The file belongs to the user; never replace one we cannot parse.
                _LOGGER.exception(
                    "Cannot write %s for %s", CLASS_MAP_FILE, self._device_class
                )
                errors["base"] = "cannot_write"
            else:
                await self._async_reload_entries()
                return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PROFILE, default=PROFILE_AUTO): vol.In(
                        [PROFILE_AUTO, *PROFILES]
                    ),
                }
            ),
            description_placeholders={
                "device_class": self._device_class,
                "file": CLASS_MAP_FILE,
                "detail": self._detail,
            },
            errors=errors,
        )

    async def _async_reload_entries(self) -> None:
        """Reload so the new mapping applies at once, without a restart."""
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            await self.hass.config_entries.async_reload(entry.entry_id)
