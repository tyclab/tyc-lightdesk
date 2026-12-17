"""The engine sets up from configuration.yaml and offers no config flow."""

from __future__ import annotations

from homeassistant import loader

from harness import DOMAIN, EngineCase


class SetupTests(EngineCase):
    async def test_sets_up_from_configuration_yaml(self) -> None:
        self.assertTrue(await self.setup_engine())
        self.assertIn(DOMAIN, self.hass.config.components)

    async def test_no_config_flow(self) -> None:
        integration = await loader.async_get_integration(self.hass, DOMAIN)
        self.assertFalse(integration.config_flow)
        self.assertFalse(integration.is_built_in)
