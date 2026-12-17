"""The engine sets up from configuration.yaml and offers no config flow."""

from __future__ import annotations

import shutil
from pathlib import Path

from homeassistant import loader

from harness import DOMAIN, EngineCase


class SetupTests(EngineCase):
    async def test_sets_up_from_configuration_yaml(self) -> None:
        shutil.copytree(Path(__file__).parent / "homes" / "example", self.config_dir / "lightdesk")
        self.assertTrue(await self.setup_engine())
        self.assertIn(DOMAIN, self.hass.config.components)
        self.assertTrue(self.hass.services.has_service(DOMAIN, "reload"))

    async def test_no_config_flow(self) -> None:
        integration = await loader.async_get_integration(self.hass, DOMAIN)
        self.assertFalse(integration.config_flow)
        self.assertFalse(integration.is_built_in)
