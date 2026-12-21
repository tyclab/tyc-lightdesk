"""Hands and holds: a press of a row of the control table, the lamps' report that confirms it, a hold with an end
that is stored, and a hold across a start (design D7's three cases).

The example home's rows: the stairs' dimmer, whose bridge switches the stairs off itself and which a card asks too;
the library's remote, which reaches Home Assistant only, so that the engine sends its off.
"""

from __future__ import annotations

import asyncio

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from custom_components.tyc_lightdesk import DATA
from custom_components.tyc_lightdesk import engine as engine_module
from harness import DOMAIN, EngineCase, put_home

STAIRS = ["light.stairs_upper", "light.stairs_lower"]
LIBRARY = ["light.library_ceiling", "light.library_reading", "light.library_shelf"]
DIMMER = "event.stairs_dimmer_button_1"
REMOTE = "event.library_remote"
PRESENCE = "binary_sensor.stairs_presence"
OCCUPIED = "{{ is_state('binary_sensor.stairs_presence', 'on') }}"
WARM_STAIRS = [
    ("light", "turn_on", {"entity_id": [lamp], "brightness": 60, "color_temp_kelvin": 2400}) for lamp in STAIRS
]
BEFORE = "2026-01-01T08:00:00.000+00:00"
"""An event from before the tests: what an event entity shows when Home Assistant starts."""


class HoldCase(EngineCase):
    CLEAR: float | None = None
    """Seconds of the stairs' hold after they read nobody, in place of the example's ten minutes."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        folder = self.config_dir / "lightdesk"
        put_home(folder)
        if self.CLEAR is not None:
            controls = (folder / "controls.yaml").read_text(encoding="utf-8")
            controls = controls.replace("clear: {minutes: 10} # after the stairs read nobody", f"clear: {self.CLEAR}")
            (folder / "controls.yaml").write_text(controls, encoding="utf-8")
        original = engine_module.CONFIRM
        engine_module.CONFIRM = 0.3
        self.addCleanup(setattr, engine_module, "CONFIRM", original)
        await self.boot_home(presence="on")
        # An event's time has milliseconds: one in the millisecond the engine began to watch reads as from before.
        await asyncio.sleep(0.002)

    async def boot_home(self, presence: str) -> None:
        self.lamps("off")
        self.looks()
        self.hass.states.async_set(DIMMER, BEFORE, {"event_type": "short_release"})
        self.hass.states.async_set(REMOTE, BEFORE, {"event_type": "off"})
        self.hass.states.async_set(PRESENCE, presence)
        self.assertTrue(await self.setup_engine())
        await self.start()

    @property
    def desk(self):
        return self.hass.data[DATA]

    async def wish(self, **data) -> str:
        answer = await self.call("wish", **data)
        await self.settle()
        return answer["id"]

    def press(self, control: str, kind: str) -> None:
        self.hass.states.async_set(control, dt_util.utcnow().isoformat(timespec="milliseconds"), {"event_type": kind})

    def bridge_sets(self, lamps: list[str], state: str, **attributes) -> None:
        """The control's bridge acts on the press by itself: the lamps report it."""
        for lamp in lamps:
            self.hass.states.async_set(lamp, state, attributes)

    async def walk(self) -> str:
        """Someone walks onto the stairs: the rule's wish lights them while they read someone."""
        self.hass.states.async_set(PRESENCE, "on")
        return await self.wish(
            slot="rule", look="warm_low", address="stairs", source="stairs_motion", **{"while": OCCUPIED}
        )

    async def lit_stairs(self) -> str:
        wish_id = await self.walk()
        self.calls.take()
        return wish_id

    async def off_by_the_wall(self):
        self.press(DIMMER, "short_release")
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        return self.hold()

    def hold(self):
        wish = self.desk.winner("light.stairs_upper")
        return wish if wish is not None and wish.source == "wall_dimmer" else None

    async def restart_after(self, seconds: float, presence: str) -> None:
        """A kill, a time down, and a start with the stairs reading `presence`: no lamp gets a call at the start."""
        await self.kill_and_start()
        await asyncio.sleep(seconds)
        await self.boot_home(presence)
        self.assertEqual(self.calls.take(), [])


class PressTests(HoldCase):
    async def test_an_off_by_the_wall_holds_the_stairs(self) -> None:
        await self.lit_stairs()
        hold = await self.off_by_the_wall()
        self.assertIsNotNone(hold)
        self.assertEqual(
            (hold.slot, hold.look, hold.address, hold.presence, hold.clear, hold.until),
            ("hand", "off", "stairs", PRESENCE, 600.0, None),
        )
        self.assertEqual(self.calls.take(), [])
        # A walk while the hold runs: the rule's wish waits under it.
        await self.lit_stairs()
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.hass.states.get("light.stairs_upper").state, "off")

    async def test_a_short_press_that_steps_a_scene(self) -> None:
        await self.lit_stairs()
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            self.press(DIMMER, "short_release")
            self.bridge_sets(STAIRS, "on", brightness=200)
            await asyncio.sleep(0.4)
            await self.settle()
        self.assertIsNone(self.hold())
        self.assertIn("Press of stairs_off not confirmed by its lamps within 0.3 s: no hold", logs.output[-1])

    async def test_home_assistant_starts(self) -> None:
        """Every event entity's row at a start, an event given back after a reconnect, a replay: no press."""
        await self.lit_stairs()
        self.bridge_sets(STAIRS, "off")
        self.hass.states.async_remove(DIMMER)
        await self.settle()
        now = dt_util.utcnow().isoformat(timespec="milliseconds")
        cases = {
            "the row a start writes": [(now, False)],
            "an event given back after a reconnect": [(STATE_UNAVAILABLE, False), (now, False)],
            "an event from before the engine watched": [(STATE_UNAVAILABLE, False), (BEFORE, False)],
            "a replay of the last event": [(BEFORE, True)],
        }
        for case, rows in cases.items():
            with self.subTest(case):
                for state, again in rows:
                    self.hass.states.async_set(DIMMER, state, {"event_type": "short_release"}, force_update=again)
                    await self.settle()
                self.assertIsNone(self.hold())
        # The first press after a reconnect counts.
        self.hass.states.async_set(DIMMER, STATE_UNAVAILABLE)
        await self.settle()
        self.press(DIMMER, "short_release")
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_another_kind_of_press_of_the_control(self) -> None:
        await self.lit_stairs()
        self.press(DIMMER, "long_release")
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())

    async def test_the_stairs_off_from_the_wall_and_from_a_card(self) -> None:
        runs = []
        for run in ("wall", "card"):
            with self.subTest(run):
                rule = await self.lit_stairs()
                if run == "wall":
                    hold = await self.off_by_the_wall()
                    self.assertEqual(self.calls.take(), [])
                else:
                    self.assertEqual((await self.call("press", control="stairs_off"))["result"], "pressed")
                    await self.settle()
                    hold = self.hold()
                    self.assertEqual(
                        self.calls.take(), [("light", "turn_off", {"entity_id": [lamp]}) for lamp in STAIRS]
                    )
                self.assertEqual([self.hass.states.get(lamp).state for lamp in STAIRS], ["off", "off"])
                runs.append((hold.slot, hold.source, hold.look, hold.address, hold.presence, hold.clear, hold.until))
                await self.call("release", id=hold.id)
                await self.call("release", id=rule)
                await self.settle()
                self.calls.take()
        self.assertEqual(runs[0], runs[1])

    async def test_a_press_the_engine_carries_out(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        self.calls.take()
        self.press(REMOTE, "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": [lamp]}) for lamp in LIBRARY])
        hold = self.desk.winner("light.library_shelf")
        self.assertEqual(
            (hold.source, hold.look, hold.presence), ("library_remote", "off", "binary_sensor.library_presence")
        )

    async def test_a_press_the_engine_carries_out_over_a_stream(self) -> None:
        """The remote's off is a look its row lets write over a stream: it reaches the shelf the stream drives too,
        and its hold wins there."""
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, "on", {"brightness": 180})
        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area")
        await self.settle()
        self.press(REMOTE, "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": [lamp]}) for lamp in LIBRARY])
        self.assertEqual(self.desk.winner("light.library_shelf").source, "library_remote")

    async def test_a_card_asks_only_a_row_that_says_so(self) -> None:
        cases = {
            "an unknown control": ("cellar_off", "'cellar_off' is no control"),
            "a row no card asks": ("library_off", "no card asks control library_off: its row does not say card: true"),
        }
        for case, (control, reason) in cases.items():
            with self.subTest(case), self.assertRaises(ServiceValidationError) as refused:
                await self.call("press", control=control)
            self.assertIn(reason, str(refused.exception))
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_a_press_whose_bridge_lights_the_stairs(self) -> None:
        """The stairs are dark; the press's bridge lights them: what they showed before the press confirms no off."""
        self.press(DIMMER, "short_release")
        await asyncio.sleep(0.02)
        self.bridge_sets(STAIRS, "on", brightness=200)
        await self.settle()
        await asyncio.sleep(0.4)
        self.assertIsNone(self.hold())

    async def test_an_off_of_dark_stairs_that_their_lamps_report(self) -> None:
        """The stairs are dark since the start; after the press their bridge reports them off again."""
        self.press(DIMMER, "short_release")
        await self.settle()
        self.assertIsNone(self.hold())
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_a_hold_that_loses(self) -> None:
        """The stairs' away wish wins over the hand: the wall's off takes a hold that waits, and nothing goes out."""
        away = await self.wish(slot="away", look="warm_low", address="stairs", source="away_mode")
        self.calls.take()
        hold = await self.off_by_the_wall()
        self.assertIsNone(hold)
        held = next(wish for wish in self.desk.wishes.values() if wish.source == "wall_dimmer")
        self.assertEqual(self.calls.take(), [])
        self.assertEqual([self.desk.shown[lamp] for lamp in STAIRS], [away, away])
        self.assertEqual(held.sent_to, set())

    async def test_a_press_the_engine_could_not_carry_out(self) -> None:
        """The library is dark already: a refused off, or one a higher slot drops, takes no hold."""
        self.calls.refuse("light", "turn_off", times=3)
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            self.press(REMOTE, "off")
            await self.settle()
        self.assertIn("Press of library_off takes no hold: its recall was not sent", logs.output[-1])
        self.assertIsNone(self.desk.winner("light.library_shelf"))
        self.calls.take()
        await self.wish(slot="away", look="off", address="library", source="away_mode")
        self.calls.take()
        self.press(REMOTE, "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        self.assertEqual({wish.source for wish in self.desk.wishes.values()}, {"away_mode"})

    async def test_an_event_without_a_time_zone(self) -> None:
        await self.lit_stairs()
        self.hass.states.async_set(
            DIMMER,
            dt_util.now().replace(tzinfo=None).isoformat(timespec="milliseconds"),
            {"event_type": "short_release"},
        )
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_a_reload_while_a_control_is_away(self) -> None:
        """The dimmer is unavailable across a reload and comes back with its last event: no press."""
        await self.lit_stairs()
        hold = await self.off_by_the_wall()
        await self.call("release", id=hold.id)
        await self.settle()
        last = self.hass.states.get(DIMMER).state
        self.hass.states.async_set(DIMMER, STATE_UNAVAILABLE)
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        self.hass.states.async_set(DIMMER, last, {"event_type": "short_release"})
        await self.settle()
        self.assertNotIn("stairs_off", self.desk.waiting)

    async def test_a_press_while_a_reload_runs(self) -> None:
        """The dimmer is pressed while it is unavailable and a reload runs; it gives the event after the reload."""
        await self.lit_stairs()
        self.hass.states.async_set(DIMMER, STATE_UNAVAILABLE)
        pressed = dt_util.utcnow().isoformat(timespec="milliseconds")
        await asyncio.sleep(0.01)
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        self.hass.states.async_set(DIMMER, pressed, {"event_type": "short_release"})
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_a_reload_while_the_engine_carries_a_press_out(self) -> None:
        """A reload takes the row and its look away while the engine sends the row's look."""
        more = self.config_dir / "lightdesk" / "more.yaml"
        more.write_text(
            "looks:\n  library_low:\n    lamps: library\n"
            "    values: {state: on, brightness: 30, color_temp_kelvin: 2400}\n"
            'controls:\n  library_low:\n    event: event.library_remote\n    press: "on"\n    look: library_low\n'
            "    lamps: library\n    source: library_remote\n    slot: hand\n    by: engine\n"
            "    hold: {presence: binary_sensor.library_presence, clear: 60}\n",
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        entered, go = self.calls.hold("light", "turn_on")
        self.press(REMOTE, "on")
        async with asyncio.timeout(2):
            await entered.wait()
        more.write_text("", encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            go.set()
            await self.settle()
        self.assertIn("Press of library_low takes no hold: a reload changed its row", "\n".join(logs.output))
        self.assertIsNone(self.desk.winner("light.library_shelf"))

    async def test_a_control_a_reload_adds(self) -> None:
        """A row added by a reload: an event of its control from before the reload is no press."""
        await self.lit_stairs()
        earlier = dt_util.utcnow().isoformat(timespec="milliseconds")
        await asyncio.sleep(0.01)
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "controls:\n  stairs_dark:\n    event: event.stairs_dimmer_button_2\n    press: short_release\n"
            '    look: "off"\n    lamps: stairs\n    source: wall_dimmer\n    slot: hand\n    by: bridge\n'
            "    hold: {presence: binary_sensor.stairs_presence, clear: 60}\n",
            encoding="utf-8",
        )
        self.hass.states.async_set("event.stairs_dimmer_button_2", STATE_UNAVAILABLE)
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        self.hass.states.async_set("event.stairs_dimmer_button_2", earlier, {"event_type": "short_release"})
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())

    async def test_a_reload_between_the_report_and_the_hold(self) -> None:
        row = self.desk.tables.controls["stairs_off"]
        controls = self.config_dir / "lightdesk" / "controls.yaml"
        controls.write_text(controls.read_text(encoding="utf-8").replace("clear: {minutes: 10}", "clear: 30"))
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            await self.desk._hold(row, tuple(STAIRS))
        self.assertIn("Press of stairs_off takes no hold: a reload changed its row", logs.output[-1])
        self.assertIsNone(self.hold())

    async def test_an_app_dims_a_lamp_a_rule_lit(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        self.calls.take()
        self.hass.states.async_set("light.library_reading", "on", {"brightness": 20})
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.desk.winner("light.library_reading").source, "dusk_rule")


class EndTests(HoldCase):
    """The hold's end is stored; across a start a passed end is over, an end to come is kept, and a hold without an
    end lasts until its room was clear for its time. The rule's wish of a walk lasts while the stairs read someone."""

    CLEAR = 0.4

    async def test_the_end_follows_the_room(self) -> None:
        await self.lit_stairs()
        hold = await self.off_by_the_wall()
        self.assertIsNone(hold.until)
        self.hass.states.async_set(PRESENCE, "off")
        await self.settle()
        self.assertAlmostEqual((hold.until - dt_util.utcnow()).total_seconds(), 0.4, delta=0.1)
        self.hass.states.async_set(PRESENCE, "on")
        await self.settle()
        self.assertIsNone(hold.until)
        await asyncio.sleep(0.5)
        self.assertIs(self.hold(), hold)
        # The stairs read nobody for their time: the hold ends, and they stay dark until a walk.
        self.hass.states.async_set(PRESENCE, "off")
        await asyncio.sleep(0.5)
        await self.settle()
        self.assertIsNone(self.hold())
        self.assertEqual(self.calls.take(), [])
        await self.walk()
        self.assertEqual(self.calls.take(), WARM_STAIRS)

    async def test_a_hold_ran_out_while_home_assistant_was_down(self) -> None:
        await self.lit_stairs()
        await self.off_by_the_wall()
        self.hass.states.async_set(PRESENCE, "off")
        await self.settle()
        await self.restart_after(0.5, presence="off")
        self.assertIsNone(self.hold())
        # A walk lights the stairs at once.
        await self.walk()
        self.assertEqual(self.calls.take(), WARM_STAIRS)

    async def test_a_hold_on_stairs_that_stayed_occupied(self) -> None:
        await self.lit_stairs()
        await self.off_by_the_wall()
        await self.restart_after(0.5, presence="on")
        self.assertIsNotNone(self.hold())
        self.assertIsNone(self.hold().until)
        await self.walk()
        self.assertEqual(self.calls.take(), [])
        self.hass.states.async_set(PRESENCE, "off")
        await self.settle()
        await asyncio.sleep(0.2)
        self.assertIsNotNone(self.hold())
        await asyncio.sleep(0.3)
        await self.settle()
        self.assertIsNone(self.hold())
        self.assertEqual(self.calls.take(), [])
        await self.walk()
        self.assertEqual(self.calls.take(), WARM_STAIRS)

    async def test_a_hold_without_end_in_a_room_clear_at_the_start(self) -> None:
        """The stairs were clear while Home Assistant was down: their time is counted from the start."""
        await self.lit_stairs()
        await self.off_by_the_wall()
        await self.restart_after(0.5, presence="off")
        hold = self.hold()
        self.assertIsNotNone(hold)
        self.assertAlmostEqual((hold.until - dt_util.utcnow()).total_seconds(), 0.4, delta=0.1)


class KeptEndTests(HoldCase):
    """An end that is to come at a start: time enough for the start itself."""

    CLEAR = 1.0

    async def test_a_hold_whose_end_is_to_come_keeps_it(self) -> None:
        await self.lit_stairs()
        hold = await self.off_by_the_wall()
        self.hass.states.async_set(PRESENCE, "off")
        await self.settle()
        end = hold.until
        await self.restart_after(0.1, presence="off")
        self.assertEqual(self.hold().until, end)
        await asyncio.sleep((end - dt_util.utcnow()).total_seconds() + 0.1)
        await self.settle()
        self.assertIsNone(self.hold())
        await self.walk()
        self.assertEqual(self.calls.take(), WARM_STAIRS)

    async def test_a_hold_whose_room_reads_someone_at_the_start(self) -> None:
        """Someone came onto the stairs while Home Assistant was down: the hold has no end while they read someone."""
        await self.lit_stairs()
        hold = await self.off_by_the_wall()
        self.hass.states.async_set(PRESENCE, "off")
        await self.settle()
        await self.restart_after(0.1, presence="on")
        self.assertIsNone(self.hold().until)
        await asyncio.sleep(1.2)
        await self.settle()
        self.assertEqual(self.hold().id, hold.id)
        await self.walk()
        self.assertEqual(self.calls.take(), [])


class HandOffFallbackTests(HoldCase):
    """A room with hand_off starts a stored clear hold when lit lamps turn off from outside without a button event,
    and ignores engine-originated or recent shadow would-offs."""

    CLEAR = 0.4

    async def enable_hand_off(self, *, shadow: bool = False) -> None:
        put_home(self.config_dir / "lightdesk")
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        text = rooms.read_text(encoding="utf-8")
        extra = (
            "    hand_off:\n"
            "      slot: hand\n"
            "      source: wall_dimmer\n"
            '      look: "off"\n'
            f"      presence: {PRESENCE}\n"
            f"      clear: {self.CLEAR}\n"
        )
        if shadow:
            extra += "    shadow: true\n"
        rooms.write_text(
            text.replace(
                "  stairs:\n    lamps: [light.stairs_upper, light.stairs_lower]\n",
                "  stairs:\n    lamps: [light.stairs_upper, light.stairs_lower]\n" + extra,
            ),
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()

    async def test_app_off_without_button_event_starts_hold_and_clears(self) -> None:
        await self.enable_hand_off()
        await self.lit_stairs()
        # App turns the stairs off directly: no button event was fired.
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        hold = self.hold()
        self.assertIsNotNone(hold)
        self.assertEqual((hold.slot, hold.look, hold.clear), ("hand", "off", 0.4))
        self.assertEqual(self.calls.take(), [])

        # A fresh motion request stays dark while the hold runs.
        await self.lit_stairs()
        self.assertEqual(self.calls.take(), [])
        self.hass.states.async_set(PRESENCE, "off")
        await asyncio.sleep(0.5)
        await self.settle()
        self.assertIsNone(self.hold())
        await self.walk()
        self.assertEqual(self.calls.take(), WARM_STAIRS)

    async def test_engine_off_send_does_not_start_false_hand_off(self) -> None:
        await self.enable_hand_off()
        await self.lit_stairs()
        await self.wish(slot="rule", look="off", address="stairs", source="dusk_rule")
        self.assertIsNone(self.hold())

    async def test_shadow_would_off_takes_no_hand_off_while_manual_off_in_shadow_does(self) -> None:
        await self.enable_hand_off(shadow=True)
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 60})
        await self.settle()

        # Engine wishes off in shadow, then legacy rule switches lamps off: no hand_off hold!
        rule_off = await self.wish(slot="rule", look="off", address="stairs", source="stairs_motion")
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())
        await self.call("release", id=rule_off)
        await self.settle()

        # Engine wishes stairs lit in shadow, legacy rule lights them, then app turns them off: hand_off starts!
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 60})
        await self.settle()
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_hand_off_shadow_call_before_wish_automation_context_and_10s_grace(self) -> None:
        """F1 Traces A, B, C:
        - Trace A: legacy rule calls light.turn_off (including via a light group) before handing its shadow wish;
          bridge echoes off context-free -> no hand_off hold.
        - Trace B: automation off report (parent_id set, user_id None) takes no hold; user off (user_id set) does.
        - Trace C: context-free off arriving 8 s (>5 s, <=10 s) after engine off takes no hold; past 10 s takes one.
        """
        from homeassistant.core import Context

        # Trace A: shadow rule calls light.turn_off on a light group BEFORE handing its shadow wish.
        await self.enable_hand_off(shadow=True)
        self.hass.states.async_set("light.stairs_group", "on", {"entity_id": list(STAIRS)})
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 60})
        await self.settle()
        await self.hass.services.async_call(
            "light",
            "turn_off",
            {"entity_id": "light.stairs_group"},
            blocking=True,
            context=Context(parent_id="legacy_rule"),
        )
        # Bridge reports individual lamps off with fresh context-free Context before shadow wish arrives.
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())

        # Trace B (live): automation context parent_id takes no hold; authenticated user_id does!
        await self.enable_hand_off(shadow=False)
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 60})
        await self.settle()
        auto_ctx = Context(parent_id="away_reconcile")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "off", {}, context=auto_ctx)
        await self.settle()
        self.assertIsNone(self.hold())

        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 60})
        await self.settle()
        user_ctx = Context(user_id="person_1", parent_id="ui_action")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "off", {}, context=user_ctx)
        await self.settle()
        self.assertIsNotNone(self.hold())
        await self.call("release", id=self.hold().id)
        await self.settle()

        # Trace C (live): engine off report delayed by 8 s (>5 s, <=10 s) starts no hold; >10 s starts one.
        self.desk.rule_off.clear()
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 60})
        await self.settle()
        now = self.hass.loop.time()
        for lamp in STAIRS:
            self.desk.sent_off[lamp] = now - 8.0
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())

        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 60})
            self.desk.sent_off[lamp] = now - 11.0
        await self.settle()
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())
