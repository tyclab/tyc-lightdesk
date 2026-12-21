"""WLED master-brightness capture and persisted deferred restoration at the WLED client boundary.

Exercises Home Assistant's single-segment WLEDSegmentLight brightness scaling alongside python-wled's WLED.master and
WLED.segment request serializers against an in-memory /json/state recorder, offline.
"""

from __future__ import annotations

import asyncio
from types import MappingProxyType, SimpleNamespace

from homeassistant import config_entries
from homeassistant.components.wled.light import WLEDSegmentLight
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from wled import WLED

from custom_components.tyc_lightdesk import DATA
from custom_components.tyc_lightdesk import engine as engine_module
from custom_components.tyc_lightdesk import send as send_module
from harness import DOMAIN, EngineCase, put_home

BOARD = "light.atelier_board"
BENCH = "light.atelier_bench"
SPOT = "light.atelier_spot"
TIDE = ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"})
UPTIME = "sensor.atelier_board_uptime"


class WLEDClientRecorder:
    """Real python-wled WLED.master and WLED.segment serializers writing to an in-memory recorder."""

    master = WLED.master
    segment = WLED.segment
    segments = WLED.segments
    _segment_payload = staticmethod(WLED._segment_payload)

    def __init__(self, device: SimpleNamespace) -> None:
        self._device = device
        self.calls: list[dict] = []
        self.refused = 0
        self.hang = False

    async def request(self, path: str, *, method: str, data: dict, **kwargs) -> None:
        assert (path, method) == ("/json/state", "POST")
        self.calls.append(dict(data))
        if self.hang:
            await asyncio.sleep(5)
        if self.refused:
            self.refused -= 1
            raise HomeAssistantError("WLED board refused /json/state")
        if "on" in data:
            self._device.state.on = bool(data["on"])
        elif "bri" in data and data["bri"] > 0:
            # WLED 16.0.1 json.cpp L378-389: positive bri without explicit on: false wakes the board.
            self._device.state.on = True
        if "bri" in data:
            self._device.state.brightness = int(data["bri"])
        for seg in data.get("seg", ()):
            seg_id = seg.get("id", 0)
            target = self._device.state.segments[seg_id]
            if "on" in seg:
                target.on = bool(seg["on"])
            if "bri" in seg:
                target.brightness = int(seg["bri"])

    def take(self) -> list[dict]:
        calls, self.calls = self.calls, []
        return calls


def make_wled_board(
    *, on: bool = True, master_bri: int = 50, seg_bri: int = 45, preset_id: int | None = 6, playlist_id: int | None = 2
) -> tuple[SimpleNamespace, WLEDClientRecorder, SimpleNamespace]:
    """Build (device, client_recorder, coordinator) matching HA 2026.12.2 single-segment WLEDSegmentLight."""
    device = SimpleNamespace(
        state=SimpleNamespace(
            on=on,
            brightness=master_bri,
            preset_id=preset_id,
            playlist_id=playlist_id,
            segments={0: SimpleNamespace(on=True, brightness=seg_bri, color=None)},
        )
    )
    client = WLEDClientRecorder(device)
    coordinator = SimpleNamespace(
        wled=client,
        has_main_light=False,
        data=device,
        async_update_listeners=lambda: None,
    )
    return device, client, coordinator


def ha_scaled_brightness(coordinator: SimpleNamespace) -> int | None:
    """What Home Assistant's WLEDSegmentLight reports in state.attributes['brightness']."""
    probe = SimpleNamespace(_segment=0, coordinator=coordinator)
    if not WLEDSegmentLight.is_on.fget(probe):
        return None
    return WLEDSegmentLight.brightness.fget(probe)


class WLEDLevelCase(EngineCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        put_home(self.config_dir / "lightdesk")
        await self.add_targets()
        self.lamps("off")
        self.looks()
        self.device, self.wled_client, self.coordinator = self.attach_wled(BOARD, on=True, master_bri=50, seg_bri=45)
        self.assertTrue(await self.setup_engine())
        await self.start()

    @property
    def desk(self):
        return self.hass.data[DATA]

    def attach_wled(
        self, lamp: str, *, on: bool = True, master_bri: int = 50, seg_bri: int = 45
    ) -> tuple[SimpleNamespace, WLEDClientRecorder, SimpleNamespace]:
        entry_id = self.target(lamp)
        config_entry = self.hass.config_entries.async_get_entry(entry_id)
        device, client, coordinator = make_wled_board(on=on, master_bri=master_bri, seg_bri=seg_bri)
        config_entry.runtime_data = coordinator
        self.sync_ha_state(lamp, coordinator)
        return device, client, coordinator

    def sync_ha_state(self, lamp: str, coordinator: SimpleNamespace | None = None) -> None:
        coord = coordinator or self.coordinator
        scaled = ha_scaled_brightness(coord)
        if scaled is None:
            self.hass.states.async_set(lamp, "off", {})
        else:
            self.hass.states.async_set(lamp, "on", {"brightness": scaled})

    async def wish(self, **data) -> str:
        answer = await self.call("wish", **data)
        await self.settle()
        return answer["id"]

    async def release(self, wish_id: str) -> None:
        await self.call("release", id=wish_id)
        await self.settle()

    async def add_second_board(self) -> tuple[SimpleNamespace, WLEDClientRecorder, SimpleNamespace]:
        """Register a second WLED board in the atelier so per-board levels are tested side by side."""
        registry = er.async_get(self.hass)
        entry = config_entries.ConfigEntry(
            data={},
            discovery_keys=MappingProxyType({}),
            domain="wled",
            minor_version=1,
            options=None,
            source=config_entries.SOURCE_IGNORE,
            subentries_data=None,
            title="Atelier spot",
            unique_id="Atelier spot",
            version=1,
        )
        await self.hass.config_entries.async_add(entry)
        registry.async_get_or_create("light", "wled", SPOT, suggested_object_id="atelier_spot", config_entry=entry)
        device, client, coordinator = make_wled_board(on=True, master_bri=140, seg_bri=200)
        entry.runtime_data = coordinator
        self.sync_ha_state(SPOT, coordinator)
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        text = rooms.read_text(encoding="utf-8").replace(
            "lamps: [light.atelier_board, light.atelier_bench]",
            "lamps: [light.atelier_board, light.atelier_bench, light.atelier_spot]",
        )
        rooms.write_text(
            text + "  spots: [light.atelier_board, light.atelier_spot]\n",
            encoding="utf-8",
        )
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "looks:\n"
            "  spot_theme:\n"
            "    lamps: spots\n"
            "    actions:\n"
            "      - action: rest_command.atelier_board\n"
            '        data: {body: \'{"on": true, "seg": [{"id": 0, "bri": 45, "fx": 9}]}\'}\n'
            "  full_override:\n"
            "    lamps: spots\n"
            "    actions:\n"
            "      - action: rest_command.atelier_board\n"
            '        data: {body: \'{"on": true, "bri": 255}\'}\n',
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()
        return device, client, coordinator


class WLEDMasterRestoreTests(WLEDLevelCase):
    async def test_master_50_with_segment_45_and_second_board_across_renewal(self) -> None:
        """HA scales master 50 * segment 45 / 255 to 8; direct capture keeps 50 (and 140 on a second board) across
        a repeated override and restores each once before its theme without clobbering segment 45 or playlists."""
        self.assertEqual(self.hass.states.get(BOARD).attributes["brightness"], 8)
        spot_dev, spot_client, _ = await self.add_second_board()
        await self.wish(slot="rule", look="spot_theme", address="spots", source="dusk_rule")
        self.calls.take()
        self.wled_client.take()
        spot_client.take()

        override1 = await self.wish(
            slot="hand", look="full_override", address="spots", source="wall_dimmer", keep_level=True
        )
        self.device.state.brightness = 255
        spot_dev.state.brightness = 255
        self.sync_ha_state(BOARD)
        self.assertEqual(self.desk.wishes[override1].kept, {BOARD: 50, SPOT: 140})

        # Renewal while both boards are at 255 preserves 50 and 140, never inferring 255 or another board's level.
        override2 = await self.wish(
            slot="hand", look="full_override", address="spots", source="wall_dimmer", keep_level=True
        )
        self.assertNotEqual(override2, override1)
        self.assertEqual(self.desk.wishes[override2].kept, {BOARD: 50, SPOT: 140})
        self.calls.take()
        self.wled_client.take()
        spot_client.take()

        await self.release(override2)
        # Each board gets its own master restore once, preserving segment trim 45 and playlist 2, plus one theme call.
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(spot_client.take(), [{"bri": 140}])
        self.assertEqual(self.device.state.segments[0].brightness, 45)
        self.assertEqual(self.device.state.playlist_id, 2)
        self.assertEqual(len(self.calls.take()), 1)

    async def test_dark_start_stream_hold_and_off_stays_dark_even_with_stale_on_report(self) -> None:
        """Override from a dark start (briLast 50), end under an active stream, answer unknown, wish off while HA's
        state still reads on, then release the stream: zero calls during stream, then {'on': False, 'bri': 50}."""
        self.device.state.on = False
        self.device.state.brightness = 50
        self.sync_ha_state(BOARD)
        self.assertEqual(self.hass.states.get(BOARD).state, "off")

        override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.device.state.on = True
        self.device.state.brightness = 255
        self.assertEqual(self.desk.wishes[override].kept[BOARD], 50)
        self.calls.take()
        self.wled_client.take()

        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area")
        await self.settle()
        self.assertNotIn(BOARD, self.desk.shown)

        # Override ends while stream owns the board; player gives an unknown answer first.
        await self.release(override)
        await self.call("released", source="show_player", session="s1", arm="a1", armed="unknown")
        await self.settle()
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [])
        self.assertIn(BOARD, self.desk.levels)

        # Off wins, and we keep HA state stale "on" across turn_off to prove WLED still gets explicit on=False.
        await self.wish(slot="rule", look="off", address="board", source="dusk_rule")
        self.assertEqual(self.wled_client.take(), [])

        orig_report = self.calls.report
        self.calls.report = lambda *a, **k: None
        try:
            self.hass.states.async_set(BOARD, "on", {"brightness": 255})
            await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
            await self.settle()
        finally:
            self.calls.report = orig_report

        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": [BOARD]})])
        self.assertEqual(self.wled_client.take(), [{"on": False, "bri": 50}])
        self.assertFalse(self.device.state.on)
        self.assertEqual(self.device.state.brightness, 50)
        self.assertNotIn(BOARD, self.desk.levels)

    async def test_no_winner_sends_nothing_and_waits_for_a_winner(self) -> None:
        override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.calls.take()
        self.wled_client.take()

        await self.release(override)
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertNotIn(BOARD, self.desk.levels)

    async def test_delayed_power_report_after_preset_neither_loses_level_nor_repeats(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.hass.states.async_set(BOARD, "off", {})
        self.calls.take()
        self.wled_client.take()

        await self.release(override)
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.calls.take(), [TIDE])

        # Delayed WebSocket state report arrives afterwards: no extra call and no restarted preset.
        self.hass.states.async_set(BOARD, "on", {"brightness": 8})
        await self.settle()
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [])

    async def test_explicit_level_in_action_and_hand_adjustment_supersede_saved_50(self) -> None:
        # 1. Action look setting top-level "bri": 128 supersedes saved 50.
        self.hass.states.async_set("input_number.atelier_level", "128")
        override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        await self.wish(slot="rule", look="atelier_wave", address="board", source="dusk_rule")
        self.calls.take()
        self.wled_client.take()

        await self.release(override)
        made = self.calls.take()
        self.assertEqual([c[:2] for c in made], [("rest_command", "atelier_board")])
        self.assertIn('"bri": 128', made[0][2]["body"])
        self.assertEqual(self.wled_client.take(), [])
        self.assertNotIn(BOARD, self.desk.levels)

        # Reboot and new non-level preset do not replay stale 50.
        self.hass.states.async_set("sensor.atelier_board_uptime", "100")
        await self.desk.async_reload()
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.calls.take()
        self.hass.states.async_set("sensor.atelier_board_uptime", "2")
        await self.settle()
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [TIDE])

        # 2. Hand adjustment to 128 while a refused restore of 50 awaits retry cancels 50 permanently.
        self.device.state.brightness = 50
        self.sync_ha_state(BOARD)
        override2 = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.calls.take()
        self.wled_client.refused = 1
        await self.release(override2)
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        # Person sets board brightness to 128 outside the engine before retry; the board's uptime then reads on, so
        # the 128 is a hand's and no reboot's:
        self.device.state.brightness = 128
        self.hass.states.async_set(BOARD, "on", {"brightness": 128})
        await self.settle()
        self.hass.states.async_set(UPTIME, "7")
        await self.settle()
        self.assertNotIn(BOARD, self.desk.levels)
        self.assertEqual(self.wled_client.take(), [])

    async def test_offline_restart_new_winner_refusal_and_reboot_restore_once(self) -> None:
        first_rule = await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.hass.states.async_set(BOARD, STATE_UNAVAILABLE)
        await self.settle()
        await self.release(override)
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        # Kill and restart Home Assistant while the board is still offline.
        await self.kill_and_start()
        await self.add_targets()
        self.lamps("off")
        self.looks()
        self.device, self.wled_client, self.coordinator = self.attach_wled(BOARD, on=True, master_bri=255, seg_bri=45)
        self.hass.states.async_set(BOARD, STATE_UNAVAILABLE)
        self.hass.states.async_set("sensor.atelier_board_uptime", "100")
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        # A replacement winner with a new wish id takes over before the board returns.
        new_rule = await self.wish(slot="rule", look="atelier_tide", address="board", source="stairs_motion")
        await self.call("release", id=first_rule)
        await self.settle()
        self.assertNotEqual(new_rule, first_rule)
        self.calls.take()
        self.wled_client.take()

        # First return attempt: WLED master write is refused -> stays due!
        self.wled_client.refused = 1
        self.sync_ha_state(BOARD)
        await self.settle()
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.desk.levels[BOARD].level, 50)
        self.assertEqual(self.calls.take(), [TIDE])

        # Board reboots (uptime falls): owed level goes out ONCE before the preset, and never again.
        self.hass.states.async_set("sensor.atelier_board_uptime", "3")
        await self.settle()
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertNotIn(BOARD, self.desk.levels)

        # Subsequent reboot owes nothing more: only the preset goes out.
        self.hass.states.async_set("sensor.atelier_board_uptime", "1")
        await self.settle()
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_absent_board_throughout_override_gets_no_invented_brightness(self) -> None:
        self.hass.states.async_set(BOARD, STATE_UNAVAILABLE)
        await self.settle()
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.assertEqual(self.desk.wishes[override].kept, {})
        await self.release(override)
        self.assertNotIn(BOARD, self.desk.levels)
        self.calls.take()
        self.wled_client.take()

        self.sync_ha_state(BOARD)
        await self.settle()
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_shadow_records_full_master_payload_without_client_requests_or_live_consumption(self) -> None:
        # 1. Pure shadow run: zero client requests, full payload {"on": False, "bri": 50} recorded in order.
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        base_rooms = rooms.read_text(encoding="utf-8")
        rooms.write_text(
            base_rooms.replace(
                "  atelier:\n    lamps: [light.atelier_board, light.atelier_bench]\n",
                "  atelier:\n    lamps: [light.atelier_board, light.atelier_bench]\n    shadow: true\n",
            ),
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()

        await self.wish(slot="rule", look="off", address="board", source="dusk_rule")
        override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        await self.release(override)
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [])

        entries = (await self.call("record", room="atelier", clear=True))["record"]
        shadow_calls = [(e["calls"], e["data"]) for e in entries if e["kind"] == "shadow"]
        self.assertEqual(
            shadow_calls,
            [
                (["light.turn_off light.atelier_board"], [{}]),
                (["light.turn_on light.atelier_board"], [{"brightness": 255, "rgb_color": (255, 0, 0)}]),
                (["light.turn_off light.atelier_board"], [{}]),
                (["wled.master light.atelier_board"], [{"on": False, "bri": 50}]),
            ],
        )

        # Leaving shadow after a pure-shadow override sends nothing to the real device.
        rooms.write_text(base_rooms, encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()
        self.assertEqual(self.wled_client.take(), [])

        # 2. Live override before entering shadow: shadow recording does not consume the live restore!
        live_override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.device.state.brightness = 255
        self.calls.take()
        self.wled_client.take()

        rooms.write_text(
            base_rooms.replace(
                "  atelier:\n    lamps: [light.atelier_board, light.atelier_bench]\n",
                "  atelier:\n    lamps: [light.atelier_board, light.atelier_bench]\n    shadow: true\n",
            ),
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()
        await self.release(live_override)
        self.assertEqual(self.wled_client.take(), [])
        self.assertTrue(self.desk.levels[BOARD].live)

        # Once atelier leaves shadow, the unconsumed live restore goes out to the board.
        rooms.write_text(base_rooms, encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()
        self.assertEqual(self.wled_client.take(), [{"on": False, "bri": 50}])
        self.assertNotIn(BOARD, self.desk.levels)

    async def test_wled_master_timeout_stays_due(self) -> None:
        original = send_module.LIMIT
        send_module.LIMIT = 0.05
        self.addCleanup(setattr, send_module, "LIMIT", original)

        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.calls.take()
        self.wled_client.hang = True
        await self.release(override)
        self.assertEqual(self.desk.sent[self.target(BOARD)].answer, "sent")  # TIDE succeeded after master timed out
        self.assertEqual(self.desk.levels[BOARD].level, 50)
        self.wled_client.hang = False
        self.wled_client.take()
        await self.wish(slot="rule", look="atelier_tide", address="board", source="stairs_motion")
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertNotIn(BOARD, self.desk.levels)

    async def test_f2_f4_f8_f12_n14_review_regressions(self) -> None:
        """Covers F2 (restart colour report, reboot light-before-uptime report, segment-only change, shadow reports),
        F4 (WLED app change during active keep_level wish), F8 (live debt preserved across shadow keep_level and
        shadow explicit level), F12 (nested keep_level inherits outer 50), and N14 (pre-look restore on HA scene)."""
        # 1. F12: Nested keep_level wish inherits outer wish's 50 rather than capturing 255.
        outer = await self.wish(slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True)
        self.device.state.brightness = 255
        self.sync_ha_state(BOARD)
        inner = await self.wish(slot="alarm", look="alarm_red", address="board", source="smoke_alarm", keep_level=True)
        self.assertEqual(self.desk.wishes[outer].kept[BOARD], 50)
        self.assertEqual(self.desk.wishes[inner].kept[BOARD], 50)
        await self.release(outer)
        await self.release(inner)
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        # 2. F2 Trace C: Segment-only brightness change (45 -> 200) moves HA scaled brightness without changing master.
        self.device.state.segments[0].brightness = 200
        self.sync_ha_state(BOARD)
        await self.settle()
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        # 3. F2 Trace A: HA restarts while debt 50 waits (no winner); colour/segment report at master 255 keeps 50.
        await self.kill_and_start()
        await self.add_targets()
        self.lamps("off")
        self.looks()
        self.device, self.wled_client, self.coordinator = self.attach_wled(BOARD, on=True, master_bri=255, seg_bri=45)
        self.hass.states.async_set("sensor.atelier_board_uptime", "100")
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.desk.levels[BOARD].level, 50)
        self.hass.states.async_set(BOARD, "on", {"brightness": 45, "rgb_color": (0, 255, 0)}, force_update=True)
        await self.settle()
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        # 4. F2-B: Refused restore in backoff, then board reboots and light state (boot bri 128) arrives BEFORE uptime!
        self.wled_client.refused = 1
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.desk.levels[BOARD].level, 50)
        self.calls.take()
        self.device.state.brightness = 128
        self.sync_ha_state(BOARD)
        self.hass.states.async_set("sensor.atelier_board_uptime", "2")
        await self.settle()
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertNotIn(BOARD, self.desk.levels)

        # 5. F4 (WLED): App sets master 128 DURING an active keep_level wish -> ending the wish keeps 128!
        active_keep = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.device.state.brightness = 255
        self.sync_ha_state(BOARD)
        self.assertEqual(self.desk.wishes[active_keep].kept[BOARD], 50)
        self.calls.take()
        self.wled_client.take()
        self.device.state.brightness = 128
        self.sync_ha_state(BOARD)
        await self.settle()
        self.hass.states.async_set(UPTIME, "7")
        await self.settle()
        self.assertNotIn(BOARD, self.desk.wishes[active_keep].kept)
        await self.release(active_keep)
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [TIDE])

        # 6. F8 & N14: Live debt preserved across shadow keep_level + shadow explicit level, then restored BEFORE a
        # scene look on another target once out of shadow.
        self.device.state.brightness = 50
        self.sync_ha_state(BOARD)
        await self.settle()
        live_keep = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.device.state.brightness = 255
        self.sync_ha_state(BOARD)
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        base_rooms = rooms.read_text(encoding="utf-8")
        rooms.write_text(
            base_rooms.replace(
                "  atelier:\n    lamps: [light.atelier_board, light.atelier_bench]\n",
                "  atelier:\n    lamps: [light.atelier_board, light.atelier_bench]\n    shadow: true\n",
            ),
            encoding="utf-8",
        )
        self.hass.states.async_set("scene.board_scene", "unknown")
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "looks:\n  board_scene:\n    lamps: board\n    scene: scene.board_scene\n",
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()
        await self.release(live_keep)
        # Shadow keep_level wish and shadow explicit-level wish do not destroy the live debt!
        shadow_keep = await self.wish(
            slot="alarm", look="alarm_red", address="board", source="smoke_alarm", keep_level=True
        )
        await self.release(shadow_keep)
        explicit_shadow = await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer")
        self.assertTrue(self.desk.levels[BOARD].live)
        await self.release(explicit_shadow)
        await self.wish(slot="rule", look="board_scene", address="board", source="dusk_rule")
        self.calls.take()
        self.wled_client.take()

        # Leave shadow and switch to a fresh scene winner: wled.master({"bri": 50}) runs BEFORE scene.turn_on!
        order: list[str] = []
        orig_req = self.wled_client.request
        orig_handle = self.calls.handle

        async def rec_wled(*a, **kw):
            order.append("wled.master")
            return await orig_req(*a, **kw)

        async def rec_ha(call):
            order.append(f"{call.domain}.{call.service}")
            return await orig_handle(call)

        self.wled_client.request = rec_wled
        self.hass.services.async_register("scene", "turn_on", rec_ha)
        rooms.write_text(base_rooms, encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()
        await self.wish(slot="rule", look="board_scene", address="board", source="stairs_motion")
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(order, ["wled.master", "scene.turn_on"])
        self.assertNotIn(BOARD, self.desk.levels)


class RebootAndHandTests(WLEDLevelCase):
    """A board that reboots lit, a hand beside a waiting send, and a master write to a dark board."""

    async def override(self) -> str:
        """An alarm that keeps the level over the board at master 50, which it lifts to 255."""
        override = await self.wish(
            slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True
        )
        self.assertEqual(self.desk.wishes[override].kept, {BOARD: 50})
        self.device.state.brightness = 255
        self.sync_ha_state(BOARD)
        await self.settle()
        self.calls.take()
        self.wled_client.take()
        return override

    async def master(self, level: int) -> None:
        """The board's master changes outside the engine: a hand, or the board's own boot."""
        self.device.state.brightness = level
        self.sync_ha_state(BOARD)
        await self.settle()

    async def test_a_board_that_reboots_lit_keeps_the_level_an_active_wish_kept(self) -> None:
        """M1: the board's light reports its boot level before its uptime sensor, polled on its own, reads the fall."""
        self.hass.states.async_set(UPTIME, "100")
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        override = await self.override()

        await self.master(128)
        self.assertEqual(self.desk.wishes[override].kept, {BOARD: 50})
        self.hass.states.async_set(UPTIME, "3")
        await self.settle()
        self.assertEqual(self.desk.wishes[override].kept, {BOARD: 50})
        self.calls.take()
        self.wled_client.take()

        await self.release(override)
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_a_board_that_reboots_lit_keeps_its_pending_restore(self) -> None:
        """M1: a pending restore waits through the reboot's report and goes out once the uptime reads the fall."""
        self.hass.states.async_set(UPTIME, "100")
        await self.release(await self.override())
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        await self.master(128)
        # A winner meanwhile gets its look, and the restore waits for the uptime's reading.
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        self.hass.states.async_set(UPTIME, "3")
        await self.settle()
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertNotIn(BOARD, self.desk.levels)

    async def test_a_hand_on_a_board_with_an_uptime_counts_once_the_uptime_reads_on(self) -> None:
        """A hand's level on a board an uptime sensor watches supersedes the kept level at the sensor's next reading
        that does not fall; no restore goes out meanwhile."""
        self.hass.states.async_set(UPTIME, "100")
        await self.release(await self.override())
        await self.master(128)
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        self.hass.states.async_set(UPTIME, "105")
        await self.settle()
        self.assertNotIn(BOARD, self.desk.levels)
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_a_hand_on_a_board_whose_uptime_stays_silent_counts_after_the_wait(self) -> None:
        original = engine_module.UPTIME_WAIT
        engine_module.UPTIME_WAIT = 0.05
        self.addCleanup(setattr, engine_module, "UPTIME_WAIT", original)
        self.hass.states.async_set(UPTIME, "100")
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        override = await self.override()

        await self.master(128)
        self.hass.states.async_set(UPTIME, STATE_UNAVAILABLE)
        await asyncio.sleep(0.2)
        await self.settle()
        self.assertNotIn(BOARD, self.desk.wishes[override].kept)
        await self.release(override)
        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_a_hand_while_a_send_waits_in_the_queue_supersedes_the_pending_restore(self) -> None:
        """M3: a send that waits for its board's turn has sent nothing yet; the hand's level is the hand's."""
        await self.release(await self.override())
        self.assertEqual(self.desk.levels[BOARD].level, 50)

        turn = self.desk.turns.setdefault(self.target(BOARD), asyncio.Lock())
        await turn.acquire()
        await self.call("wish", slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        await asyncio.sleep(0.05)
        self.assertTrue(any(lamp == BOARD for _, lamp in self.desk.queued))
        self.device.state.brightness = 128
        self.sync_ha_state(BOARD)
        await asyncio.sleep(0.05)
        turn.release()
        await self.settle()

        self.assertEqual(self.wled_client.take(), [])
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertNotIn(BOARD, self.desk.levels)
        self.assertEqual(self.device.state.brightness, 128)

    async def test_a_master_restore_leaves_a_dark_board_dark(self) -> None:
        """N13: the restore before a preset writes the master only; the preset, not the restore, lights the board."""
        await self.release(await self.override())
        self.device.state.on = False
        self.sync_ha_state(BOARD)
        await self.settle()

        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.wled_client.take(), [{"on": False, "bri": 50}])
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertFalse(self.device.state.on)
        self.assertEqual(self.device.state.brightness, 50)
        self.assertNotIn(BOARD, self.desk.levels)
