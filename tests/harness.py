"""A Home Assistant of its own for each test, in a temporary folder, offline.

Run from the repository root, so that `custom_components` is importable: Home Assistant's loader finds the engine
there. The lamps' and the boards' actions are replaced by fakes that record each call; a light's fake also sets the
light's state as the lamp would report it.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any

from homeassistant import bootstrap, config_entries, loader
from homeassistant import config as conf_util
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component

DOMAIN = "tyc_lightdesk"
HOMES = Path(__file__).parent / "homes"
EXAMPLE_LAMPS = (
    "light.library_ceiling",
    "light.library_reading",
    "light.library_shelf",
    "light.atelier_board",
    "light.atelier_bench",
    "light.stairs_upper",
    "light.stairs_lower",
)
FAKE_ACTIONS = (
    ("light", "turn_on"),
    ("light", "turn_off"),
    ("scene", "turn_on"),
    ("select", "select_option"),
    ("rest_command", "atelier_board"),
)


class _NotTestedByHomeAssistant(logging.Filter):
    """Home Assistant warns once per test that a custom integration is loaded; that is this repository's point."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "has not been tested by Home Assistant" not in record.getMessage()


logging.getLogger("homeassistant.loader").addFilter(_NotTestedByHomeAssistant())


def put_home(folder: Path, home: str = "example") -> None:
    """A home's tables into a folder. A home other than the example takes the example's files it does not have."""
    folder.mkdir(parents=True, exist_ok=True)
    for source in (HOMES / "example").glob("*.yaml"):
        shutil.copy(source, folder / source.name)
    if home != "example":
        for source in (HOMES / home).glob("*.yaml"):
            shutil.copy(source, folder / source.name)


class Calls:
    """Records the calls of the faked actions; `hold` makes the next call of one action wait for a release."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.made: list[tuple[str, str, dict[str, Any]]] = []
        self.held: dict[tuple[str, str], tuple[asyncio.Event, asyncio.Event]] = {}
        for domain, action in FAKE_ACTIONS:
            hass.services.async_register(domain, action, self.handle)

    def hold(self, domain: str, action: str) -> tuple[asyncio.Event, asyncio.Event]:
        """The next call of this action waits: returns (entered, release)."""
        entered, release = asyncio.Event(), asyncio.Event()
        self.held[(domain, action)] = (entered, release)
        return entered, release

    async def handle(self, call: ServiceCall) -> None:
        data = dict(call.data)
        self.made.append((call.domain, call.service, data))
        if held := self.held.pop((call.domain, call.service), None):
            held[0].set()
            await held[1].wait()
        if call.domain == "light":
            ids = data.get("entity_id", [])
            for entity_id in [ids] if isinstance(ids, str) else ids:
                self.report(entity_id, call.service, data)

    def report(self, entity_id: str, action: str, data: dict[str, Any]) -> None:
        old = self.hass.states.get(entity_id)
        attributes = dict(old.attributes) if old else {}
        if action == "turn_off":
            self.hass.states.async_set(entity_id, "off", {})
            return
        brightness = attributes.get("brightness") or 0
        if "brightness" in data:
            brightness = data["brightness"]
        elif "brightness_step_pct" in data:
            brightness = brightness + round(255 * data["brightness_step_pct"] / 100)
        elif "brightness_step" in data:
            brightness = brightness + data["brightness_step"]
        elif not brightness:
            brightness = 255
        brightness = max(0, min(255, brightness))
        if brightness == 0:
            self.hass.states.async_set(entity_id, "off", {})
            return
        attributes["brightness"] = brightness
        self.hass.states.async_set(entity_id, "on", attributes)

    def take(self) -> list[tuple[str, str, dict[str, Any]]]:
        """The calls made since the last take."""
        made, self.made = self.made, []
        return made


async def boot(config_dir: Path) -> HomeAssistant:
    hass = HomeAssistant(str(config_dir))
    hass.config.skip_pip = True
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    assert await bootstrap.async_load_base_functionality(hass)
    return hass


class EngineCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        asyncio.get_running_loop().set_debug(False)
        self.temp = tempfile.TemporaryDirectory(prefix="lightdesk-")
        self.addCleanup(self.temp.cleanup)
        self.config_dir = Path(self.temp.name) / "config"
        self.config_dir.mkdir()
        self.hass = await boot(self.config_dir)
        self.calls = Calls(self.hass)

    async def asyncTearDown(self) -> None:
        await self.hass.async_stop(force=True)

    async def setup_engine(self, yaml: str = f"{DOMAIN}:\n") -> bool:
        """Set the engine up from a configuration.yaml, as Home Assistant reads it: by default the bare key."""
        (self.config_dir / "configuration.yaml").write_text(yaml, encoding="utf-8")
        config = await conf_util.async_hass_config_yaml(self.hass)
        ok = await async_setup_component(self.hass, DOMAIN, config)
        await self.hass.async_block_till_done()
        return ok

    async def start(self) -> None:
        await self.hass.async_start()
        await self.hass.async_block_till_done()

    async def settle(self) -> None:
        await self.hass.async_block_till_done()

    async def kill_and_start(self) -> None:
        """A kill: a new Home Assistant on a copy of what the old one had on disk, the old one gone without a word.

        The old one is stopped only after the copy, so that its last writes at the stop reach no disk the new one
        reads.
        """
        second = Path(self.temp.name) / f"config-{id(self)}-{len(list(Path(self.temp.name).iterdir()))}"
        shutil.copytree(self.config_dir, second)
        await self.hass.async_stop(force=True)
        self.config_dir = second
        self.hass = await boot(second)
        self.calls = Calls(self.hass)

    async def call(self, service: str, /, **data: Any) -> Any:
        return await self.hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=True)

    def lamps(self, state: str = "off", **attributes: Any) -> None:
        for lamp in EXAMPLE_LAMPS:
            self.hass.states.async_set(lamp, state, attributes)
