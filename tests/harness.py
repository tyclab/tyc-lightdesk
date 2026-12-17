"""A Home Assistant of its own for each test, in a temporary folder, offline.

Run from the repository root, so that `custom_components` is importable: Home Assistant's loader finds the engine
there.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
import unittest
from pathlib import Path

from homeassistant import bootstrap, config_entries, loader
from homeassistant import config as conf_util
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

DOMAIN = "tyc_lightdesk"


class _NotTestedByHomeAssistant(logging.Filter):
    """Home Assistant warns once per test that a custom integration is loaded; that is this repository's point."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "has not been tested by Home Assistant" not in record.getMessage()


logging.getLogger("homeassistant.loader").addFilter(_NotTestedByHomeAssistant())


class EngineCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        asyncio.get_running_loop().set_debug(False)
        self.temp = tempfile.TemporaryDirectory(prefix="lightdesk-")
        self.addCleanup(self.temp.cleanup)
        self.config_dir = Path(self.temp.name)
        hass = self.hass = HomeAssistant(str(self.config_dir))
        hass.config.skip_pip = True
        loader.async_setup(hass)
        hass.config_entries = config_entries.ConfigEntries(hass, {})
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))

    async def asyncTearDown(self) -> None:
        await self.hass.async_stop(force=True)

    async def setup_engine(self, yaml: str = f"{DOMAIN}:\n") -> bool:
        """Set the engine up from a configuration.yaml, as Home Assistant reads it: by default the bare key."""
        (self.config_dir / "configuration.yaml").write_text(yaml, encoding="utf-8")
        config = await conf_util.async_hass_config_yaml(self.hass)
        ok = await async_setup_component(self.hass, DOMAIN, config)
        await self.hass.async_block_till_done()
        return ok
