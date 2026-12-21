"""A Home Assistant of its own for each test, in a temporary folder, offline.

Run from the repository root, so that `custom_components` is importable: Home Assistant's loader finds the engine
there. The lamps' and the boards' actions are replaced by fakes that record each call; a light's fake also sets the
light's state as the lamp would report it, and a group's call its members' as a bridge's room does. A fake can be made
slow, can refuse a call, and can hold one.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
import unittest
from pathlib import Path
from types import MappingProxyType
from typing import Any

from homeassistant import bootstrap, config_entries, loader
from homeassistant import config as conf_util
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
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
    ("light", "toggle"),
    ("scene", "turn_on"),
    ("hue", "activate_scene"),
    ("select", "select_option"),
    ("rest_command", "atelier_board"),
)
ANSWERING = {("rest_command", "atelier_board")}
"""Fakes whose action gives a response, as `rest_command` does: by default a status of 200."""
TARGETS = {
    ("hue", "Library bridge"): (
        "light.library_ceiling",
        "light.library_reading",
        "light.library_shelf",
        "light.atelier_bench",
        "light.library",
        "scene.library_dusk",
        "scene.library_bright",
    ),
    ("wled", "Atelier board"): ("light.atelier_board", "select.atelier_board_preset"),
    ("zha", "Stairs network"): ("light.stairs_upper", "light.stairs_lower"),
}
"""The example home's bridges and boards, by technology and name, with their entities."""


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
        self.at: list[float] = []
        """The loop time at which each call came in."""
        self.held: dict[tuple[str, str, str | None], tuple[asyncio.Event, asyncio.Event]] = {}
        self.refused: dict[tuple[str, str], int] = {}
        self.responses: dict[tuple[str, str], dict[str, Any]] = {}
        self.slow: dict[str, float] = {}
        """Per entity, the seconds a call to it takes."""
        for domain, action in FAKE_ACTIONS:
            answers = SupportsResponse.OPTIONAL if (domain, action) in ANSWERING else SupportsResponse.NONE
            hass.services.async_register(domain, action, self.handle, supports_response=answers)

    def hold(self, domain: str, action: str, entity_id: str | None = None) -> tuple[asyncio.Event, asyncio.Event]:
        """The next call of this action, or of this action for this entity, waits: returns (entered, release)."""
        entered, release = asyncio.Event(), asyncio.Event()
        self.held[(domain, action, entity_id)] = (entered, release)
        return entered, release

    def refuse(self, domain: str, action: str, times: int = 1) -> None:
        """The next calls of this action raise, as a device's refusal does."""
        self.refused[(domain, action)] = times

    async def handle(self, call: ServiceCall) -> ServiceResponse:
        data = dict(call.data)
        key = (call.domain, call.service)
        self.made.append((call.domain, call.service, data))
        self.at.append(asyncio.get_running_loop().time())
        ids = data.get("entity_id", [])
        ids = [ids] if isinstance(ids, str) else ids
        for entity_id in [None, *ids]:
            if held := self.held.pop((*key, entity_id), None):
                held[0].set()
                await held[1].wait()
                break
        if delay := max((self.slow.get(entity_id, 0) for entity_id in ids), default=0):
            await asyncio.sleep(delay)
        if self.refused.get(key):
            self.refused[key] -= 1
            raise HomeAssistantError("the device refused the call")
        if call.domain == "light":
            for entity_id in ids:
                self.report(entity_id, call.service, data)
        if call.return_response:
            return self.responses.get(key, {"status": 200})
        return None

    def report(self, entity_id: str, action: str, data: dict[str, Any]) -> None:
        """What the light reports after the call. Home Assistant works a toggle and a step out from the light's own
        state (homeassistant/components/light/helper.py): for a group from the group's, and the group's bridge then
        gives each member the same, as a bridge's room does; the group then reports on while a member is on."""
        old = self.hass.states.get(entity_id)
        attributes = dict(old.attributes) if old else {}
        lit = old is not None and old.state == "on"
        if action == "toggle":
            action = "turn_off" if lit else "turn_on"
        brightness = (attributes.get("brightness") or 0) if lit else 0
        if action == "turn_off":
            level = 0
        elif "brightness" in data:
            level = data["brightness"]
        elif "brightness_step_pct" in data:
            level = round((round(brightness / 255 * 100) + data["brightness_step_pct"]) / 100 * 255)
        elif "brightness_step" in data:
            level = brightness + data["brightness_step"]
        else:
            level = None
        if members := attributes.get("entity_id"):
            for member in members:
                self.set_level(member, level)
            levels = [
                state.attributes.get("brightness") or 255
                for member in members
                if (state := self.hass.states.get(member)) is not None and state.state == "on"
            ]
            group = {"entity_id": members} | ({"brightness": round(sum(levels) / len(levels))} if levels else {})
            self.hass.states.async_set(entity_id, "on" if levels else "off", group)
            return
        self.set_level(entity_id, level)

    def set_level(self, entity_id: str, level: int | None) -> None:
        """A light at a level: 0 is off; None keeps its own, or full where it has none."""
        old = self.hass.states.get(entity_id)
        attributes = dict(old.attributes) if old else {}
        if level is None:
            level = (attributes.get("brightness") or 255) if old is not None and old.state == "on" else 255
        level = max(0, min(255, level))
        if level == 0:
            self.hass.states.async_set(entity_id, "off", {})
            return
        attributes["brightness"] = level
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

    def looks(self) -> None:
        """The scenes and the board's preset select that the example home's looks name."""
        for scene in ("scene.library_dusk", "scene.library_bright"):
            self.hass.states.async_set(scene, "unknown")
        self.hass.states.async_set("select.atelier_board_preset", "Tide", {"options": ["Tide", "Wave"]})

    async def add_targets(self) -> None:
        """The example home's bridges and boards as integration entries that are never set up (they have no device),
        and their entities in the registry, each with its technology and its entry."""
        registry = er.async_get(self.hass)
        for (technology, name), entities in TARGETS.items():
            entry = config_entries.ConfigEntry(
                data={},
                discovery_keys=MappingProxyType({}),
                domain=technology,
                minor_version=1,
                options=None,
                source=config_entries.SOURCE_IGNORE,
                subentries_data=None,
                title=name,
                unique_id=name,
                version=1,
            )
            await self.hass.config_entries.async_add(entry)
            for entity_id in entities:
                # The registry gives another id where a state holds this one: the state steps aside meanwhile.
                state = self.hass.states.get(entity_id)
                self.hass.states.async_remove(entity_id)
                domain, object_id = entity_id.split(".")
                registry.async_get_or_create(
                    domain, technology, entity_id, suggested_object_id=object_id, config_entry=entry
                )
                if state is not None:
                    self.hass.states.async_set(entity_id, state.state, state.attributes)

    def target(self, entity_id: str) -> str:
        """The target an entity's calls wait on: its entry."""
        entry = er.async_get(self.hass).async_get(entity_id)
        return entry.config_entry_id if entry and entry.config_entry_id else entity_id
