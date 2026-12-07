"""Config flow for Ecovacs mqtt integration."""

from collections.abc import Mapping
from dataclasses import asdict
from functools import partial
import logging
from typing import Any, override

from aiohttp import ClientError
from deebot_client.authentication import Authenticator, create_rest_config
from deebot_client.exceptions import (
    DeviceVerificationRequiredError,
    InvalidAuthenticationError,
    InvalidVerificationCodeError,
    MqttError,
)
from deebot_client.mqtt_client import MqttClient, create_mqtt_config
from deebot_client.util import md5
import probatio
import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import (
    CONF_COUNTRY,
    CONF_DEVICE_ID,
    CONF_PASSWORD,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import aiohttp_client, selector
from homeassistant.helpers.typing import VolDictType

from .const import (
    CONF_ACCOUNT_CREDENTIALS,
    CONF_ADOPT_UNKNOWN,
    CONF_PROFILE,
    CONF_VERIFICATION_CODE,
    DOMAIN,
    PROFILE_AUTO,
)
from .official import OFFICIAL_DOMAIN, official_entry_for
from .profiles import PROFILES
from .util import get_client_device_id

_LOGGER = logging.getLogger(__name__)


async def _validate_input(
    hass: HomeAssistant,
    user_input: dict[str, Any],
    device_id: str,
    authenticator: Authenticator,
) -> dict[str, str]:
    """Validate user input."""
    errors: dict[str, str] = {}

    try:
        await authenticator.authenticate()
    except DeviceVerificationRequiredError:
        # Handled by the caller, which starts the device verification step
        raise
    except ClientError:
        _LOGGER.debug("Cannot connect", exc_info=True)
        errors["base"] = "cannot_connect"
    except InvalidAuthenticationError:
        errors["base"] = "invalid_auth"
    except Exception:
        _LOGGER.exception("Unexpected exception during login")
        errors["base"] = "unknown"

    if errors:
        return errors

    return await _validate_mqtt(hass, user_input, device_id, authenticator)


async def _validate_mqtt(
    hass: HomeAssistant,
    user_input: dict[str, Any],
    device_id: str,
    authenticator: Authenticator,
) -> dict[str, str]:
    """Validate the MQTT connection."""
    errors: dict[str, str] = {}
    country = user_input[CONF_COUNTRY]

    mqtt_config = await hass.async_add_executor_job(
        partial(
            create_mqtt_config,
            device_id=device_id,
            country=country,
        )
    )

    client = MqttClient(mqtt_config, authenticator)

    try:
        await client.verify_config()
    except MqttError:
        _LOGGER.debug("Cannot connect", exc_info=True)
        errors["base"] = "cannot_connect"
    except InvalidAuthenticationError:
        errors["base"] = "invalid_auth"
    except Exception:
        _LOGGER.exception("Unexpected exception during mqtt connection verification")
        errors["base"] = "unknown"

    return errors


class EcovacsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Ecovacs."""

    VERSION = 1
    MINOR_VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "EcovacsOptionsFlow":
        """Return the options flow."""
        return EcovacsOptionsFlow()

    _input: dict[str, Any]
    _authenticator: Authenticator | None = None
    _device_id: str

    async def _async_set_input(self, user_input: dict[str, Any]) -> Authenticator:
        """Set the input and create its authenticator."""
        await self._async_teardown_authenticator()
        self._input = user_input
        self._device_id = get_client_device_id(self.hass, False, user_input)
        self._authenticator = Authenticator(
            create_rest_config(
                aiohttp_client.async_get_clientsession(self.hass),
                device_id=self._device_id,
                alpha_2_country=user_input[CONF_COUNTRY],
            ),
            user_input[CONF_USERNAME],
            md5(user_input[CONF_PASSWORD]),
        )
        return self._authenticator

    async def _async_teardown_authenticator(self) -> None:
        """Tear down the authenticator to cancel its token refresh timer."""
        if self._authenticator is not None:
            await self._authenticator.teardown()
            self._authenticator = None

    @callback
    @override
    def async_remove(self) -> None:
        """Handle flow removal - tear down the authenticator."""
        super().async_remove()
        if self._authenticator is not None:
            self.hass.async_create_background_task(
                self._async_teardown_authenticator(),
                name="ecovacs_config_flow_authenticator_teardown",
            )

    async def _async_request_device_verification_code(
        self, authenticator: Authenticator
    ) -> dict[str, str]:
        """Request a device verification code."""
        try:
            await authenticator.request_device_verification_code()
        except ClientError:
            _LOGGER.debug("Cannot request Ecovacs verification code", exc_info=True)
            return {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected exception requesting verification code")
            return {"base": "unknown"}
        return {}

    def _abort_if_official_uses_account(self, username: str) -> ConfigFlowResult | None:
        """Refuse a second integration on an account the core one already runs.

        Adding it anyway would double the entities and the cloud sessions, which
        looks like a bug and is hard to trace back. Nothing of the core entry is
        deleted or disabled here: the user removes it, so the way back stays open.
        """
        if self.source == SOURCE_REAUTH:
            return None
        entry = official_entry_for(
            self.hass.config_entries.async_entries(OFFICIAL_DOMAIN), username
        )
        if entry is None:
            return None
        return self.async_abort(
            reason="official_in_use",
            description_placeholders={"username": entry.title or username},
        )

    def _finish_flow(self) -> ConfigFlowResult:
        """Create or update the config entry."""
        self._input[CONF_DEVICE_ID] = self._device_id
        credentials = (
            asdict(account)
            if self._authenticator is not None
            and (account := self._authenticator.account_credentials)
            else None
        )
        if credentials is not None:
            self._input[CONF_ACCOUNT_CREDENTIALS] = credentials

        if self.source == SOURCE_RECONFIGURE:
            entry = self._get_reconfigure_entry()
            if (
                self._input.get(CONF_COUNTRY) != entry.data.get(CONF_COUNTRY)
                and credentials is None
            ):
                # Access tokens belong to one region. Keeping a token from the
                # old one would make every request fail after the switch.
                self._input.pop(CONF_ACCOUNT_CREDENTIALS, None)
            return self.async_update_reload_and_abort(entry, data_updates=self._input)
        if self.source == SOURCE_REAUTH:
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data_updates=self._input
            )
        return self.async_create_entry(
            title=self._input[CONF_USERNAME],
            data=self._input,
        )

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step.

        The integration talked to self-hosted instances as well until 2.1.0.
        That mode is gone: the account always goes to the Ecovacs cloud.
        """
        self._input = {}
        return await self.async_step_auth()

    def _abort_if_username_taken(
        self, entry: ConfigEntry, username: str
    ) -> ConfigFlowResult | None:
        """Refuse a username another entry of this integration already runs."""
        wanted = username.strip().lower()
        for other in self.hass.config_entries.async_entries(DOMAIN):
            if other.entry_id == entry.entry_id:
                continue
            if (other.data.get(CONF_USERNAME) or "").strip().lower() == wanted:
                return self.async_abort(reason="already_configured")
        return None

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the account, password or country without a new entry.

        The usual reason is the wrong country: it picks the cloud region, and
        the wrong one gives an empty device list. Re-adding the integration
        instead would throw away the entities, their history and every
        automation that points at them, so the entry is edited in place and
        reloaded. The client device id is kept, so Ecovacs does not treat this
        as a new device and ask for a verification code again.
        """
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            merged = {**entry.data, **user_input}
            if not merged.get(CONF_PASSWORD):
                # A blank password means "keep the one that works".
                merged[CONF_PASSWORD] = entry.data[CONF_PASSWORD]
            username: str = merged[CONF_USERNAME]
            if username != entry.data[CONF_USERNAME]:
                if abort := self._abort_if_username_taken(entry, username):
                    return abort
                if abort := self._abort_if_official_uses_account(username):
                    return abort
            authenticator = await self._async_set_input(merged)
            try:
                errors = await _validate_input(
                    self.hass, self._input, self._device_id, authenticator
                )
            except DeviceVerificationRequiredError:
                errors = await self._async_request_device_verification_code(
                    authenticator
                )
                if not errors:
                    return await self.async_step_device_verification()
            if not errors:
                return self._finish_flow()

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                data_schema=probatio.Schema(
                    {
                        probatio.Required(CONF_USERNAME): selector.TextSelector(
                            selector.TextSelectorConfig(
                                type=selector.TextSelectorType.TEXT
                            )
                        ),
                        probatio.Optional(CONF_PASSWORD): selector.TextSelector(
                            selector.TextSelectorConfig(
                                type=selector.TextSelectorType.PASSWORD
                            )
                        ),
                        probatio.Required(CONF_COUNTRY): selector.CountrySelector(),
                    }
                ),
                suggested_values={
                    CONF_USERNAME: entry.data[CONF_USERNAME],
                    CONF_COUNTRY: (
                        entry.data.get(CONF_COUNTRY) or self.hass.config.country
                    ),
                },
            ),
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
            last_step=True,
        )

    def _show_auth_form(
        self,
        user_input: dict[str, Any] | None,
        errors: dict[str, str],
    ) -> ConfigFlowResult:
        """Show the authentication form."""
        schema: VolDictType = {
            probatio.Required(CONF_USERNAME): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
            ),
            probatio.Required(probatio.Secret(CONF_PASSWORD)): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
            probatio.Required(CONF_COUNTRY): selector.CountrySelector(),
        }
        if not user_input:
            user_input = {
                CONF_COUNTRY: self.hass.config.country,
            }

        return self.async_show_form(
            step_id="auth",
            data_schema=self.add_suggested_values_to_schema(
                data_schema=probatio.Schema(schema), suggested_values=user_input
            ),
            errors=errors,
            last_step=True,
        )

    async def async_step_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the auth step."""
        errors: dict[str, str] = {}

        if user_input:
            self._async_abort_entries_match({CONF_USERNAME: user_input[CONF_USERNAME]})
            if CONF_DEVICE_ID in self._input and CONF_DEVICE_ID not in user_input:
                user_input[CONF_DEVICE_ID] = self._input[CONF_DEVICE_ID]
            authenticator = await self._async_set_input(user_input)
            try:
                errors = await _validate_input(
                    self.hass,
                    self._input,
                    self._device_id,
                    authenticator,
                )
            except DeviceVerificationRequiredError:
                errors = await self._async_request_device_verification_code(
                    authenticator
                )
                if not errors:
                    return await self.async_step_device_verification()
            if not errors:
                if abort := self._abort_if_official_uses_account(
                    user_input[CONF_USERNAME]
                ):
                    return abort
                return self._finish_flow()

        return self._show_auth_form(user_input, errors)

    async def async_step_device_verification(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Verify the stable Ecovacs client device ID."""
        errors: dict[str, str] = {}
        # The authenticator is created by the step asking for the credentials
        if user_input and (authenticator := self._authenticator):
            try:
                await authenticator.verify_device(user_input[CONF_VERIFICATION_CODE])
            except InvalidVerificationCodeError:
                errors["base"] = "invalid_verification_code"
            except ClientError:
                _LOGGER.debug("Cannot verify Ecovacs device", exc_info=True)
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception verifying Ecovacs device")
                errors["base"] = "unknown"
            else:
                # Keep the verified device ID, so a retry needs no new code
                self._input[CONF_DEVICE_ID] = self._device_id
                errors = await _validate_mqtt(
                    self.hass,
                    self._input,
                    self._device_id,
                    authenticator,
                )
                if not errors:
                    if abort := self._abort_if_official_uses_account(
                        self._input[CONF_USERNAME]
                    ):
                        return abort
                    return self._finish_flow()
                if self.source == SOURCE_REAUTH:
                    return self._show_reauth_form(user_input=None, errors=errors)
                return self._show_auth_form(self._input, errors)

        return self.async_show_form(
            step_id="device_verification",
            data_schema=self.add_suggested_values_to_schema(
                data_schema=probatio.Schema(
                    {
                        probatio.Required(
                            CONF_VERIFICATION_CODE
                        ): selector.TextSelector(
                            selector.TextSelectorConfig(
                                type=selector.TextSelectorType.TEXT
                            )
                        )
                    }
                ),
                suggested_values=user_input,
            ),
            description_placeholders={"username": self._input[CONF_USERNAME]},
            errors=errors,
        )

    def _show_reauth_form(
        self,
        user_input: dict[str, Any] | None,
        errors: dict[str, str],
    ) -> ConfigFlowResult:
        """Show the reauthentication form."""
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                data_schema=probatio.Schema(
                    {
                        probatio.Required(
                            probatio.Secret(CONF_PASSWORD)
                        ): selector.TextSelector(
                            selector.TextSelectorConfig(
                                type=selector.TextSelectorType.PASSWORD
                            )
                        )
                    }
                ),
                suggested_values=user_input,
            ),
            description_placeholders={"username": self._input[CONF_USERNAME]},
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle reauthentication."""
        self._input = dict(entry_data)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm credentials and verify a new device ID if required."""
        errors: dict[str, str] = {}
        if user_input:
            authenticator = await self._async_set_input(self._input | user_input)
            try:
                errors = await _validate_input(
                    self.hass,
                    self._input,
                    self._device_id,
                    authenticator,
                )
            except DeviceVerificationRequiredError:
                errors = await self._async_request_device_verification_code(
                    authenticator
                )
                if not errors:
                    return await self.async_step_device_verification()
            if not errors:
                return self._finish_flow()

        return self._show_reauth_form(user_input, errors)


class EcovacsOptionsFlow(OptionsFlowWithReload):
    """How robots without a capability table of their own are handled."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the model-support options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_PROFILE,
                        default=options.get(CONF_PROFILE, PROFILE_AUTO),
                    ): vol.In([PROFILE_AUTO, *PROFILES]),
                    vol.Optional(
                        CONF_ADOPT_UNKNOWN,
                        default=options.get(CONF_ADOPT_UNKNOWN, True),
                    ): bool,
                }
            ),
        )
