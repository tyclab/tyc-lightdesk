"""Lightdesk: a light engine that decides per lamp which wish wins, from a home's tables.

Set up from configuration.yaml (`tyc_lightdesk:`, no options); there is no config flow. The tables are read from the
folder `lightdesk/` next to configuration.yaml at setup and again on the admin action `tyc_lightdesk.reload`. Tables
that fail a check are refused whole: at setup the engine does not start and says why in the log and as a repair
issue; at a reload the action fails with the reasons and the last good tables stay.
"""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.hass_dict import HassKey

from .tables import Tables, TablesError, check, read_folder

DOMAIN = "tyc_lightdesk"
FOLDER = "lightdesk"
ISSUE = "tables_refused"
LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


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
    desk = Lightdesk(hass, Path(hass.config.path(FOLDER)))
    try:
        await desk.async_load()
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
            await desk.async_load()
        except TablesError as err:
            LOGGER.error("Tables of %s refused, the last good tables stay: %s", desk.folder, "; ".join(err.reasons))
            raise HomeAssistantError(
                f"Tables of {desk.folder} refused, the last good tables stay: {'; '.join(err.reasons)}"
            ) from err

    async_register_admin_service(hass, DOMAIN, "reload", reload)
    return True
