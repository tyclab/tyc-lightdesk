"""Lightdesk: a light engine that decides per lamp which wish wins, from a home's tables.

Set up from configuration.yaml (`tyc_lightdesk:`); there is no config flow. The tables are read from one folder at
setup and again on the action `tyc_lightdesk.reload`. Tables that fail a check are refused whole: at setup the
engine does not set up; at a reload the action fails with the reasons and the last good tables stay.
"""

from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.hass_dict import HassKey

from .tables import Tables, TablesError, check, read_folder

DOMAIN = "tyc_lightdesk"
DEFAULT_FOLDER = "lightdesk"
LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.All(
            lambda value: value or {},
            vol.Schema({vol.Optional("tables", default=DEFAULT_FOLDER): cv.string}),
        )
    },
    extra=vol.ALLOW_EXTRA,
)


class Lightdesk:
    def __init__(self, hass: HomeAssistant, folder: Path) -> None:
        self.hass = hass
        self.folder = folder
        self.tables: Tables | None = None

    async def async_load(self) -> Tables:
        """Read and check the folder; keep the tables only if every check passes."""
        docs = await self.hass.async_add_executor_job(read_folder, self.folder)
        tables = check(docs)
        self.tables = tables
        LOGGER.info(
            "Tables of %s loaded: %d rooms, %d sets, %d slots, %d sources, %d looks",
            self.folder,
            len(tables.rooms),
            len(tables.sets),
            len(tables.slots),
            len(tables.sources),
            len(tables.looks),
        )
        return tables


DATA: HassKey[Lightdesk] = HassKey(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    desk = Lightdesk(hass, Path(hass.config.path(config[DOMAIN]["tables"])))
    try:
        await desk.async_load()
    except TablesError as err:
        LOGGER.error("Tables of %s refused: %s", desk.folder, "; ".join(err.reasons))
        return False
    hass.data[DATA] = desk

    async def reload(call: ServiceCall) -> None:
        try:
            await desk.async_load()
        except TablesError as err:
            LOGGER.error("Tables of %s refused, the last good tables stay: %s", desk.folder, "; ".join(err.reasons))
            raise HomeAssistantError(
                f"Tables of {desk.folder} refused, the last good tables stay: {'; '.join(err.reasons)}"
            ) from err

    hass.services.async_register(DOMAIN, "reload", reload)
    return True
