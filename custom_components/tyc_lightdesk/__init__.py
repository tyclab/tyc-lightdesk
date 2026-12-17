"""Lightdesk: a light engine that decides per lamp which wish wins, from a home's tables.

Set up from configuration.yaml (`tyc_lightdesk:`); there is no config flow.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

DOMAIN = "tyc_lightdesk"
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    return True
