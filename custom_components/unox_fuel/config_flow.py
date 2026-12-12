from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import UnoXApiClient, UnoXApiError, UnoXAuthError
from .const import (
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_ENABLE_GEO_LOCATION,
    CONF_RADIUS_KM,
    DEFAULT_ENABLE_GEO_LOCATION,
    DEFAULT_RADIUS_KM,
    DOMAIN,
    NAME,
)

_LOGGER = logging.getLogger(__name__)
_ALLOWED_RADII = ["10", "20", "30"]


class UnoXFuelConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            client = UnoXApiClient(
                self.hass,
                user_input[CONF_CLIENT_ID],
                user_input[CONF_CLIENT_SECRET],
            )

            try:
                await client.validate_credentials()
            except UnoXAuthError:
                errors["base"] = "invalid_auth"
            except UnoXApiError as err:
                _LOGGER.warning("Uno-X API validation failed: %s", err)
                errors["base"] = "cannot_connect"
            except Exception as err:
                _LOGGER.exception(
                    "Unexpected Uno-X config flow error: %s",
                    err,
                )
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(
                    user_input[CONF_CLIENT_ID].strip().lower()
                )
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=NAME,
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CLIENT_ID): str,
                    vol.Required(CONF_CLIENT_SECRET): str,
                }
            ),
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(config_entry):
        return UnoXFuelOptionsFlowHandler()


class UnoXFuelOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle Uno-X options flow."""

    async def async_step_init(self, user_input=None) -> FlowResult:
        if user_input is not None:
            radius = str(
                user_input.get(
                    CONF_RADIUS_KM,
                    str(DEFAULT_RADIUS_KM),
                )
            )

            if radius not in _ALLOWED_RADII:
                radius = str(DEFAULT_RADIUS_KM)

            enable_geo_location = bool(
                user_input.get(
                    CONF_ENABLE_GEO_LOCATION,
                    DEFAULT_ENABLE_GEO_LOCATION,
                )
            )

            return self.async_create_entry(
                title="",
                data={
                    CONF_RADIUS_KM: int(radius),
                    CONF_ENABLE_GEO_LOCATION: enable_geo_location,
                },
            )

        current_radius = DEFAULT_RADIUS_KM
        current_enable_geo_location = DEFAULT_ENABLE_GEO_LOCATION

        if self.config_entry is not None:
            raw_radius = self.config_entry.options.get(
                CONF_RADIUS_KM,
                DEFAULT_RADIUS_KM,
            )

            try:
                current_radius = int(raw_radius)
            except (TypeError, ValueError):
                current_radius = DEFAULT_RADIUS_KM

            current_enable_geo_location = self.config_entry.options.get(
                CONF_ENABLE_GEO_LOCATION,
                DEFAULT_ENABLE_GEO_LOCATION,
            )

        current_radius_str = str(current_radius)

        if current_radius_str not in _ALLOWED_RADII:
            current_radius_str = str(DEFAULT_RADIUS_KM)

        radius_selector = SelectSelector(
            SelectSelectorConfig(
                options=_ALLOWED_RADII,
                mode=SelectSelectorMode.DROPDOWN,
            )
        )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_RADIUS_KM,
                        default=current_radius_str,
                    ): radius_selector,
                    vol.Required(
                        CONF_ENABLE_GEO_LOCATION,
                        default=current_enable_geo_location,
                    ): bool,
                }
            ),
        )