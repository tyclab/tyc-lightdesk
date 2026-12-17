"""Lightdesk: a light engine that decides per lamp which wish wins, from a home's tables.

Set up from configuration.yaml (`tyc_lightdesk:`, no options); there is no config flow. The tables are read from the
folder `lightdesk/` next to configuration.yaml at setup and again on the admin action `tyc_lightdesk.reload`. Tables
that fail a check are refused whole: at setup the engine does not start and says why in the log and as a repair
issue; at a reload the action fails with the reasons and the last good tables stay.
"""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .engine import BACKGROUND, LOGGER, STANDING, Lightdesk, Refused
from .tables import TablesError

DOMAIN = "tyc_lightdesk"
FOLDER = "lightdesk"
ISSUE = "tables_refused"
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)
WISH_SCHEMA = vol.Schema(
    {
        vol.Required("slot"): cv.string,
        vol.Required("look"): cv.string,
        vol.Required("address"): cv.string,
        vol.Required("source"): cv.string,
        vol.Optional("kind", default=STANDING): vol.In([STANDING, BACKGROUND]),
        vol.Optional("until"): cv.datetime,
        vol.Optional("while"): cv.template,
    }
)
RELEASE_SCHEMA = vol.Schema({vol.Required("id"): cv.string})
DATA: HassKey[Lightdesk] = HassKey(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    desk = Lightdesk(hass, Path(hass.config.path(FOLDER)))
    try:
        await desk.async_setup()
    except TablesError as err:
        reasons = "; ".join(err.reasons)
        LOGGER.error("Tables of %s refused, the engine does not start: %s", desk.folder, reasons)
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE,
            translation_placeholders={"folder": str(desk.folder), "reasons": reasons},
        )
        return False
    ir.async_delete_issue(hass, DOMAIN, ISSUE)
    hass.data[DATA] = desk

    async def reload(call: ServiceCall) -> None:
        try:
            await desk.async_reload()
        except TablesError as err:
            LOGGER.error("Tables of %s refused, the last good tables stay: %s", desk.folder, "; ".join(err.reasons))
            raise HomeAssistantError(
                f"Tables of {desk.folder} refused, the last good tables stay: {'; '.join(err.reasons)}"
            ) from err

    async def wish(call: ServiceCall) -> ServiceResponse:
        condition = call.data.get("while")
        if condition is not None and condition.is_static:
            # A script or an automation renders its action's data before the engine sees it.
            raise ServiceValidationError(
                f"Wish refused: its while {condition.template!r} reads no state: a script renders a template before "
                "handing it over, so hand it inside {% raw %}…{% endraw %}"
            )
        until = call.data.get("until")
        if until is not None and until.tzinfo is None:
            until = until.replace(tzinfo=dt_util.get_default_time_zone())
        try:
            wish_id = await desk.async_wish(
                slot=call.data["slot"],
                look=call.data["look"],
                address=call.data["address"],
                source=call.data["source"],
                kind=call.data["kind"],
                until=dt_util.as_utc(until) if until is not None else None,
                condition=condition.template if condition is not None else None,
            )
        except Refused as err:
            raise ServiceValidationError(f"Wish refused: {err}") from err
        return {"id": wish_id}

    async def release(call: ServiceCall) -> ServiceResponse:
        released = await desk.async_release(call.data["id"])
        return {"result": "released" if released else "unknown id"}

    async_register_admin_service(hass, DOMAIN, "reload", reload)
    hass.services.async_register(DOMAIN, "wish", wish, WISH_SCHEMA, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "release", release, RELEASE_SCHEMA, SupportsResponse.OPTIONAL)
    return True
