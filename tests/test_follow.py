"""A room that follows presence: a row of the room that says what starts it, who is read in it, its look, its time
and its off. The engine hands the row's wish, keeps the room's end as a stored time and sends the off itself.

The home `follow` is the example home with such a row on its stairs, whose `hand_off` ends once the stairs are lit.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.util import dt as dt_util

from custom_components.tyc_lightdesk import DATA
from harness import EngineCase, put_home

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
    """Seconds of the stairs' time after they read nobody."""
    UNTIL_LIT = True

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        folder = self.config_dir / "lightdesk"
        put_home(folder, "follow")
        if not self.UNTIL_LIT:
            rooms = (folder / "rooms.yaml").read_text(encoding="utf-8")
            (folder / "rooms.yaml").write_text(rooms.replace("until_lit: true", "until_lit: false"), encoding="utf-8")
        await self.boot_home()
        # An event's time has milliseconds: one in the millisecond the engine began to watch reads as from before.
        await asyncio.sleep(0.002)

    async def boot_home(self, lamps: str = "off", presence: str = "off", tier: str = "warm_low") -> None:
        self.lamps(lamps, **({"brightness": 200} if lamps == "on" else {}))
        self.looks()
        for sensor in (MOTION, DOOR, SHOW):
            self.hass.states.async_set(sensor, "off")
        self.hass.states.async_set(PRESENCE, presence)
        self.hass.states.async_set(TIER, tier)
        self.hass.states.async_set(CLEAR, str(self.TIME))
        self.hass.states.async_set(KNOB, BEFORE, {"event_type": "turn"})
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


class StartTests(FollowCase):
    async def test_a_start_lights_a_dark_room_and_the_end_sends_the_off(self) -> None:
        await self.walk_in()
        self.assertEqual(self.calls.take(), WARM)
        self.assertEqual((self.rows_wish().look, self.rows_wish().slot), ("warm_low", "rule"))
        self.assertIsNone(self.end())
        await self.leave()
        self.assertIsNotNone(self.end())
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
        for lamp in STAIRS:
            self.set(lamp, "on", brightness=200)
        await self.walk_in()
        self.assertEqual((self.calls.take(), self.rows_wish()), ([], None))
        await self.leave()
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

    async def test_a_room_lit_with_nobody_read_and_no_sensor_change_has_no_end(self) -> None:
        for lamp in STAIRS:
            self.set(lamp, "on", brightness=200)
        await self.settle()
        self.assertIsNone(self.end())
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])

    async def test_a_room_a_higher_slot_holds_gets_no_wish(self) -> None:
        await self.call("wish", slot="hand", look="off", address="stairs", source="wall_dimmer")
        await self.settle()
        self.calls.take()
        await self.walk_in()
        self.assertEqual((self.calls.take(), self.rows_wish()), ([], None))

    async def test_unless_keeps_a_start_from_lighting(self) -> None:
        self.set(SHOW, "on")
        await self.walk_in()
        self.assertEqual((self.calls.take(), self.rows_wish()), ([], None))

    async def test_a_look_that_is_none_lights_nothing_and_its_coming_is_a_start_where_someone_is_read(self) -> None:
        self.set(TIER, "none")
        await self.settle()
        await self.walk_in()
        self.assertEqual((self.calls.take(), self.rows_wish()), ([], None))
        self.set(TIER, "warm_low")
        await self.settle()
        self.assertEqual(self.calls.take(), WARM)

    async def test_a_look_that_comes_while_nobody_is_read_starts_nothing(self) -> None:
        self.set(TIER, "none")
        await self.settle()
        self.set(TIER, "warm_low")
        await self.settle()
        self.assertEqual((self.calls.take(), self.rows_wish()), ([], None))


class EndTests(FollowCase):
    async def test_each_sensor_change_moves_the_end_and_someone_read_takes_it_away(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        first = self.end()
        await asyncio.sleep(0.1)
        self.set(DOOR, "on")
        await self.settle()
        second = self.end()
        self.assertGreater(second, first)
        self.set(PRESENCE, "on")
        await self.settle()
        self.assertIsNone(self.end())
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])
        # A sensor without a reading is no reading of nobody.
        self.set(PRESENCE, STATE_UNAVAILABLE)
        await self.settle()
        self.assertIsNone(self.end())
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])
        self.set(PRESENCE, "off")
        await self.settle()
        self.assertIsNotNone(self.end())
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

    async def test_a_presence_sensor_home_assistant_does_not_have_gives_no_end(self) -> None:
        await self.lit_by_the_row()
        self.set(MOTION, "off")
        self.hass.states.async_remove(PRESENCE)
        await self.settle()
        self.assertIsNone(self.end())
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])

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
        self.assertEqual((self.rows_wish(), self.calls.take()), (None, []))
        # A lamp that comes back later is not lit: the off from outside holds the stairs by their hand_off.
        self.set(STAIRS[0], STATE_UNAVAILABLE)
        self.set(STAIRS[0], "off")
        await self.settle()
        self.assertEqual([call for call in self.calls.take() if call[1] == "turn_on"], [])

    async def test_a_press_of_a_hand_ends_the_wish_and_sends_nothing(self) -> None:
        await self.lit_by_the_row()
        self.set(KNOB, dt_util.utcnow().isoformat(timespec="milliseconds"), event_type="turn")
        await self.settle()
        self.assertEqual((self.rows_wish(), self.calls.take()), (None, []))
        # The room still goes dark its time after it read nobody.
        await self.leave()
        await self.past_the_time()
        self.assertEqual(self.calls.take(), OFF)

    async def test_an_event_from_before_is_no_press(self) -> None:
        await self.lit_by_the_row()
        self.set(KNOB, STATE_UNAVAILABLE)
        self.set(KNOB, BEFORE, event_type="turn")
        await self.settle()
        self.assertIsNotNone(self.rows_wish())

    async def test_the_look_going_ends_the_wish_and_the_rooms_end(self) -> None:
        await self.lit_by_the_row()
        await self.leave()
        self.set(TIER, "none")
        await self.settle()
        self.assertEqual((self.rows_wish(), self.end()), (None, None))
        await self.past_the_time()
        self.assertEqual(self.calls.take(), [])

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

    async def test_lamps_that_come_back_lit_get_an_end(self) -> None:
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
        self.assertEqual(self.calls.take(), [])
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


class UntilLitTests(FollowCase):
    async def hold_by_an_off_from_outside(self) -> None:
        for lamp in STAIRS:
            self.set(lamp, "on", brightness=200)
        await self.settle()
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


class WithoutUntilLitTests(UntilLitTests):
    UNTIL_LIT = False

    async def test_a_lamp_lit_again_ends_the_rooms_holds(self) -> None:
        await self.hold_by_an_off_from_outside()
        self.set(STAIRS[0], "on", brightness=120)
        await self.settle()
        self.assertEqual(len(self.holds()), 1)
