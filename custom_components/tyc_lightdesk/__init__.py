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
from homeassistant.helpers.discovery import async_load_platform
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .engine import ACTIONS, BACKGROUND, COMMAND_LIMIT, LOGGER, STANDING, Lightdesk, Refused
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
        vol.Optional("keep_level", default=False): cv.boolean,
    }
)
COMMAND_SCHEMA = vol.Schema(
    {
        vol.Required("action"): vol.In(ACTIONS),
        vol.Required("address"): cv.string,
        vol.Required("source"): cv.string,
        vol.Optional("check"): vol.In(["lit", "none"]),
        vol.Optional("limit", default=COMMAND_LIMIT): vol.All(vol.Coerce(float), vol.Range(min=0, max=3600)),
        vol.Optional("step"): cv.string,
        vol.Optional("direction"): vol.In(["up", "down"]),
        vol.Optional("amount"): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
        vol.Optional("look"): cv.string,
        vol.Optional("blinks", default=3): vol.All(vol.Coerce(int), vol.Range(min=1, max=20)),
        vol.Optional("period", default=1.0): vol.All(vol.Coerce(float), vol.Range(min=0.1, max=10)),
    }
)
RELEASE_SCHEMA = vol.Schema({vol.Required("id"): cv.string})
PRESS_SCHEMA = vol.Schema({vol.Required("control"): cv.string})
RESERVE_SCHEMA = vol.Schema(
    {
        vol.Required("source"): cv.string,
        vol.Required("session"): cv.string,
        vol.Required("arm"): cv.string,
        vol.Required("address"): cv.string,
        vol.Optional("darken"): cv.string,
        vol.Optional("keep", default=False): cv.boolean,
    }
)
RECORD_SCHEMA = vol.Schema({vol.Optional("room"): cv.string, vol.Optional("clear", default=False): cv.boolean})
RELEASED_SCHEMA = vol.Schema(
    {
        vol.Required("source"): cv.string,
        vol.Required("session"): cv.string,
        vol.Required("arm"): cv.string,
        # The player's armed state as it answered: only true or false counts; anything else is unknown.
        vol.Optional("armed"): object,
        vol.Optional("restore", default=True): cv.boolean,
    }
)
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
            reasons = "; ".join(err.reasons)
            LOGGER.error("Tables of %s refused, the last good tables stay: %s", desk.folder, reasons)
            ir.async_create_issue(
                hass,
                DOMAIN,
                ISSUE,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key=ISSUE,
                translation_placeholders={"folder": str(desk.folder), "reasons": reasons},
            )
            raise HomeAssistantError(f"Tables of {desk.folder} refused, the last good tables stay: {reasons}") from err
        ir.async_delete_issue(hass, DOMAIN, ISSUE)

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
                keep_level=call.data["keep_level"],
            )
        except Refused as err:
            raise ServiceValidationError(f"Wish refused: {err}") from err
        return {"id": wish_id}

    async def release(call: ServiceCall) -> ServiceResponse:
        released = await desk.async_release(call.data["id"])
        return {"result": "released" if released else "unknown id"}

    async def command(call: ServiceCall) -> ServiceResponse:
        try:
            command_id = await desk.async_command(**call.data)
        except Refused as err:
            raise ServiceValidationError(f"Command refused: {err}") from err
        return {"result": "queued", "id": command_id}

    async def press(call: ServiceCall) -> ServiceResponse:
        try:
            await desk.async_press(call.data["control"])
        except Refused as err:
            raise ServiceValidationError(f"Press refused: {err}") from err
        return {"result": "pressed"}

    async def reserve(call: ServiceCall) -> ServiceResponse:
        try:
            return await desk.async_reserve(**call.data)
        except Refused as err:
            raise ServiceValidationError(f"Reservation refused: {err}") from err

    async def released(call: ServiceCall) -> ServiceResponse:
        return await desk.async_released(**call.data)

    async def record(call: ServiceCall) -> ServiceResponse:
        room = call.data.get("room")
        clear = call.data["clear"]
        if room is None:
            entries = desk.records()
            evicted = desk.evicted
            wishes = desk.active_wishes()
            if clear:
                desk.clear_records()
            return {"record": entries, "evicted": evicted, "wishes": wishes}
        if room not in desk.tables.rooms:
            raise ServiceValidationError(f"Record refused: no room is named {room!r}")
        entries = desk.records(room)
        evicted = desk.evicted
        wishes = desk.active_wishes(room)
        if clear:
            desk.clear_records(room)
        return {
            "holder": desk.holder(room),
            "sent": desk.sent_record(room),
            "record": entries,
            "evicted": evicted,
            "wishes": wishes,
        }

    async_register_admin_service(hass, DOMAIN, "reload", reload)
    hass.services.async_register(DOMAIN, "wish", wish, WISH_SCHEMA, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "release", release, RELEASE_SCHEMA, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "command", command, COMMAND_SCHEMA, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "press", press, PRESS_SCHEMA, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "reserve", reserve, RESERVE_SCHEMA, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "released", released, RELEASED_SCHEMA, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "record", record, RECORD_SCHEMA, SupportsResponse.ONLY)
    hass.async_create_task(async_load_platform(hass, "sensor", DOMAIN, {}, config), "tyc_lightdesk entities")
    return True
