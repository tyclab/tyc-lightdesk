"""A room that follows presence: a row of the room that says what starts it, who is read in it, its look, its time
and its off. The engine hands the row's wish, times the room, and sends the off itself.

The home `follow` is the example home with such a row on its stairs, whose `hand_off` ends once the stairs are lit.
"""

from __future__ import annotations

import asyncio
import json
import random
from datetime import timedelta

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from custom_components.tyc_lightdesk import DATA
from harness import DOMAIN, EngineCase, put_home

STAIRS = ["light.stairs_upper", "light.stairs_lower"]
MOTION = "binary_sensor.stairs_motion"
DOOR = "binary_sensor.stairs_door"
PRESENCE = "binary_sensor.stairs_presence"
SHOW = "binary_sensor.stairs_show"
TIER = "input_select.stairs_tier"
CLEAR = "input_number.stairs_clear"
KNOB = "event.stairs_knob"
BEFORE = "2026-01-01T08:00:00.000+00:00"
WARM = [("light", "turn_on", {"entity_id": [lamp], "brightness": 60, "color_temp_kelvin": 2400}) for lamp in STAIRS]
RED = [("light", "turn_on", {"entity_id": [lamp], "brightness": 255, "rgb_color": (255, 0, 0)}) for lamp in STAIRS]
OFF = [("light", "turn_off", {"entity_id": [lamp]}) for lamp in STAIRS]


class FollowCase(EngineCase):
    TIME = 0.4
    """Seconds of the stairs' time."""
    UNTIL_LIT = True

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.folder = self.config_dir / "lightdesk"
        put_home(self.folder, "follow")
        if not self.UNTIL_LIT:
            self.rewrite("until_lit: true", "until_lit: false")
        await self.boot_home()
        # An event's time has milliseconds: one in the millisecond the engine began to watch reads as from before.
        await asyncio.sleep(0.002)

    def rewrite(self, old: str, new: str) -> None:
        """The stairs' row with one text replaced."""
        rooms = (self.folder / "rooms.yaml").read_text(encoding="utf-8")
        assert old in rooms, old
        (self.folder / "rooms.yaml").write_text(rooms.replace(old, new), encoding="utf-8")

    async def boot_home(
        self, lamps: str = "off", presence: str = "off", tier: str = "warm_low", knob: str = BEFORE
    ) -> None:
        self.lamps(lamps, **({"brightness": 200} if lamps == "on" else {}))
        self.looks()
        for sensor in (MOTION, DOOR, SHOW):
            self.hass.states.async_set(sensor, "off")
        self.hass.states.async_set(PRESENCE, presence)
        self.hass.states.async_set(TIER, tier)
        self.hass.states.async_set(CLEAR, str(self.TIME))
        self.hass.states.async_set(KNOB, knob, {"event_type": "turn"})
        self.assertTrue(await self.setup_engine())
        await self.start()

    @property
    def desk(self):
        return self.hass.data[DATA]

    def set(self, entity_id: str, state: str, **attributes) -> None:
        self.hass.states.async_set(entity_id, state, attributes)

    def rows_wish(self):
        return next((wish for wish in self.desk.wishes.values() if wish.source == "stairs_motion"), None)

    def holds(self) -> list:
        return [wish for wish in self.desk.wishes.values() if wish.slot == "hand"]

    def end(self):
        return self.desk.holder("stairs")["follow"]["end"]

    async def walk_in(self) -> None:
        self.set(PRESENCE, "on")
        self.set(MOTION, "on")
        await self.settle()

    async def leave(self) -> None:
        self.set(MOTION, "off")
        self.set(PRESENCE, "off")
        await self.settle()

    async def past_the_time(self) -> None:
        await asyncio.sleep(self.TIME + 0.25)
        await self.settle()

    async def lit_by_the_row(self) -> None:
        await self.walk_in()
        self.assertEqual(self.calls.take(), WARM)

    async def lit_by_hand(self) -> None:
        for lamp in STAIRS:
            self.set(lamp, "on", brightness=200)
        await self.settle()


class StartTests(FollowCase):
    async def test_a_start_lights_a_dark_room_and_the_end_sends_the_off(self) -> None:
        await self.walk_in()
        self.assertEqual(self.calls.take(), WARM)
        self.assertEqual((self.rows_wish().look, self.rows_wish().slot), ("warm_low", "rule"))
        self.assertIsNotNone(self.end())
        await self.leave()
        self.assertEqual(self.calls.take(), [])
        await self.past_the_time()
        # The off is the engine's own: it ends the row's wish and takes no hold.
        self.assertEqual(self.calls.take(), OFF)
        self.assertEqual((self.rows_wish(), self.holds(), self.end()), (None, [], None))

    async def test_the_door_starts_the_room_too(self) -> None:
        self.set(DOOR, "on")
        await self.settle()
        self.assertEqual(self.calls.take(), WARM)

    async def test_a_lit_room_keeps_what_it_shows_and_still_goes_dark(self) -> None:
        await self.lit_by_hand()
        await self.walk_in()
        self.assertEqual((self.calls.take(), self.rows_wish()), ([], None))
        await self.leave()
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

    async def test_a_room_lit_by_hand_is_timed_by_a_start_only(self) -> None:
        # Open before the stairs are lit, and no start then: a show had them.
        self.set(SHOW, "on")
        self.set(DOOR, "on")
        self.set(SHOW, "off")
        await self.lit_by_hand()
        self.assertIsNone(self.end())
        # Someone read and gone without a start, a sensor that loses its reading for a moment, the door shut, and one
        # lamp that drops out and comes back beside the lit other: none of them times the stairs.
        for sensor, states in (
            (PRESENCE, ("on", "off")),
            (PRESENCE, (STATE_UNAVAILABLE, "off")),
            (DOOR, ("off",)),
            (STAIRS[0], (STATE_UNAVAILABLE, "on")),
        ):
            for state in states:
                self.set(sensor, state, **({"brightness": 200} if state == "on" and sensor in STAIRS else {}))
                await self.settle()
            self.assertIsNone(self.end(), sensor)
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])

    async def test_a_room_a_higher_slot_holds_gets_no_wish_and_no_time(self) -> None:
        await self.call("wish", slot="hand", look="off", address="stairs", source="wall_dimmer")
        await self.settle()
        self.calls.take()
        await self.walk_in()
        self.assertEqual((self.calls.take(), self.rows_wish(), self.end()), ([], None, None))

    async def test_unless_keeps_a_start_from_lighting_and_from_timing(self) -> None:
        # A show lit the stairs itself: a walk through them switches nothing off.
        self.set(SHOW, "on")
        await self.lit_by_hand()
        await self.walk_in()
        await self.leave()
        self.assertEqual((self.calls.take(), self.rows_wish(), self.end()), ([], None, None))
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])

    async def test_a_look_that_is_none_lights_nothing_and_its_coming_is_a_start_where_someone_is_read(self) -> None:
        self.set(TIER, "none")
        await self.settle()
        await self.walk_in()
        self.assertEqual((self.calls.take(), self.rows_wish(), self.end()), ([], None, None))
        self.set(TIER, "warm_low")
        await self.settle()
        self.assertEqual(self.calls.take(), WARM)
        self.assertIsNotNone(self.end())

    async def test_a_look_that_comes_while_nobody_is_read_starts_nothing(self) -> None:
        self.set(TIER, "none")
        await self.settle()
        self.set(TIER, "warm_low")
        await self.settle()
        self.assertEqual((self.calls.take(), self.rows_wish()), ([], None))

    async def test_a_look_without_a_reading_changes_nothing(self) -> None:
        # What the look's template reads is unavailable for a moment, as when a home reloads its templates.
        await self.lit_by_the_row()
        await self.leave()
        end = self.end()
        for state in (STATE_UNAVAILABLE, STATE_UNKNOWN, "warm_low"):
            self.set(TIER, state)
            await self.settle()
            self.assertEqual((self.rows_wish() is not None, self.end()), (True, end), state)
        self.assertEqual(self.calls.take(), [])
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)
        # Nor is its return a start where someone is read in the dark.
        self.set(PRESENCE, "on")
        self.set(TIER, STATE_UNAVAILABLE)
        self.set(TIER, "warm_low")
        await self.settle()
        self.assertEqual((self.calls.take(), self.rows_wish()), ([], None))


class EndTests(FollowCase):
    async def test_each_edge_of_a_sensor_counts_the_time_anew(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        ends = [self.end()]
        for sensor, state in ((DOOR, "on"), (DOOR, "off"), (PRESENCE, "on"), (PRESENCE, "off")):
            await asyncio.sleep(0.05)
            self.set(sensor, state)
            await self.settle()
            ends.append(self.end())
        self.assertEqual(ends, sorted(set(ends)))
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

    async def test_someone_read_at_the_end_keeps_the_room_and_so_does_no_reading(self) -> None:
        await self.lit_by_the_row()
        for state in ("on", STATE_UNAVAILABLE, STATE_UNKNOWN):
            self.set(PRESENCE, state)
            await self.past_the_time()
            self.assertEqual((self.calls.take(), self.end() is not None), ([], True), state)
        self.hass.states.async_remove(PRESENCE)
        await self.past_the_time()
        self.assertEqual((self.calls.take(), self.end() is not None), ([], True))
        # Back with a reading of nobody: no edge, so the stairs go dark at the end that runs.
        self.set(PRESENCE, "off")
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

    async def test_a_sensor_that_loses_its_reading_for_a_moment_leaves_the_end(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        end = self.end()
        for sensor in (PRESENCE, MOTION):
            self.set(sensor, STATE_UNAVAILABLE)
            self.set(sensor, "off")
            await self.settle()
        self.assertEqual(self.end(), end)

    async def test_the_time_is_read_when_the_end_is_set(self) -> None:
        await self.lit_by_the_row()
        self.set(CLEAR, "30")
        await self.leave()
        end = dt_util.parse_datetime(self.end())
        self.assertGreater(end - dt_util.utcnow(), timedelta(seconds=25))

    async def test_the_wish_ends_when_the_lamps_go_off_from_outside(self) -> None:
        await self.lit_by_the_row()
        for lamp in STAIRS:
            self.set(lamp, "off")
        await self.settle()
        self.assertEqual((self.rows_wish(), self.end(), self.calls.take()), (None, None, []))
        # A lamp that comes back later is not lit: the off from outside holds the stairs by their hand_off.
        self.set(STAIRS[0], STATE_UNAVAILABLE)
        self.set(STAIRS[0], "off")
        await self.settle()
        self.assertEqual([call for call in self.calls.take() if call[1] == "turn_on"], [])

    async def test_a_lit_lamp_that_drops_out_does_not_end_the_wish(self) -> None:
        await self.lit_by_the_row()
        # One lamp of the look is off, as in a look that lights a part; the lit one drops out.
        self.set(STAIRS[1], "off")
        self.set(STAIRS[0], STATE_UNAVAILABLE)
        await self.settle()
        self.assertIsNotNone(self.rows_wish())
        self.calls.take()
        self.set(STAIRS[0], "off")
        await self.settle()
        # Back dark, it gets the look that wins on it: the row's.
        self.assertEqual(self.calls.take(), WARM[:1])

    async def test_lamps_that_come_back_one_by_one_do_not_end_the_wish(self) -> None:
        await self.lit_by_the_row()
        for lamp in STAIRS:
            self.set(lamp, STATE_UNAVAILABLE)
        await self.settle()
        # The one that comes back first reports off: the other may still be lit.
        self.set(STAIRS[1], "off")
        await self.settle()
        self.assertIsNotNone(self.rows_wish())
        self.set(STAIRS[0], "on", brightness=60)
        await self.settle()
        self.assertIsNotNone(self.rows_wish())
        # Every lamp it saw lit is switched off: the room is no longer the row's.
        for lamp in STAIRS:
            self.set(lamp, "off")
        await self.settle()
        self.assertIsNone(self.rows_wish())

    async def test_an_off_ends_the_wish_beside_a_lamp_that_has_no_reading(self) -> None:
        for gone in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            with self.subTest(gone):
                await self.lit_by_the_row()
                self.set(STAIRS[1], gone)
                self.set(STAIRS[0], "off")
                await self.settle()
                # Every lamp that reads is off: the stairs were switched off, and nothing is left to time.
                self.assertEqual((self.rows_wish(), self.end()), (None, None))
                # Back dark, the lamp that was away is not lit, nor is the room once the hold is over.
                self.set(STAIRS[1], "off")
                await self.settle()
                for hold in self.holds():
                    await self.call("release", id=hold.id)
                await self.settle()
                self.assertEqual([call for call in self.calls.take() if call[1] == "turn_on"], [])
                self.set(MOTION, "off")
                self.set(PRESENCE, "off")
                await self.settle()

    async def test_an_off_of_the_last_lit_lamp_ends_the_wish_beside_a_dark_lamp_that_drops_out(self) -> None:
        await self.lit_by_the_row()
        # A look that lights a part: one lamp is off, and that one drops out.
        self.set(STAIRS[1], "off")
        self.set(STAIRS[1], STATE_UNAVAILABLE)
        await self.settle()
        self.assertIsNotNone(self.rows_wish())
        self.set(STAIRS[0], "off")
        await self.settle()
        self.assertEqual((self.rows_wish(), self.end()), (None, None))

    async def test_lamps_that_read_unknown_and_come_back_lit_are_timed(self) -> None:
        await self.lit_by_the_row()
        for lamp in STAIRS:
            self.set(lamp, STATE_UNKNOWN)
        await self.leave()
        await self.past_the_time()
        self.calls.take()
        self.assertEqual((self.rows_wish(), self.end()), (None, None))
        for lamp in STAIRS:
            self.set(lamp, "on", brightness=60)
        await self.settle()
        self.assertIsNotNone(self.end())
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

    async def test_a_dark_room_without_the_wish_is_timed_no_longer(self) -> None:
        # No lamp took the look, and then the wish ends: by its look, by a hand, by a reload of the tables.
        for case in ("look", "hand", "reload"):
            with self.subTest(case):
                self.calls.refuse("light", "turn_on", times=50)
                await self.walk_in()
                self.assertEqual((self.rows_wish() is not None, self.end() is not None), (True, True))
                if case == "look":
                    self.set(TIER, "none")
                elif case == "hand":
                    self.set(KNOB, dt_util.utcnow().isoformat(timespec="milliseconds"), event_type="turn")
                else:
                    self.rewrite("\"{{ states('input_select.stairs_tier') }}\"", "\"{{ 'none' }}\"")
                    await self.hass.services.async_call(DOMAIN, "reload", {}, blocking=True)
                await self.settle()
                self.assertEqual((self.rows_wish(), self.end()), (None, None))
                # Lit by hand after it, the stairs stay lit.
                self.calls.refuse("light", "turn_on", times=0)
                await self.lit_by_hand()
                await self.past_the_time()
                self.assertEqual([call for call in self.calls.take() if call[1] == "turn_off"], [])
                if case == "reload":
                    self.rewrite("\"{{ 'none' }}\"", "\"{{ states('input_select.stairs_tier') }}\"")
                    await self.hass.services.async_call(DOMAIN, "reload", {}, blocking=True)
                for entity_id, state in (
                    (TIER, "warm_low"),
                    (MOTION, "off"),
                    (PRESENCE, "off"),
                    *((x, "off") for x in STAIRS),
                ):
                    self.set(entity_id, state)
                await self.settle()
                for hold in self.holds():
                    await self.call("release", id=hold.id)
                await self.settle()
                self.calls.take()

    async def test_a_wish_of_the_rows_source_times_a_room_that_was_not_timed(self) -> None:
        await self.lit_by_hand()
        self.assertIsNone(self.end())
        await self.call("wish", slot="rule", look="alarm_red", address="stairs", source="stairs_motion")
        await self.settle()
        self.assertIsNotNone(self.end())
        await self.past_the_time()
        self.assertEqual((self.calls.take()[-2:], self.rows_wish()), (OFF, None))

    async def test_a_wish_of_the_rows_source_is_refused_while_the_row_rests(self) -> None:
        self.set(TIER, "none")
        await self.settle()
        with self.assertRaises(HomeAssistantError):
            await self.call("wish", slot="rule", look="alarm_red", address="stairs", source="stairs_motion")
        self.assertEqual((self.rows_wish(), self.calls.take()), (None, []))

    async def test_a_press_of_a_hand_ends_the_wish_and_sends_nothing(self) -> None:
        await self.lit_by_the_row()
        self.set(KNOB, dt_util.utcnow().isoformat(timespec="milliseconds"), event_type="turn")
        await self.settle()
        self.assertEqual((self.rows_wish(), self.calls.take()), (None, []))
        # The room still goes dark at its end.
        await self.leave()
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

    async def test_an_event_from_before_is_no_press(self) -> None:
        await self.lit_by_the_row()
        self.set(KNOB, STATE_UNAVAILABLE)
        self.set(KNOB, BEFORE, event_type="turn")
        await self.settle()
        self.assertIsNotNone(self.rows_wish())

    async def test_the_look_going_ends_the_wish_and_leaves_the_rooms_end(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        end = self.end()
        self.set(TIER, "none")
        await self.settle()
        self.assertEqual((self.rows_wish(), self.end(), self.calls.take()), (None, end, []))
        # Back before the end, the stairs still lit: they go dark at it.
        self.set(TIER, "warm_low")
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

    async def test_a_look_no_lamp_took_is_wanted_no_longer_than_the_rooms_time(self) -> None:
        self.calls.refuse("light", "turn_on", times=50)
        await self.walk_in()
        self.assertIsNotNone(self.rows_wish())
        await self.leave()
        await self.past_the_time()
        made = self.calls.take()
        self.assertEqual((self.rows_wish(), [call for call in made if call[1] == "turn_off"]), (None, []))

    async def test_a_wish_of_the_rows_source_is_the_rows_wish(self) -> None:
        await self.lit_by_the_row()
        await self.call("wish", slot="rule", look="alarm_red", address="stairs", source="stairs_motion")
        await self.settle()
        self.assertEqual(self.calls.take(), RED)
        await self.leave()
        await self.past_the_time()
        self.assertEqual((self.calls.take(), self.rows_wish()), (OFF, None))

    async def test_a_room_that_comes_back_lit_is_timed(self) -> None:
        await self.lit_by_the_row()
        for lamp in STAIRS:
            self.set(lamp, STATE_UNAVAILABLE)
        await self.leave()
        await self.past_the_time()
        self.calls.take()
        self.assertEqual((self.rows_wish(), self.end()), (None, None))
        for lamp in STAIRS:
            self.set(lamp, "on", brightness=60)
        await self.settle()
        self.assertIsNotNone(self.end())
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)


class StartOfHomeAssistantTests(FollowCase):
    TIME = 30

    async def test_a_start_keeps_the_end_to_come(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        end = self.end()
        await self.kill_and_start()
        await self.boot_home(lamps="on")
        self.assertEqual((self.end(), self.calls.take()), (end, []))
        self.assertIsNotNone(self.rows_wish())

    async def test_an_end_that_passed_while_it_was_down_counts_anew(self) -> None:
        await self.lit_by_the_row()
        self.set(CLEAR, "0.2")
        await self.leave()
        await self.kill_and_start()
        await asyncio.sleep(0.3)
        await self.boot_home(lamps="on")
        self.assertEqual((self.calls.take(), self.rows_wish() is not None), ([], True))
        self.assertGreater(dt_util.parse_datetime(self.end()) - dt_util.utcnow(), timedelta(seconds=25))

    async def test_a_lit_room_without_an_end_gets_one_at_the_start(self) -> None:
        await self.kill_and_start()
        await self.boot_home(lamps="on")
        self.assertIsNotNone(self.end())

    async def test_a_room_that_went_dark_while_it_was_down_frees_the_wish(self) -> None:
        await self.lit_by_the_row()
        await self.kill_and_start()
        await self.boot_home(lamps="off", presence="on")
        self.assertEqual((self.rows_wish(), self.calls.take()), (None, []))

    async def test_a_start_with_a_look_that_is_none_frees_the_wish_before_a_lamp_comes_back(self) -> None:
        await self.lit_by_the_row()
        await self.kill_and_start()
        await self.boot_home(lamps=STATE_UNAVAILABLE, tier="none")
        self.assertIsNone(self.rows_wish())
        for lamp in STAIRS:
            self.set(lamp, "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_a_start_after_the_rooms_end_frees_a_wish_whose_room_is_not_lit(self) -> None:
        await self.lit_by_the_row()
        self.set(CLEAR, "0.2")
        await self.leave()
        await self.kill_and_start()
        await asyncio.sleep(0.3)
        # The end passed while Home Assistant was down, and the lamps are not back at the start.
        await self.boot_home(lamps=STATE_UNAVAILABLE)
        self.assertEqual((self.rows_wish(), self.end()), (None, None))
        for lamp in STAIRS:
            self.set(lamp, "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_a_start_with_dark_lamps_leaves_no_end(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        await self.kill_and_start()
        await self.boot_home(lamps="off")
        self.assertEqual((self.rows_wish(), self.end(), self.calls.take()), (None, None, []))

    async def test_a_press_of_a_hand_while_home_assistant_was_down_frees_the_wish(self) -> None:
        await self.lit_by_the_row()
        await self.kill_and_start()
        await asyncio.sleep(0.01)
        pressed = dt_util.utcnow().isoformat(timespec="milliseconds")
        await self.boot_home(lamps="on", presence="on", knob=pressed)
        self.assertEqual((self.rows_wish(), self.calls.take()), (None, []))
        # The lit stairs still go dark at their end.
        self.assertIsNotNone(self.end())

    async def test_a_time_that_cannot_be_read_switches_nothing_off_on_someone(self) -> None:
        await self.lit_by_the_row()
        await self.kill_and_start()
        await self.boot_home(lamps="on", presence="on")
        self.set(CLEAR, STATE_UNAVAILABLE)
        self.desk._quiet_ended("stairs")
        await self.settle()
        self.assertEqual((self.calls.take(), self.rows_wish() is not None, self.end() is not None), ([], True, True))

    async def test_lamps_that_are_not_back_at_a_start_keep_the_wish(self) -> None:
        await self.lit_by_the_row()
        await self.kill_and_start()
        self.lamps(STATE_UNAVAILABLE)
        await self.boot_home_keeping_lamps()
        # No lamp has a reading, and the end is to come: the stairs may still be lit.
        self.assertEqual((self.rows_wish() is not None, self.end() is not None), (True, True))
        self.set(STAIRS[0], "on", brightness=60)
        await self.settle()
        self.assertIsNotNone(self.rows_wish())

    async def test_a_lamp_without_a_reading_at_a_start_keeps_no_wish_of_a_dark_room(self) -> None:
        await self.lit_by_the_row()
        await self.kill_and_start()
        self.lamps(STATE_UNAVAILABLE)
        self.hass.states.async_set(STAIRS[1], "off")
        await self.boot_home_keeping_lamps()
        # The lamps that read are off: a lamp that is away keeps nothing.
        self.assertEqual((self.rows_wish(), self.end()), (None, None))

    async def boot_home_keeping_lamps(self) -> None:
        self.looks()
        for sensor in (MOTION, DOOR, SHOW, PRESENCE):
            self.hass.states.async_set(sensor, "off")
        self.hass.states.async_set(TIER, "warm_low")
        self.hass.states.async_set(CLEAR, str(self.TIME))
        self.hass.states.async_set(KNOB, BEFORE, {"event_type": "turn"})
        self.assertTrue(await self.setup_engine())
        await self.start()


class KeptEndTests(FollowCase):
    TIME = 1.0

    async def test_an_end_kept_over_a_start_switches_the_room_off_at_its_time(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        end = dt_util.parse_datetime(self.end())
        await self.kill_and_start()
        await self.boot_home(lamps="on")
        self.assertEqual(self.calls.take(), [])
        await asyncio.sleep(max(0.0, (end - dt_util.utcnow()).total_seconds()) + 0.25)
        await self.settle()
        self.assertEqual(self.calls.take(), OFF)


class ReloadTests(FollowCase):
    async def reload(self) -> None:
        await self.hass.services.async_call(DOMAIN, "reload", {}, blocking=True)
        await self.settle()

    async def test_a_row_that_goes_takes_its_wish_and_its_end_with_it(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        rooms = (self.folder / "rooms.yaml").read_text(encoding="utf-8")
        start, rest = rooms.split("    follow:\n")
        (self.folder / "rooms.yaml").write_text(start + rest[rest.index("    hand_off:") :], encoding="utf-8")
        await self.reload()
        self.assertEqual((self.rows_wish(), "follow" in self.desk.holder("stairs")), (None, False))
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])

    async def test_a_row_whose_look_is_none_after_a_reload_has_no_wish(self) -> None:
        await self.lit_by_the_row()
        self.rewrite("\"{{ states('input_select.stairs_tier') }}\"", "\"{{ 'none' }}\"")
        await self.reload()
        self.assertIsNone(self.rows_wish())

    async def test_a_row_that_comes_takes_the_wish_of_its_source(self) -> None:
        self.rewrite("source: stairs_motion", "source: dusk_rule")
        await self.reload()
        # One lamp lit: its off is the only report to come.
        self.set(STAIRS[0], "on", brightness=60)
        await self.call(
            "wish", slot="rule", look="warm_low", address="reading_lamp_of_the_stairs", source="stairs_motion"
        )
        await self.settle()
        self.rewrite("source: dusk_rule", "source: stairs_motion")
        await self.reload()
        # The wish is the row's now, so the stairs are timed.
        self.assertIsNotNone(self.end())
        self.set(STAIRS[0], "off")
        await self.settle()
        self.assertIsNone(self.rows_wish())

    async def test_a_reload_keeps_a_wish_no_lamp_took_yet(self) -> None:
        self.calls.refuse("light", "turn_on", times=50)
        await self.walk_in()
        end = self.end()
        await self.reload()
        # The tables did not change: the wish is wanted as long as before.
        self.assertEqual((self.rows_wish() is not None, self.end()), (True, end))

    async def test_a_row_whose_presence_now_reads_someone_keeps_the_room(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        self.set("binary_sensor.stairs_watch", "on")
        self.rewrite("presence: binary_sensor.stairs_presence # who", "presence: binary_sensor.stairs_watch # who")
        await self.reload()
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])


class UntilLitTests(FollowCase):
    async def hold_by_an_off_from_outside(self) -> None:
        await self.lit_by_hand()
        for lamp in STAIRS:
            self.set(lamp, "off")
        await self.settle()
        self.assertEqual(len(self.holds()), 1)

    async def test_a_lamp_lit_again_ends_the_rooms_holds(self) -> None:
        await self.hold_by_an_off_from_outside()
        self.set(STAIRS[0], "on", brightness=120)
        await self.settle()
        self.assertEqual((self.holds(), self.calls.take()), ([], []))

    async def test_a_lamp_that_comes_back_lit_ends_no_hold(self) -> None:
        await self.hold_by_an_off_from_outside()
        self.calls.take()
        self.set(STAIRS[0], STATE_UNAVAILABLE)
        self.set(STAIRS[0], "on", brightness=120)
        await self.settle()
        self.assertEqual((len(self.holds()), self.calls.take()), (1, OFF[:1]))

    async def test_a_signals_blink_ends_no_hold(self) -> None:
        await self.hold_by_an_off_from_outside()
        await self.call("command", action="signal", address="stairs", source="wall_dimmer", blinks=1, period=0.1)
        await asyncio.sleep(0.6)
        await self.settle()
        self.assertEqual(len(self.holds()), 1)


class WithoutUntilLitTests(UntilLitTests):
    UNTIL_LIT = False

    async def test_a_lamp_lit_again_ends_the_rooms_holds(self) -> None:
        await self.hold_by_an_off_from_outside()
        self.set(STAIRS[0], "on", brightness=120)
        await self.settle()
        self.assertEqual(len(self.holds()), 1)


class WalkTests(FollowCase):
    """Whatever happens to the stairs, and in whatever order, the row's state stays whole: a wish of the row has an
    end, an end has its timer, a row that rests has no wish, dark stairs without the wish have no end, the store says
    what the engine holds, and a walk afterwards still lights the stairs and lets them go dark.

    The order comes from a seed, so a failure names the seed and the steps that led to it."""

    TIME = 0.3
    SEEDS = (1, 2, 3, 4, 5, 6)
    STEPS = 70
    WORLD = (*STAIRS, MOTION, DOOR, PRESENCE, SHOW, TIER, CLEAR, KNOB)

    def steps(self) -> list[tuple[str, tuple]]:
        readings = ("on", "off", STATE_UNAVAILABLE, STATE_UNKNOWN)
        steps: list[tuple[str, tuple]] = []
        for lamp in STAIRS:
            steps += [("set", (lamp, state)) for state in readings] * 2
        for sensor in (MOTION, DOOR, PRESENCE):
            steps += [
                ("set", (sensor, state)) for state in ("on", "off", "on", "off", STATE_UNAVAILABLE, STATE_UNKNOWN)
            ]
        steps += [("set", (TIER, state)) for state in ("warm_low", "warm_low", "none", STATE_UNAVAILABLE)]
        steps += [("set", (CLEAR, state)) for state in (str(self.TIME), STATE_UNAVAILABLE)]
        steps += [("set", (SHOW, state)) for state in ("on", "off", "off")]
        steps += [("press", ()), ("rule", ()), ("release", ()), ("reload", ())]
        steps += [("wait", ())] * 6
        steps += [("restart", (how, lamps)) for how in ("stop", "kill") for lamps in ("there", "late", "late restored")]
        return steps

    def world(self) -> dict:
        return {entity_id: self.hass.states.get(entity_id) for entity_id in self.WORLD}

    async def boot_world(self, world: dict, lamps: str) -> None:
        """Home Assistant starts with what the home showed; with `lamps` late, they have no reading at the start and
        report afterwards, one by one."""
        for entity_id, state in world.items():
            if state is None:
                continue
            if entity_id in STAIRS and lamps != "there":
                self.hass.states.async_set(
                    entity_id, STATE_UNAVAILABLE, {"restored": True} if lamps == "late restored" else {}
                )
            else:
                self.hass.states.async_set(entity_id, state.state, state.attributes)
        self.looks()
        self.assertTrue(await self.setup_engine())
        await self.start()
        if lamps != "there":
            for lamp in reversed(STAIRS):
                if (state := world[lamp]) is not None:
                    self.hass.states.async_set(lamp, state.state, state.attributes)
                    await self.settle()

    async def do(self, step: str, args: tuple, before: str | None) -> None:
        if step == "set":
            entity_id, state = args
            attributes = {"brightness": 200} if (entity_id in STAIRS and state == "on") else {}
            self.set(entity_id, state, **attributes)
        elif step == "press":
            self.set(KNOB, dt_util.utcnow().isoformat(timespec="milliseconds"), event_type="turn")
        elif step == "rule":
            try:
                await self.call("wish", slot="rule", look="alarm_red", address="stairs", source="stairs_motion")
            except HomeAssistantError:
                pass
        elif step == "release":
            for hold in self.holds():
                await self.call("release", id=hold.id)
        elif step == "reload":
            await self.hass.services.async_call(DOMAIN, "reload", {}, blocking=True)
        elif step == "wait":
            await asyncio.sleep(self.TIME + 0.1)
        elif step == "restart":
            how, lamps = args
            world = self.world()
            await self.settle()
            await self.kill_and_start()
            if how == "kill" and before is not None:
                # Killed before the last step's writes reached the disk.
                (self.config_dir / ".storage" / "tyc_lightdesk.wishes").write_text(before, encoding="utf-8")
            await self.boot_world(world, lamps)
        await self.settle()

    def stored(self) -> str | None:
        path = self.config_dir / ".storage" / "tyc_lightdesk.wishes"
        return path.read_text(encoding="utf-8") if path.exists() else None

    def whole(self) -> str | None:
        """What is broken in the row's state, or None."""
        desk = self.desk
        row = desk.tables.follows["stairs"]
        wish, end = desk._row_wish(row), desk.quiet.get("stairs")
        states = [state.state if (state := self.hass.states.get(lamp)) else None for lamp in STAIRS]
        if wish is not None and end is None:
            return "the row's wish has no end"
        if (end is not None) != ("stairs" in desk.quiet_timers):
            return "an end without its timer, or a timer without its end"
        if wish is not None and desk._row_rests(row):
            return "a wish of a row that rests"
        if wish is None and end is not None and all(state == "off" for state in states):
            return "dark stairs without the wish have an end"
        if not any(state in ("on", "off") for state in states) and "stairs" not in desk.rooms_away:
            return "no lamp has a reading, and the stairs do not count as away"
        stored = json.loads(self.stored() or "{}").get("data", {})
        if stored.get("quiet", {}) != {room: until.isoformat() for room, until in desk.quiet.items()}:
            return "the store's ends are not the engine's"
        if {item["id"] for item in stored.get("wishes", [])} != set(desk.wishes):
            return "the store's wishes are not the engine's"
        return None

    async def until(self, check, within: float = 10.0) -> bool:
        """Wait for `check()` to hold, however slow the machine is; False where it never does."""
        deadline = asyncio.get_running_loop().time() + within
        while True:
            await self.settle()
            if check():
                return True
            if asyncio.get_running_loop().time() > deadline:
                return False
            await asyncio.sleep(0.05)

    async def a_walk_still_works(self) -> str | None:
        """After everything: the home as at a quiet moment, then a walk over dark stairs lights them, and they go
        dark at their end."""
        for entity_id, state in ((TIER, "warm_low"), (CLEAR, str(self.TIME)), (SHOW, "off"), (PRESENCE, "off")):
            self.set(entity_id, state)
        for entity_id in (MOTION, DOOR, *STAIRS):
            self.set(entity_id, "off")
        await self.settle()
        for hold in self.holds():
            await self.call("release", id=hold.id)
        if not await self.until(lambda: self.rows_wish() is None and self.end() is None):
            return "a wish or an end is left on dark, quiet stairs"
        self.calls.take()
        made: list[str] = []

        def calls(wanted: list[str]) -> bool:
            made.extend(call[1] for call in self.calls.take())
            return made[: len(wanted)] == wanted

        # However slow the machine: the stairs may already be dark again when the calls are read.
        lit = ["turn_on", "turn_on"]
        self.set(MOTION, "on")
        if not await self.until(lambda: calls(lit)):
            return f"a walk no longer lights the stairs: {made}"
        self.set(MOTION, "off")
        dark = [*lit, "turn_off", "turn_off"]
        if not await self.until(lambda: calls(dark) and made == dark and not self.rows_wish() and not self.end()):
            return f"the stairs no longer go dark at their end: {made}"
        return None

    async def test_any_order_of_events_leaves_the_rows_state_whole(self) -> None:
        steps = self.steps()
        for seed in self.SEEDS:
            order = random.Random(seed)
            done: list[str] = []
            before = None
            for number in range(self.STEPS):
                step, args = order.choice(steps)
                stored = self.stored()
                await self.do(step, args, before)
                before = stored
                done.append(" ".join((step, *map(str, args))))
                if broken := self.whole():
                    self.fail(f"seed {seed}, step {number}: {broken}; the steps before it: {done[-12:]}")
            if broken := await self.a_walk_still_works():
                self.fail(f"seed {seed}, after {self.STEPS} steps: {broken}; the last steps: {done[-12:]}")
            self.calls.take()
