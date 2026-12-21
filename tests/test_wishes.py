"""Wishes: hand-in and release, the winner per lamp, a suspended wish, the store across a kill, a reload."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import patch

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import _TRACK_STATE_CHANGE_DATA
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.tyc_lightdesk import DATA
from harness import DOMAIN, EngineCase, put_home

STAIRS = ["light.stairs_upper", "light.stairs_lower"]
WARM_LOW = {"brightness": 60, "color_temp_kelvin": 2400}
ALARM_RED = {"brightness": 255, "rgb_color": (255, 0, 0)}


def on(lamps: list[str], values: dict) -> list[tuple[str, str, dict]]:
    """Values go out lamp by lamp."""
    return [("light", "turn_on", {"entity_id": [lamp], **values}) for lamp in lamps]


def off(lamps: list[str]) -> list[tuple[str, str, dict]]:
    return [("light", "turn_off", {"entity_id": [lamp]}) for lamp in lamps]


DUSK = ("hue", "activate_scene", {"entity_id": "scene.library_dusk", "dynamic": True})


class WishCase(EngineCase):
    HOME = "example"

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        put_home(self.config_dir / "lightdesk", self.HOME)
        self.lamps("off")
        self.looks()
        self.assertTrue(await self.setup_engine())
        await self.start()

    @property
    def desk(self):
        return self.hass.data[DATA]

    async def wish(self, **data) -> str:
        answer = await self.call("wish", **data)
        await self.settle()
        return answer["id"]

    async def release(self, wish_id: str) -> str:
        answer = await self.call("release", id=wish_id)
        await self.settle()
        return answer["result"]

    def winner(self, lamp: str) -> str | None:
        wish = self.desk.winner(lamp)
        return wish.id if wish else None


class HandInTests(WishCase):
    async def test_a_wish_is_answered_with_an_id_and_its_look_is_sent(self) -> None:
        wish_id = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertRegex(wish_id, r"^[0-9A-Z]{26}$")
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.assertEqual(self.winner("light.stairs_upper"), wish_id)

    async def test_ids_are_unique(self) -> None:
        ids = {
            await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion") for _ in range(20)
        }
        self.assertEqual(len(ids), 20)

    async def test_a_wish_for_a_single_lamp(self) -> None:
        with self.assertRaises(ServiceValidationError) as refused:
            await self.wish(slot="rule", look="warm_low", address="light.stairs_upper", source="stairs_motion")
        self.assertIn("'light.stairs_upper' is a lamp's entity, no address: name a set", str(refused.exception))
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.desk.wishes, {})

    async def test_each_refusal_says_why(self) -> None:
        past = (dt_util.utcnow() - timedelta(minutes=1)).isoformat()
        self.hass.states.async_set("binary_sensor.stairs_occupied", "off")
        cases = {
            "an unknown slot": ({"slot": "party"}, "'party' is no slot"),
            "an unknown source": ({"source": "doorbell"}, "'doorbell' is no source"),
            "a slot the source may not use": ({"slot": "hand"}, "source stairs_motion may not wish in slot hand"),
            "an unknown look": ({"look": "sunset"}, "'sunset' is no look"),
            "an address the look does not change": (
                {"look": "library_dusk"},
                "look library_dusk changes library, which does not hold all of stairs",
            ),
            "part of a look that goes out whole": (
                {"look": "library_dusk", "address": "reading_corner"},
                "look library_dusk goes out whole: its address is all of library",
            ),
            "an end that passed": ({"until": past}, "its end has passed"),
            "a condition that does not hold": (
                {"while": "{{ is_state('binary_sensor.stairs_occupied', 'on') }}"},
                "its condition does not hold",
            ),
        }
        for case, (change, reason) in cases.items():
            with self.subTest(case):
                data = {"slot": "rule", "look": "warm_low", "address": "stairs", "source": "stairs_motion", **change}
                with self.assertRaises(ServiceValidationError) as refused:
                    await self.wish(**data)
                self.assertIn(reason, str(refused.exception))
        self.assertEqual(self.calls.take(), [])

    async def test_a_release_of_an_unknown_id(self) -> None:
        self.assertEqual(await self.release("01NOTAWISH0000000000000000"), "unknown id")


class WinnerTests(WishCase):
    async def test_the_higher_slot_wins(self) -> None:
        alarm = await self.wish(slot="alarm", look="alarm_red", address="stairs", source="smoke_alarm")
        rule = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), on(STAIRS, ALARM_RED))
        self.assertEqual(self.winner("light.stairs_lower"), alarm)
        self.assertEqual(await self.release(alarm), "released")
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.assertEqual(self.winner("light.stairs_lower"), rule)

    async def test_two_sources_in_one_slot(self) -> None:
        first = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        second = await self.wish(slot="rule", look="off", address="stairs", source="dusk_rule")
        self.assertEqual(self.calls.take(), [*on(STAIRS, WARM_LOW), *off(STAIRS)])
        await self.release(first)
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.winner("light.stairs_upper"), second)
        # Second run: the newer is released first, and the older returns.
        first = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        second = await self.wish(slot="rule", look="off", address="stairs", source="dusk_rule")
        self.calls.take()
        await self.release(second)
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.assertEqual(self.winner("light.stairs_upper"), first)

    async def test_a_late_release_leaves_the_renewal(self) -> None:
        first = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        renewal = await self.wish(slot="rule", look="alarm_red", address="stairs", source="stairs_motion")
        self.assertEqual(await self.release(first), "unknown id")
        self.assertEqual(self.winner("light.stairs_upper"), renewal)
        self.assertEqual(self.calls.take(), [*on(STAIRS, WARM_LOW), *on(STAIRS, ALARM_RED)])

    async def test_a_hands_off_runs_out_on_empty_stairs(self) -> None:
        self.hass.states.async_set("binary_sensor.stairs_occupied", "on")
        occupied = "{{ is_state('binary_sensor.stairs_occupied', 'on') }}"
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion", **{"while": occupied})
        hand = await self.wish(slot="hand", look="off", address="stairs", source="wall_dimmer")
        self.hass.states.async_set("binary_sensor.stairs_occupied", "off")
        await self.settle()
        self.calls.take()
        await self.release(hand)
        self.assertEqual(self.calls.take(), [])
        self.assertIsNone(self.winner("light.stairs_upper"))
        # Someone walks in: the rule hands a fresh wish.
        self.hass.states.async_set("binary_sensor.stairs_occupied", "on")
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion", **{"while": occupied})
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))

    async def test_a_background_wish_renewed_under_a_running_look(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        await self.wish(slot="rule", look="warm_low", address="atelier", source="stairs_motion", kind="background")
        tide = ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"})
        bench = on(["light.atelier_bench"], WARM_LOW)
        self.assertEqual(self.calls.take(), [tide, *bench])
        await self.wish(slot="rule", look="warm_low", address="atelier", source="stairs_motion", kind="background")
        self.assertEqual(self.calls.take(), bench)

    async def test_a_lamp_goes_off_only_by_a_wish_for_off(self) -> None:
        atelier = await self.wish(slot="rule", look="warm_low", address="atelier", source="dusk_rule")
        self.calls.take()
        await self.release(atelier)
        self.assertEqual(self.calls.take(), [])

    async def test_a_look_that_goes_out_whole_waits_for_its_lamps(self) -> None:
        hand = await self.wish(slot="hand", look="warm_low", address="reading_lamp", source="wall_dimmer")
        dusk = await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        self.assertEqual(self.calls.take(), on(["light.library_reading"], WARM_LOW))
        self.assertEqual(self.desk.decision.waits[dusk], ("light.library_reading",))
        await self.release(hand)
        self.assertEqual(self.calls.take(), [DUSK])
        self.assertNotIn(dusk, self.desk.decision.waits)

    async def test_a_queued_send_is_checked_when_it_leaves_the_queue(self) -> None:
        """The library's scene waits behind a send on the library's bridge; a hand takes part of the library."""
        await self.add_targets()
        entered, release = self.calls.hold("light", "turn_on")
        await self.call("wish", slot="rule", look="warm_low", address="reading_lamp", source="stairs_motion")
        await entered.wait()
        await self.call("wish", slot="rule", look="library_bright", address="library", source="dusk_rule")
        await self.call("wish", slot="hand", look="off", address="reading_corner", source="wall_dimmer")
        release.set()
        await self.settle()
        corner = ["light.library_reading", "light.library_shelf"]
        self.assertEqual(self.calls.take(), [*on(["light.library_reading"], WARM_LOW), *off(corner)])

    async def test_a_release_while_its_look_is_sent(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.calls.take()
        entered, go = self.calls.hold("light", "turn_on")
        hand = (await self.call("wish", slot="hand", look="alarm_red", address="stairs", source="wall_dimmer"))["id"]
        await entered.wait()
        await self.call("release", id=hand)
        go.set()
        await self.settle()
        made = self.calls.take()
        for lamp in STAIRS:
            mine = [call for call in made if call[2]["entity_id"] == [lamp]]
            self.assertEqual(mine, on([lamp], ALARM_RED) + on([lamp], WARM_LOW))

    async def test_a_while_that_reads_a_number(self) -> None:
        """A while is read as Home Assistant's own trackers read it: a count of 2 holds, a count of 0 does not."""
        self.hass.states.async_set("sensor.stairs_people", "2")
        people = "{{ states('sensor.stairs_people') | int }}"
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion", **{"while": people})
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.hass.states.async_set("sensor.stairs_people", "0")
        await self.settle()
        self.assertEqual(self.desk.wishes, {})

    async def test_a_while_that_ends_at_its_first_reading_leaves_no_tracker(self) -> None:
        """The tracker's first reading may differ from the engine's (a template that reads the time): the wish ends
        and its tracker goes with it."""
        self.hass.states.async_set("binary_sensor.stairs_occupied", "off")
        occupied = "{{ is_state('binary_sensor.stairs_occupied', 'on') }}"
        with patch.object(type(self.desk), "_holds", return_value=True):
            await self.wish(
                slot="rule", look="warm_low", address="stairs", source="stairs_motion", **{"while": occupied}
            )
        self.assertEqual(self.desk.wishes, {})
        tracking = self.hass.data.get(_TRACK_STATE_CHANGE_DATA)
        self.assertEqual(tracking.callbacks.get("binary_sensor.stairs_occupied", []) if tracking else [], [])

    async def test_an_end_by_time(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        until = (dt_util.utcnow() + timedelta(seconds=0.3)).isoformat()
        await self.wish(slot="hand", look="off", address="stairs", source="wall_dimmer", until=until)
        self.calls.take()
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))


class ScriptTests(WishCase):
    """A rule hands its wish through a script, which renders the templates of its action's data first."""

    async def script(self, condition: str) -> None:
        self.assertTrue(
            await async_setup_component(
                self.hass,
                "script",
                {
                    "script": {
                        "light_stairs": {
                            "sequence": [
                                {
                                    "action": f"{DOMAIN}.wish",
                                    "data": {
                                        "slot": "rule",
                                        "look": "warm_low",
                                        "address": "stairs",
                                        "source": "stairs_motion",
                                        "while": condition,
                                    },
                                }
                            ]
                        }
                    }
                },
            )
        )
        await self.hass.services.async_call("script", "light_stairs", blocking=True)
        await self.settle()

    async def test_a_wish_handed_through_a_script(self) -> None:
        self.hass.states.async_set("binary_sensor.stairs_occupied", "on")
        await self.script("{% raw %}{{ is_state('binary_sensor.stairs_occupied', 'on') }}{% endraw %}")
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.assertEqual(len(self.desk.wishes), 1)
        self.hass.states.async_set("binary_sensor.stairs_occupied", "off")
        await self.settle()
        self.assertEqual(self.desk.wishes, {})

    async def test_a_while_the_script_rendered_is_refused(self) -> None:
        self.hass.states.async_set("binary_sensor.stairs_occupied", "on")
        with self.assertRaises(ServiceValidationError) as refused, self.assertLogs("homeassistant.components.script"):
            await self.script("{{ is_state('binary_sensor.stairs_occupied', 'on') }}")
        self.assertIn("its while 'True' reads no state", str(refused.exception))
        self.assertEqual(self.desk.wishes, {})
        self.assertEqual(self.calls.take(), [])


class ReversedHomeTests(WishCase):
    """A second home: the slots in the reverse order and other sources. The same two wishes show the other one."""

    HOME = "reversed"

    async def test_the_lower_slot_of_the_example_wins_here(self) -> None:
        alarm = await self.wish(slot="alarm", look="alarm_red", address="stairs", source="heat_alarm")
        rule = await self.wish(slot="rule", look="warm_low", address="stairs", source="stair_sensor")
        self.assertEqual(self.calls.take(), [*on(STAIRS, ALARM_RED), *on(STAIRS, WARM_LOW)])
        self.assertEqual(self.winner("light.stairs_lower"), rule)
        await self.release(rule)
        self.assertEqual(self.calls.take(), on(STAIRS, ALARM_RED))
        self.assertEqual(self.winner("light.stairs_lower"), alarm)

    async def test_the_example_homes_sources_are_unknown_here(self) -> None:
        with self.assertRaises(ServiceValidationError):
            await self.wish(slot="alarm", look="alarm_red", address="stairs", source="smoke_alarm")


class StoreTests(WishCase):
    """Spike S4: wishes survive a kill of Home Assistant; the same winners after the start."""

    async def restart(self) -> None:
        await self.kill_and_start()
        self.lamps("off")
        self.looks()
        self.assertTrue(await self.setup_engine())
        await self.start()

    async def test_the_same_winners_after_a_kill_and_a_start(self) -> None:
        stairs = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        reading = await self.wish(slot="hand", look="alarm_red", address="reading_lamp", source="wall_dimmer")
        dusk = await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        before = dict(self.desk.decision.winners)
        waits = dict(self.desk.decision.waits)
        await self.restart()
        self.assertEqual(self.desk.decision.winners, before)
        self.assertEqual(self.desk.decision.waits, waits)
        self.assertEqual(self.calls.take(), [])
        # The id after the restart: its release ends that wish and no other.
        self.assertEqual(await self.release(reading), "released")
        self.assertEqual(self.calls.take(), [DUSK])
        self.assertEqual(self.winner("light.stairs_upper"), stairs)
        self.assertEqual(self.winner("light.library_reading"), dusk)

    async def test_a_restart_in_a_lit_evening(self) -> None:
        library = await self.wish(slot="rule", look="library_bright", address="library", source="dusk_rule")
        stairs = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(len(self.calls.take()), 3)
        await self.kill_and_start()
        self.lamps("on", brightness=60)
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.winner("light.library_ceiling"), library)
        self.assertEqual(self.winner("light.stairs_lower"), stairs)
        self.assertEqual(self.calls.take(), [])

    async def test_the_order_inside_a_slot_survives(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        newer = await self.wish(slot="rule", look="off", address="stairs", source="dusk_rule")
        await self.restart()
        self.assertEqual(self.winner("light.stairs_upper"), newer)
        later = await self.wish(slot="rule", look="alarm_red", address="stairs", source="stairs_motion")
        self.assertEqual(self.winner("light.stairs_upper"), later)

    async def test_an_end_that_passed_while_home_assistant_was_down(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        until = (dt_util.utcnow() + timedelta(seconds=0.3)).isoformat()
        await self.wish(slot="hand", look="off", address="stairs", source="wall_dimmer", until=until)
        await self.kill_and_start()
        await asyncio.sleep(0.4)
        self.lamps("off")
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))

    async def test_a_condition_that_no_longer_holds_at_the_start(self) -> None:
        self.hass.states.async_set("binary_sensor.stairs_occupied", "on")
        occupied = "{{ is_state('binary_sensor.stairs_occupied', 'on') }}"
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion", **{"while": occupied})
        await self.kill_and_start()
        self.lamps("off")
        self.hass.states.async_set("binary_sensor.stairs_occupied", "off")
        self.assertTrue(await self.setup_engine())
        self.assertEqual(len(self.desk.wishes), 1)
        await self.start()
        self.assertEqual(self.desk.wishes, {})
        self.assertEqual(self.calls.take(), [])

    async def test_corrupt_store_at_setup_logs_error_and_starts_empty(self) -> None:
        """B9: corrupt storage file or unreadable version does not crash setup."""
        await self.kill_and_start()
        storage = self.config_dir / ".storage"
        storage.mkdir(exist_ok=True)
        (storage / "tyc_lightdesk.wishes").write_text("{corrupt json", encoding="utf-8")
        self.lamps("off")
        self.looks()
        with self.assertLogs("homeassistant.helpers.storage", "ERROR"):
            self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.desk.wishes, {})

        await self.kill_and_start()
        storage = self.config_dir / ".storage"
        storage.mkdir(exist_ok=True)
        (storage / "tyc_lightdesk.wishes").write_text(
            '{"version": 99, "key": "tyc_lightdesk.wishes", "data": {}}',
            encoding="utf-8",
        )
        self.lamps("off")
        self.looks()
        with self.assertLogs("custom_components.tyc_lightdesk", "ERROR") as logs:
            self.assertTrue(await self.setup_engine())
        self.assertTrue(any("could not be read, starting empty" in line for line in logs.output))
        await self.start()
        self.assertEqual(self.desk.wishes, {})


class ReloadTests(WishCase):
    async def reload_with(self, file: str, text: str) -> None:
        (self.config_dir / "lightdesk" / file).write_text(text, encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()

    async def test_a_lamp_leaves_a_set_while_a_wish_holds_it(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="reading_corner", source="dusk_rule")
        self.assertEqual(self.calls.take(), on(["light.library_reading", "light.library_shelf"], WARM_LOW))
        rooms = (self.config_dir / "lightdesk" / "rooms.yaml").read_text(encoding="utf-8")
        await self.reload_with(
            "rooms.yaml",
            rooms.replace(
                "reading_corner: [light.library_reading, light.library_shelf]",
                "reading_corner: [light.library_reading]",
            ),
        )
        self.assertEqual(self.calls.take(), [])
        self.assertIsNone(self.winner("light.library_shelf"))
        hand = await self.wish(slot="hand", look="alarm_red", address="show_area", source="wall_dimmer")
        await self.release(hand)
        self.assertEqual(self.calls.take(), on(["light.library_shelf", "light.atelier_board"], ALARM_RED))

    async def test_a_wish_whose_look_left_is_dropped(self) -> None:
        await self.wish(slot="rule", look="alarm_red", address="stairs", source="dusk_rule")
        self.calls.take()
        looks = (self.config_dir / "lightdesk" / "looks.yaml").read_text(encoding="utf-8")
        await self.reload_with(
            "looks.yaml",
            looks.replace("  alarm_red:\n    values: {state: on, brightness: 255, rgb_color: [255, 0, 0]}\n", ""),
        )
        self.assertEqual(self.desk.wishes, {})
        self.assertEqual(self.calls.take(), [])
