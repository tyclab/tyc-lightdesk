"""A room that follows presence: a row of the room that says what starts it, who is read in it, its look, its time
and its off. The engine hands the row's wish, times the room, and sends the off itself.

The home `follow` is the example home with such a row on its stairs, whose `hand_off` ends once the stairs are lit.
"""

from __future__ import annotations

import asyncio
import json
import random
from datetime import timedelta
from pathlib import Path

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from custom_components.tyc_lightdesk import DATA
from custom_components.tyc_lightdesk import engine as engine_module
from custom_components.tyc_lightdesk.tables import is_template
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
    HOME = "follow"
    TIME = 0.4
    """Seconds of the stairs' time."""
    UNTIL_LIT = True

    @property
    def folder(self) -> Path:
        """The tables' folder of the Home Assistant that runs now: a kill moves it with the configuration."""
        return self.config_dir / "lightdesk"

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        put_home(self.folder, self.HOME)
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

    async def test_a_lamp_lit_by_hand_after_the_lamps_came_back_dark_is_not_timed(self) -> None:
        # A bridge was away; one lamp came back dark, the other stays away.
        for lamp in STAIRS:
            self.set(lamp, STATE_UNAVAILABLE)
        await self.settle()
        self.set(STAIRS[0], "off")
        await self.settle()
        # Lit by hand later, with no walk: a lamp that had its reading brings no room back.
        self.set(STAIRS[0], "on", brightness=200)
        await self.settle()
        self.assertIsNone(self.end())
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])

    async def test_one_lamp_that_comes_back_lit_beside_a_lamp_that_kept_its_reading_times_nothing(self) -> None:
        original = engine_module.RETURN
        engine_module.RETURN = 0.2
        self.addCleanup(setattr, engine_module, "RETURN", original)
        for lit in ("on", "off"):
            with self.subTest(other=lit):
                # The other lamp keeps its reading, lit or dark, for longer than a return takes.
                self.set(STAIRS[1], lit, **({"brightness": 200} if lit == "on" else {}))
                self.set(STAIRS[0], STATE_UNAVAILABLE)
                await asyncio.sleep(0.3)
                self.set(STAIRS[0], "on", brightness=200)
                await self.settle()
                self.assertIsNone(self.end())
                for lamp in STAIRS:
                    self.set(lamp, "off")
                await self.settle()
                for hold in self.holds():
                    await self.call("release", id=hold.id)
        # Nor does a lamp that comes back lit longer after the other came back than a return takes.
        for lamp in STAIRS:
            self.set(lamp, STATE_UNAVAILABLE)
        await self.settle()
        self.set(STAIRS[1], "off")
        await asyncio.sleep(0.3)
        self.set(STAIRS[0], "on", brightness=200)
        await self.settle()
        self.assertIsNone(self.end())

    async def test_a_room_whose_dark_lamp_comes_back_first_is_timed(self) -> None:
        for lamp in STAIRS:
            self.set(lamp, STATE_UNAVAILABLE)
        await self.settle()
        self.set(STAIRS[1], "off")
        self.set(STAIRS[0], "on", brightness=200)
        await self.settle()
        self.assertIsNotNone(self.end())
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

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
        # One lamp of the look is off, as in a look that lights a part; later the lit one drops out.
        self.set(STAIRS[1], "off")
        await self.settle()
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

    async def test_lamps_that_swap_in_one_turn_are_not_switched_off(self) -> None:
        # A look that lights other lamps than the look before it: one report says off, the next says on.
        await self.lit_by_the_row()
        self.set(STAIRS[1], "off")
        await self.settle()
        end = self.end()
        self.set(STAIRS[0], "off")
        self.set(STAIRS[1], "on", brightness=60)
        await self.settle()
        self.assertEqual((self.rows_wish() is not None, self.end(), self.holds()), (True, end, []))
        # The same in a room lit by hand: no hold, and the end stays.
        self.set(KNOB, dt_util.utcnow().isoformat(timespec="milliseconds"), event_type="turn")
        await self.settle()
        self.assertIsNone(self.rows_wish())
        self.set(STAIRS[1], "off")
        self.set(STAIRS[0], "on", brightness=60)
        await self.settle()
        self.assertEqual((self.end(), self.holds()), (end, []))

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


class SignalTests(FollowCase):
    TIME = 30

    async def test_a_signals_blink_times_nothing(self) -> None:
        for lamp in STAIRS:
            self.set(lamp, STATE_UNAVAILABLE)
        await self.settle()
        self.set(STAIRS[0], "off")
        await self.settle()
        await self.call("command", action="signal", address="stairs", source="wall_dimmer", blinks=1, period=0.1)
        await asyncio.sleep(0.6)
        await self.settle()
        self.assertEqual((self.rows_wish(), self.end()), (None, None))
        # Nor does a blink in a room lit by hand.
        self.set(STAIRS[0], "on", brightness=200)
        await self.settle()
        await self.call("command", action="signal", address="stairs", source="wall_dimmer", blinks=1, period=0.1)
        await asyncio.sleep(0.6)
        await self.settle()
        self.assertEqual((self.rows_wish(), self.end()), (None, None))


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

    async def test_a_row_with_another_source_leaves_no_end_on_a_dark_room(self) -> None:
        self.calls.refuse("light", "turn_on", times=50)
        await self.walk_in()
        self.assertEqual((self.rows_wish() is not None, self.end() is not None), (True, True))
        self.rewrite("source: stairs_motion", "source: dusk_rule")
        await self.reload()
        # The wish went with the row it was handed for, and the stairs are dark: nothing is left to time.
        self.assertEqual((self.rows_wish(), self.end()), (None, None))
        self.calls.refuse("light", "turn_on", times=0)
        await self.lit_by_hand()
        await self.past_the_time()
        self.assertEqual([call for call in self.calls.take() if call[1] == "turn_off"], [])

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
    """Whatever happens to two rooms with a rule row, and in whatever order, each row's state stays whole and the
    engine makes no call it has no reason for.

    After every step, per room: a wish of the row has an end; an end has its timer and lies within the row's time; a
    row that rests has no wish; a wish stands only while no hand was pressed since it began; the row gave the look
    its template reads; a dark room without the wish has no end, unless a lamp that was lit lost its reading; a room
    without a row has no end. The store holds the ends and the wishes the engine holds. And the calls: a room gets
    an end only by what times a room (a start, a rule's wish, a lamp that comes back lit, a start of Home Assistant,
    a reload); a lamp is lit only for the row's wish and never under a hold; the row's off goes out only while
    nobody is read. After the last step a walk through each room still lights it, and it goes dark at its end.

    The order comes from a seed, so a failure names the seed and the steps that led to it."""

    HOME = "walk"
    TIME = 0.3
    SEEDS = (1, 2, 7, 81, 91, 98, 69, 76)
    """On release 0.4.2 the walks of 7 and 81 time a room that a hand lit after a bridge left a lamp behind, those
    of 91 and 98 leave an end behind a signal's blink, and those of 69 and 76 leave one behind a reload that gave the
    row another source."""
    STEPS = 80
    LIBRARY = ("light.library_ceiling", "light.library_reading", "light.library_shelf")
    WATCH = "binary_sensor.stairs_watch"
    ROOMS = {
        "stairs": {"lamps": tuple(STAIRS), "starts": (MOTION, DOOR), "presence": PRESENCE, "source": "stairs_motion"},
        "library": {
            "lamps": LIBRARY,
            "starts": ("binary_sensor.library_motion",),
            "presence": "binary_sensor.library_presence",
            "source": "library_motion",
        },
    }
    SENSORS = (MOTION, DOOR, PRESENCE, WATCH, "binary_sensor.library_motion", "binary_sensor.library_presence")
    WORLD = (*STAIRS, *LIBRARY, *SENSORS, SHOW, TIER, CLEAR, KNOB)
    EDITS = {
        "source": ("source: stairs_motion", "source: spare_rule"),
        "look": ("\"{{ states('input_select.stairs_tier') }}\" # a name", "\"{{ 'none' }}\" # a name"),
        "presence": ("presence: binary_sensor.stairs_presence # who", "presence: binary_sensor.stairs_watch # who"),
    }
    """What a reload may change in the stairs' row; the edit `row` takes the row away."""

    async def asyncSetUp(self) -> None:
        original = engine_module.UNREAD_CLEAR
        engine_module.UNREAD_CLEAR = self.TIME
        self.addCleanup(setattr, engine_module, "UNREAD_CLEAR", original)
        self.edits: set[str] = set()
        self.lit_last: dict[str, bool] = {}
        """Per lamp, whether its last reading was on: without a reading now, it may still be lit."""
        await super().asyncSetUp()
        self.base = (self.folder / "rooms.yaml").read_text(encoding="utf-8")

    async def boot_home(self, **_: str) -> None:
        self.lamps("off")
        self.looks()
        for sensor in (*self.SENSORS, SHOW):
            self.hass.states.async_set(sensor, "off")
        self.hass.states.async_set(TIER, "warm_low")
        self.hass.states.async_set(CLEAR, str(self.TIME))
        self.hass.states.async_set(KNOB, BEFORE, {"event_type": "turn"})
        self.assertTrue(await self.setup_engine())
        await self.start()

    # The steps

    def sets(self) -> list[tuple[str, str]]:
        readings = ("on", "off", STATE_UNAVAILABLE, STATE_UNKNOWN)
        sets = [(lamp, state) for lamp in (*STAIRS, *self.LIBRARY) for state in readings] * 2
        sets += [(sensor, state) for sensor in self.SENSORS for state in ("on", "off", "on", "off", *readings[2:])]
        sets += [(TIER, state) for state in ("warm_low", "warm_low", "alarm_red", "none", *readings[2:])]
        sets += [(CLEAR, state) for state in (str(self.TIME), str(self.TIME), *readings[2:], "0", "-1", "soon")]
        sets += [(SHOW, state) for state in ("on", "off", "off", *readings[2:])]
        return sets

    def steps(self) -> list[tuple[str, tuple]]:
        steps: list[tuple[str, tuple]] = [("set", change) for change in self.sets()]
        steps += [("pair", ())] * 8
        steps += [("knob", (what,)) for what in ("press", "press", "away", "back")]
        for room in self.ROOMS:
            steps += [("rule", (room,)), ("signal", (room,)), ("signal", (room,)), ("over", (room,))]
            steps += [("refused walk", (room,))] * 3
            steps += [
                ("outage", (room, state, stays)) for state in (STATE_UNAVAILABLE, STATE_UNKNOWN) for stays in (0, 1)
            ]
        steps += [("release", ()), ("reload", ()), ("refuse", ()), ("answer", ())]
        steps += [("edit", (what,)) for what in (*self.EDITS, "row")] * 2
        steps += [("wait", ())] * 8
        steps += [
            ("restart", (how, lamps))
            for how in ("stop", "kill")
            for lamps in ("there", "late", "late restored", "late, one stays away")
        ]
        return steps

    def world(self) -> dict[str, tuple[str, dict]]:
        states = {entity_id: self.hass.states.get(entity_id) for entity_id in self.WORLD}
        return {entity_id: (state.state, dict(state.attributes)) for entity_id, state in states.items() if state}

    @staticmethod
    def shown(entity_id: str, state: str) -> dict:
        if entity_id == KNOB:
            return {"event_type": "turn"}
        return {"brightness": 200} if entity_id.startswith("light.") and state == "on" else {}

    def write_rooms(self) -> None:
        """The walk's tables with the edits a reload brought."""
        rooms = self.base
        for edit in self.edits & set(self.EDITS):
            old, new = self.EDITS[edit]
            assert old in rooms, old
            rooms = rooms.replace(old, new)
        if "row" in self.edits:
            start, rest = rooms.split("  stairs:\n")
            head, tail = rest.split("    follow:\n")
            rooms = start + "  stairs:\n" + head + tail[tail.index("    hand_off:") :]
        (self.folder / "rooms.yaml").write_text(rooms, encoding="utf-8")

    async def reload(self) -> None:
        self.write_rooms()
        await self.hass.services.async_call(DOMAIN, "reload", {}, blocking=True)

    async def boot_world(self, world: dict, lamps: str, order: random.Random) -> None:
        """Home Assistant starts with what the home showed. Late lamps have no reading at the start and report
        afterwards, one by one in any order; one of them may stay away."""
        late = [lamp for lamp in (*STAIRS, *self.LIBRARY) if lamp in world] if lamps != "there" else []
        for entity_id, (state, attributes) in world.items():
            if entity_id in late:
                self.hass.states.async_set(
                    entity_id, STATE_UNAVAILABLE, {"restored": True} if "restored" in lamps else {}
                )
            else:
                self.hass.states.async_set(entity_id, state, attributes)
        self.looks()
        self.assertTrue(await self.setup_engine())
        await self.start()
        order.shuffle(late)
        for lamp in late[1:] if "stays away" in lamps else late:
            self.hass.states.async_set(lamp, *world[lamp])
            await self.settle()

    async def do(self, step: str, args: tuple, order: random.Random, before: str | None) -> str:
        """One step; answers with what it did, for the report of a failure."""
        said = " ".join((step, *map(str, args)))
        if step == "set":
            self.set(args[0], args[1], **self.shown(*args))
        elif step == "pair":
            # Two changes in one turn: nothing runs between them.
            changes = [order.choice(self.sets()) for _ in range(2)]
            for entity_id, state in changes:
                self.set(entity_id, state, **self.shown(entity_id, state))
            said = "pair " + " + ".join(f"{entity_id} {state}" for entity_id, state in changes)
        elif step == "knob":
            if args[0] == "away":
                self.set(KNOB, STATE_UNAVAILABLE)
            else:
                # A press, or the last event given back after the knob was away.
                stamp = dt_util.utcnow().isoformat(timespec="milliseconds") if args[0] == "press" else self.pressed
                self.pressed = stamp
                self.set(KNOB, stamp, event_type="turn")
        elif step == "rule":
            if (row := self.desk.tables.follows.get(args[0])) is not None:
                try:
                    await self.call("wish", slot="rule", look="alarm_red", address=args[0], source=row.source)
                except HomeAssistantError:
                    pass
        elif step == "signal":
            try:
                await self.call("command", action="signal", address=args[0], source="wall_dimmer", blinks=1, period=0.1)
            except HomeAssistantError:
                pass
            await asyncio.sleep(0.45)
        elif step == "outage":
            # A bridge that is away and comes back: every lamp of the room loses its reading and gets it back in
            # any order, lit or dark; one of them may stay away.
            room, gone, stays = args
            lamps = list(self.ROOMS[room]["lamps"])
            for lamp in lamps:
                self.set(lamp, gone)
            await self.settle()
            order.shuffle(lamps)
            back = [(lamp, order.choice(("on", "off"))) for lamp in lamps[stays:]]
            for lamp, state in back:
                self.set(lamp, state, **self.shown(lamp, state))
                await self.settle()
            said += " back: " + ", ".join(f"{lamp} {state}" for lamp, state in back)
        elif step == "over":
            # A wish of a higher slot over the room, as a home that is left: its look switches the room off.
            await self.call("wish", slot="away", look="off", address=args[0], source="away_mode")
        elif step == "release":
            for over in self.over():
                await self.call("release", id=over.id)
        elif step == "reload":
            await self.reload()
        elif step == "edit":
            self.edits ^= {args[0]}
            await self.reload()
        elif step == "refused walk":
            # Someone walks in and stays, and no lamp takes the look: the wish stands over a dark room.
            self.calls.refuse("light", "turn_on", times=50)
            start = self.ROOMS[args[0]]["starts"][0]
            self.set(self.ROOMS[args[0]]["presence"], "on")
            self.set(start, "off")
            self.set(start, "on")
            said = f"set {start} on"
        elif step == "refuse":
            self.calls.refuse("light", "turn_on", times=order.choice((1, 2, 50)))
        elif step == "answer":
            self.calls.refuse("light", "turn_on", times=0)
        elif step == "wait":
            await asyncio.sleep(self.TIME + 0.1)
        elif step == "restart":
            how, lamps = args
            down = order.choice(("at once", "past the end", "changed"))
            said += f", {down}"
            world = self.world()
            refused = dict(self.calls.refused)
            await self.settle()
            gone = self.desk
            await self.kill_and_start()
            # Nothing of the Home Assistant that is gone runs on: its timers would fire in this test's loop.
            for timers in (gone.quiet_timers, gone.timers):
                for cancel in timers.values():
                    cancel()
                timers.clear()
            self.calls.refused.update(refused)
            if how == "kill" and before is not None:
                # Killed before the last step's writes reached the disk.
                (self.config_dir / ".storage" / "tyc_lightdesk.wishes").write_text(before, encoding="utf-8")
            if down == "past the end":
                await asyncio.sleep(self.TIME + 0.1)
            elif down == "changed":
                # What changed in the home while Home Assistant was down: it only sees the result.
                entity_id, state = order.choice(self.sets())
                world[entity_id] = (state, self.shown(entity_id, state))
                said += f" ({entity_id} {state} meanwhile)"
            await self.boot_world(world, lamps, order)
        await self.settle()
        return said

    # What must hold

    def stored(self) -> str | None:
        path = self.config_dir / ".storage" / "tyc_lightdesk.wishes"
        return path.read_text(encoding="utf-8") if path.exists() else None

    def over(self) -> list:
        """The wishes of the slots above the rules': a hand's holds and a home that is left."""
        return [wish for wish in self.desk.wishes.values() if wish.slot in ("hand", "away")]

    def held(self, room: str) -> bool:
        lamps = set(self.ROOMS[room]["lamps"])
        return any(lamps & set(self.desk.tables.lamps(over.address) or ()) for over in self.over())

    def seen(self) -> dict[str, dict]:
        """Per room, what the engine holds for it and what its entities read."""
        desk, seen = self.desk, {}
        for room, home in self.ROOMS.items():
            row = desk.tables.follows.get(room)
            presence = self.hass.states.get(row.presence if row else home["presence"])
            seen[room] = {
                "row": row,
                "wish": desk._row_wish(row) if row else None,
                "end": desk.quiet.get(room),
                "held": self.held(room),
                "lamps": {
                    lamp: state.state if (state := self.hass.states.get(lamp)) else None for lamp in home["lamps"]
                },
                "presence": presence.state if presence else None,
            }
        return seen

    def whole(self) -> str | None:
        """What is broken in what the engine keeps, or None."""
        desk = self.desk
        now = dt_util.utcnow()
        tier = self.hass.states.get(TIER)
        for room, seen in self.seen().items():
            row, wish, end, lamps = seen["row"], seen["wish"], seen["end"], seen["lamps"]
            for lamp, state in lamps.items():
                if state in ("on", "off"):
                    self.lit_last[lamp] = state == "on"
            if (end is not None) != (room in desk.quiet_timers):
                return f"{room}: an end without its timer, or a timer without its end"
            if row is None:
                if end is not None:
                    return f"{room}: an end in a room without a row"
                continue
            if wish is not None and end is None:
                return f"{room}: the row's wish has no end"
            if end is not None and not -2 < (end - now).total_seconds() < self.TIME + 1:
                return f"{room}: an end {(end - now).total_seconds():.1f} s away, with a time of {self.TIME} s"
            if wish is not None and desk._row_rests(row):
                return f"{room}: a wish of a row that rests"
            if wish is not None and any(desk._pressed_since(hand, wish.started) for hand in row.hands):
                return f"{room}: a wish that stands after a press of its hand"
            if (
                is_template(row.look)
                and "states(" in row.look
                and tier
                and tier.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            ):
                gives = tier.state if tier.state in ("warm_low", "alarm_red") else None
                if desk.row_looks.get(room, "never read") != gives:
                    return f"{room}: the row gave {desk.row_looks.get(room, 'no look yet')}, its template reads {gives}"
            readings = [state for state in lamps.values() if state in ("on", "off")]
            maybe_lit = any(self.lit_last.get(lamp) for lamp, state in lamps.items() if state not in ("on", "off"))
            if wish is None and end is not None and readings and "on" not in readings and not maybe_lit:
                return f"{room}: a dark room without the wish has an end"
        stored = json.loads(self.stored() or "{}").get("data", {})
        if stored.get("quiet", {}) != {room: until.isoformat() for room, until in desk.quiet.items()}:
            return "the store's ends are not the engine's"
        if {item["id"] for item in stored.get("wishes", [])} != set(desk.wishes):
            return "the store's wishes are not the engine's"
        return None

    def may_time(self, room: str, step: str, args: tuple, said: str, before: dict) -> bool:
        """Whether the step is one of the things that time a room."""
        home = self.ROOMS[room]
        if step in ("restart", "reload", "edit"):
            return True
        if step in ("rule", "outage", "refused walk"):
            return args[0] == room
        if step not in ("set", "pair"):
            return False
        changes = [tuple(part.split(" ")) for part in said.removeprefix("pair ").removeprefix("set ").split(" + ")]
        read = dict(before[room]["lamps"])
        for entity_id, state in changes:
            if entity_id == TIER or (entity_id in home["starts"] and state == "on"):
                return True
            # A lamp that comes back lit; one switched on by a hand had a reading before.
            if entity_id in home["lamps"]:
                if state == "on" and read[entity_id] not in ("on", "off"):
                    return True
                read[entity_id] = state
        return False

    def unasked(self, step: str, args: tuple, said: str, before: dict, after: dict, made: list) -> str | None:
        """A call or an end the engine had no reason for, or None."""
        plain = step in ("set", "pair", "wait", "knob", "rule", "release", "refuse", "answer", "refused walk", "over")
        for room, home in self.ROOMS.items():
            was, now = before[room], after[room]
            calls = [action for _, action, data in made if set(data.get("entity_id", [])) & set(home["lamps"])]
            timed = self.may_time(room, step, args, said, before)
            if was["end"] is None and now["end"] is not None and not timed:
                return f"{room}: timed by a step that times no room"
            if step in ("signal", "restart", "outage"):
                continue
            # On a slow machine a start's wish may have come and gone within its own step.
            if "turn_on" in calls and was["wish"] is None and now["wish"] is None and not timed:
                return f"{room}: a lamp lit without the row's wish"
            if "turn_on" in calls and was["held"] and now["held"]:
                return f"{room}: a lamp lit under a hold"
            if plain and "turn_off" in calls and not was["held"] and not now["held"]:
                if now["presence"] != "off":
                    return f"{room}: switched off while its presence reads {now['presence']}"
                if was["end"] is None and not timed:
                    return f"{room}: switched off without an end"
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

    async def quiet_home(self) -> bool:
        """The tables as they were and the home as at a quiet moment: dark, nobody read, nothing held. Whether no
        wish and no end is left then."""
        self.edits.clear()
        self.calls.refuse("light", "turn_on", times=0)
        await self.reload()
        for entity_id, state in ((TIER, "warm_low"), (CLEAR, str(self.TIME)), (SHOW, "off")):
            self.set(entity_id, state)
        for entity_id in (*self.SENSORS, *STAIRS, *self.LIBRARY):
            self.set(entity_id, "off")
        await self.settle()
        for over in self.over():
            await self.call("release", id=over.id)
        return await self.until(lambda: not self.desk.quiet and not any(seen["wish"] for seen in self.seen().values()))

    async def a_walk_still_works(self) -> str | None:
        """After everything: a quiet home; then a walk through each dark room lights it, and it goes dark at its
        end."""
        if not await self.quiet_home():
            return "a wish or an end is left in a dark, quiet home"
        self.calls.take()
        for room, home in self.ROOMS.items():
            made: list[str] = []

            def calls(wanted: list[str]) -> bool:
                made.extend(call[1] for call in self.calls.take())  # noqa: B023
                return made[: len(wanted)] == wanted  # noqa: B023

            # However slow the machine: the room may already be dark again when the calls are read.
            lit = ["turn_on"] * len(home["lamps"])
            self.set(home["starts"][0], "on")
            if not await self.until(lambda: calls(lit)):  # noqa: B023
                return f"a walk no longer lights the {room}: {made}"
            self.set(home["starts"][0], "off")
            dark = [*lit, *["turn_off"] * len(home["lamps"])]
            if not await self.until(lambda: calls(dark) and made == dark and not self.desk.quiet):  # noqa: B023
                return f"the {room} no longer goes dark at its end: {made}"
        return None

    async def walk(self, seed: int) -> str | None:
        """One walk: what broke, with the steps that led to it, or None."""
        steps = self.steps()
        order = random.Random(seed)
        done: list[str] = []
        stored = None
        self.pressed = BEFORE
        for number in range(self.STEPS):
            step, args = order.choice(steps)
            before, written = self.seen(), self.stored()
            self.calls.take()
            said = await self.do(step, args, order, stored)
            stored = written
            done.append(said)
            broken = self.whole() or self.unasked(step, args, said, before, self.seen(), self.calls.take())
            if broken:
                return f"seed {seed}, step {number}: {broken}; the steps before it: {done[-14:]}"
        if broken := await self.a_walk_still_works():
            return f"seed {seed}, after {self.STEPS} steps: {broken}; the last steps: {done[-14:]}"
        self.calls.take()
        return None


def _a_walk(seed: int):
    async def test(self: WalkTests) -> None:
        if broken := await self.walk(seed):
            self.fail(broken)

    return test


for _seed in WalkTests.SEEDS:
    # One test per seed: each walk starts in a home of its own, and a failure names its seed.
    setattr(WalkTests, f"test_the_walk_of_seed_{_seed}_leaves_each_rows_state_whole", _a_walk(_seed))
