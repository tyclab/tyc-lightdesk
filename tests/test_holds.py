"""Hands and holds: a press of a row of the control table, the lamps' report that confirms it, a hold with an end
that is stored, a hold across a start (design D7's three cases), a hold on a part of the lamps, and the offs a look's
script sends.

The example home's rows: the stairs' dimmer, whose bridge switches the stairs off itself and which a card asks too;
the library's remote, which reaches Home Assistant only, so that the engine sends its off.
"""

from __future__ import annotations

import asyncio
import json

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.tyc_lightdesk import DATA
from custom_components.tyc_lightdesk import engine as engine_module
from custom_components.tyc_lightdesk import send as send_module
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


def off(lamps: list[str]) -> list[tuple[str, str, dict]]:
    return [("light", "turn_off", {"entity_id": [lamp]}) for lamp in lamps]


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

    def silent(self) -> None:
        """The lamps take an off and report it only later, when the test says so."""

        async def turn_off(call: ServiceCall) -> None:
            self.calls.made.append((call.domain, call.service, dict(call.data)))

        self.hass.services.async_register("light", "turn_off", turn_off)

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

    async def off_by_the_remote(self, silent: list[str]) -> None:
        """The library is lit and the remote switches it off; the `silent` lamps never report it."""

        async def turn_off(call: ServiceCall) -> None:
            self.calls.made.append((call.domain, call.service, dict(call.data)))
            self.bridge_sets([lamp for lamp in call.data["entity_id"] if lamp not in silent], "off")

        self.hass.services.async_register("light", "turn_off", turn_off)
        self.bridge_sets(LIBRARY, "on", brightness=180)
        self.press(REMOTE, "off")
        await self.settle()
        self.assertEqual(self.calls.take(), off(LIBRARY))
        self.assertEqual(self.sources(), set())

    def sources(self) -> set[str]:
        return {wish.source for wish in self.desk.wishes.values()}

    async def test_a_press_the_engine_carries_out_with_a_silent_lamp(self) -> None:
        """The hold waits for the shelf as long as it may, then starts and sends the shelf its off again."""
        await self.off_by_the_remote(silent=["light.library_shelf"])
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual(self.sources(), {"library_remote"})
        self.assertEqual(self.calls.take(), off(["light.library_shelf"]))

    async def test_a_press_the_engine_carries_out_and_a_lamp_lit_again(self) -> None:
        """Someone lights the ceiling while the hold still waits for the shelf: theirs is the newer word."""
        await self.off_by_the_remote(silent=["light.library_shelf"])
        self.bridge_sets(["light.library_ceiling"], "on", brightness=90)
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual((self.sources(), self.calls.take()), (set(), []))

    async def test_a_press_the_engine_carries_out_and_a_silent_lamp_turned_up(self) -> None:
        """Someone turns the shelf up while the hold waits for it: it is not silent, and the hold does not take it."""
        await self.off_by_the_remote(silent=["light.library_shelf"])
        self.bridge_sets(["light.library_shelf"], "on", brightness=250)
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual((self.sources(), self.calls.take()), (set(), []))

    async def test_a_press_the_engine_carries_out_and_a_lamp_that_fades(self) -> None:
        """The ceiling reports a level on its way to off: nobody turned it, and the hold starts without the shelf."""
        await self.off_by_the_remote(silent=["light.library_ceiling", "light.library_shelf"])
        self.bridge_sets(["light.library_ceiling"], "on", brightness=60)
        await self.settle()
        self.bridge_sets(["light.library_ceiling"], "off")
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual(self.sources(), {"library_remote"})

    async def test_a_press_the_engine_carries_out_beside_a_stream_s_lamp(self) -> None:
        """What a stream does to the shelf is nobody's wish: the hold starts."""
        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area")
        await self.call("released", source="show_player", session="s1", arm="a1", armed=True)
        await self.off_by_the_remote(silent=["light.library_shelf"])
        self.bridge_sets(["light.library_shelf"], "on", brightness=250)
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual(self.sources(), {"library_remote"})

    async def test_a_press_the_engine_carries_out_and_a_stream_lights_its_lamp_again(self) -> None:
        """The shelf reports the off, and its stream lights it again: nobody's wish. The hold starts when the wait for
        the silent reading lamp is over."""
        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area")
        await self.call("released", source="show_player", session="s1", arm="a1", armed=True)
        await self.off_by_the_remote(silent=["light.library_reading"])
        self.assertEqual(self.hass.states.get("light.library_shelf").state, "off")
        self.bridge_sets(["light.library_shelf"], "on", brightness=250)
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual(self.sources(), {"library_remote"})

    async def test_a_press_in_a_room_in_shadow(self) -> None:
        """Nothing goes out in shadow: a ceiling that was dark before the press confirms nothing."""
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, "off" if lamp == "light.library_ceiling" else "on")
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        rooms.write_text(rooms.read_text().replace("  library:\n", "  library:\n    shadow: true\n", 1))
        await self.hass.services.async_call("tyc_lightdesk", "reload", blocking=True)
        await self.settle()
        self.press(REMOTE, "off")
        await self.settle()
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual((self.sources(), self.calls.take()), (set(), []))

    async def test_a_press_the_engine_carries_out_that_no_lamp_reports(self) -> None:
        await self.off_by_the_remote(silent=LIBRARY)
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual((self.sources(), self.calls.take()), (set(), []))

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


class TwoTargetsCase(HoldCase):
    """One row switches the lamps of two targets off: the library's on its bridge, the stairs' on their network."""

    BOTH = [*LIBRARY, *STAIRS]
    TAP = "event.library_tap"
    BY = "engine"
    SOURCE = "library_remote"
    ROW = (
        "sets:\n  both: [{lamps}]\n"
        "controls:\n  both_off:\n    event: event.library_tap\n    press: short_release\n    look: 'off'\n"
        "    lamps: both\n    source: {source}\n    slot: hand\n    by: {by}\n"
        "    card: true\n    hold: {{presence: binary_sensor.library_presence, clear: 60}}\n"
    )

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.hass.states.async_set("binary_sensor.library_presence", "on")
        await self.add_targets()
        more = self.config_dir / "lightdesk" / "more.yaml"
        row = self.ROW.format(lamps=", ".join(self.BOTH), by=self.BY, source=self.SOURCE)
        more.write_text(row, encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        self.hass.states.async_set(self.TAP, BEFORE, {"event_type": "short_release"})
        await self.settle()
        await asyncio.sleep(0.002)
        self.bridge_sets(self.BOTH, "on", brightness=180)
        await self.settle()

    def holds(self) -> list[tuple[str, str]]:
        return [(wish.source, wish.address) for wish in self.desk.wishes.values() if wish.presence is not None]


class TargetAwayTests(TwoTargetsCase):
    """A target none of whose lamps Home Assistant can reach gets no part of a press's recall, and its lamps could not
    confirm the press either: it does not cost the press its hold."""

    async def card(self, away: list[str]) -> str:
        """A card asks the row's press while the `away` lamps are unavailable. Answers the engine's last word on it."""
        self.bridge_sets(away, STATE_UNAVAILABLE)
        await self.settle()
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            await self.call("press", control="both_off")
            await self.settle()
        return next(line for line in reversed(logs.output) if "Press of both_off" in line)

    async def test_a_target_that_is_away_as_a_whole(self) -> None:
        """The library goes off and the hold starts, over the stairs too: when they come back lit, they get its off,
        and a rule's look lights nothing."""
        self.assertIn("confirmed by its lamps: hold", await self.card(away=STAIRS))
        self.assertEqual(self.calls.take(), off(LIBRARY))
        self.assertEqual(self.holds(), [("library_remote", "both")])
        self.bridge_sets(STAIRS, "on", brightness=60)
        await self.settle()
        self.assertEqual(self.calls.take(), off(STAIRS))
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])

    async def test_a_lamp_of_each_target_away(self) -> None:
        self.assertIn("confirmed by its lamps: hold", await self.card(away=[LIBRARY[2], STAIRS[1]]))
        self.assertEqual(self.holds(), [("library_remote", "both")])

    async def test_both_targets_away(self) -> None:
        """No part of the recall went out: no hold."""
        self.assertIn("takes no hold: its recall was not sent", await self.card(away=self.BOTH))
        self.assertEqual((self.holds(), self.calls.take()), ([], []))

    async def test_a_target_away_and_the_other_refuses(self) -> None:
        """The stairs are away and the library's bridge refuses the off: a refusal still costs the hold."""
        self.calls.refuse("light", "turn_off", times=3)
        self.assertIn("takes no hold: its recall was not sent", await self.card(away=STAIRS))
        self.assertEqual(self.holds(), [])
        self.assertEqual([self.hass.states.get(lamp).state for lamp in LIBRARY], ["on"] * 3)


class WallBesideStreamTests(TwoTargetsCase):
    """The row's control acts through its own bridge, while a show streams to the shelf. The row's source may not write
    over a stream. A stream's lamp goes on reporting what its stream shows, whatever the wall switched off."""

    BY = "bridge"
    SOURCE = "wall_dimmer"
    CEILING, READING, SHELF = LIBRARY
    SHOW = {"source": "show_player", "session": "s1", "arm": "a1"}

    async def show(self, *, runs: bool = True, **more: str) -> None:
        """The show player reserves the show area, and answers that its stream runs."""
        await self.call("reserve", address="show_area", **more, **self.SHOW)
        if runs:
            await self.call("released", armed=True, **self.SHOW)
        await self.settle()

    async def wall(self, silent: list[str]) -> None:
        """A press at the wall: its bridge switches the lamps off, and the `silent` ones go on reporting on."""
        self.press(self.TAP, "short_release")
        self.bridge_sets([lamp for lamp in self.BOTH if lamp not in silent], "off")
        await self.settle()
        self.assertEqual(self.holds(), [])
        await asyncio.sleep(0.4)
        await self.settle()

    async def test_the_streams_lamp_stays_lit(self) -> None:
        """What a stream does to its own lamp is nobody's wish: the shelf only delays the hold until the wait is over.
        The hold leaves the shelf to its stream."""
        await self.show()
        await self.wall(silent=[self.SHELF])
        self.assertEqual(self.holds(), [("wall_dimmer", "both")])
        self.assertEqual(self.desk.winner(self.SHELF).source, "show_player")
        self.assertEqual(self.desk.winner(self.CEILING).source, "wall_dimmer")
        self.assertEqual(self.calls.take(), [])

    async def test_a_lamp_that_is_no_streams_stays_lit(self) -> None:
        """The ceiling is no stream's: its silence costs the press its hold, beside a show too."""
        await self.show()
        await self.wall(silent=[self.SHELF, self.CEILING])
        self.assertEqual((self.holds(), self.calls.take()), ([], []))

    async def test_a_lamp_the_show_only_darkens_stays_lit(self) -> None:
        """The show's off never reached the reading lamp. The show holds that lamp and does not drive it: it is no
        stream's own, and its silence costs the press its hold."""
        self.silent()
        await self.show(darken="reading_lamp")
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": [self.READING]})])
        self.assertEqual(self.desk.winner(self.READING).source, "show_player")
        await self.wall(silent=[self.SHELF, self.READING])
        self.assertEqual(self.holds(), [])

    async def test_a_show_that_never_answered(self) -> None:
        """Nobody said that the stream runs: the lit shelf is a lamp like any other."""
        await self.show(runs=False)
        await self.wall(silent=[self.SHELF])
        self.assertEqual(self.holds(), [])

    async def test_no_lamp_reports_the_press(self) -> None:
        """Only the stream's lamp is lit, and nothing reports after the press: no report confirms it."""
        await self.show()
        self.bridge_sets([lamp for lamp in self.BOTH if lamp != self.SHELF], "off")
        await self.settle()
        self.press(self.TAP, "short_release")
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual(self.holds(), [])

    async def test_only_the_streams_lamp_reports_after_the_press(self) -> None:
        """The other lamps were dark before the press, and the shelf reports a frame of its stream after it: no lamp
        reported what the row causes."""
        await self.show()
        self.bridge_sets([lamp for lamp in self.BOTH if lamp != self.SHELF], "off")
        await self.settle()
        self.press(self.TAP, "short_release")
        self.bridge_sets([self.SHELF], "on", brightness=250)
        await self.settle()
        await asyncio.sleep(0.4)
        await self.settle()
        self.assertEqual(self.holds(), [])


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


class HandOffCase(HoldCase):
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


class HandOffFallbackTests(HandOffCase):
    """A room with hand_off starts a stored clear hold when lit lamps turn off from outside without a button event,
    and ignores engine-originated or recent shadow would-offs."""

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


class HandOffLampTests(HandOffCase):
    """An off of the engine or of a rule counts for the lamp it switches, not for its room: here the stairs' upper
    lamp, which a set names alone. Whether a hold starts is read from the lamp that reports off last. The lamps report
    without a call's context, as a bridge's do, and each off follows the other at once, well inside the 10 seconds."""

    UPPER, LOWER = STAIRS

    async def lit(self, *, shadow: bool = False) -> None:
        more = self.config_dir / "lightdesk" / "more.yaml"
        more.write_text("sets:\n  stairs_top: [light.stairs_upper]\n", encoding="utf-8")
        await self.enable_hand_off(shadow=shadow)
        self.bridge_sets(STAIRS, "on", brightness=60)
        await self.settle()

    async def report_off(self, *lamps: str) -> None:
        """An app switches these lamps off, in this order; in shadow it may be the home's old rule."""
        self.bridge_sets(list(lamps), "off")
        await self.settle()

    async def own_off(self, by: str) -> None:
        """The upper lamp goes off by the engine, for a rule's wish, or by a rule's own call."""
        if by == "engine":
            await self.wish(slot="rule", look="off", address="stairs_top", source="dusk_rule")
        else:
            rule = Context(parent_id="path_rule")
            await self.hass.services.async_call(
                "light", "turn_off", {"entity_id": self.UPPER}, blocking=True, context=rule
            )
            await self.settle()
        self.assertEqual(self.hass.states.get(self.UPPER).state, "off")

    async def own_off_then_an_apps(self, by: str) -> None:
        """The stairs go dark by the app's off of the lower lamp: a hand's."""
        await self.lit()
        await self.own_off(by)
        self.assertIsNone(self.hold())
        await self.report_off(self.LOWER)
        self.assertIsNotNone(self.hold())

    async def an_apps_off_then_own(self, by: str) -> None:
        """The stairs go dark by the engine's or the rule's off of their last lit lamp: nobody's hand."""
        await self.lit()
        await self.report_off(self.LOWER)
        await self.own_off(by)
        self.assertIsNone(self.hold())

    async def test_the_engines_off_of_one_lamp_before_an_apps_off_of_the_other(self) -> None:
        await self.own_off_then_an_apps("engine")

    async def test_a_rules_off_of_one_lamp_before_an_apps_off_of_the_other(self) -> None:
        await self.own_off_then_an_apps("rule")

    async def test_an_apps_off_of_one_lamp_before_the_engines_off_of_the_other(self) -> None:
        await self.an_apps_off_then_own("engine")

    async def test_an_apps_off_of_one_lamp_before_a_rules_off_of_the_other(self) -> None:
        await self.an_apps_off_then_own("rule")

    async def off_waits(self) -> asyncio.Event:
        """A rule's off of the upper lamp waits in the queue, behind a look whose call the lamp does not answer yet."""
        await self.lit()
        entered, go = self.calls.hold("light", "turn_on", self.UPPER)
        await self.call("wish", slot="rule", look="warm_low", address="stairs_top", source="stairs_motion")
        async with asyncio.timeout(2):
            await entered.wait()
        await self.call("wish", slot="rule", look="off", address="stairs_top", source="dusk_rule")
        self.assertEqual([action for _, action, _ in self.calls.made], ["turn_on"])
        return go

    async def test_an_off_that_waits_for_one_lamp_while_an_app_switches_both_off(self) -> None:
        """The lower lamp, for which no off waits, reports last: a hand's."""
        go = await self.off_waits()
        self.bridge_sets([self.UPPER, self.LOWER], "off")
        go.set()
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_an_off_that_waits_for_the_lamp_that_goes_off_last(self) -> None:
        """The upper lamp, for which the engine's off waits, reports last: nobody's hand."""
        go = await self.off_waits()
        self.bridge_sets([self.LOWER, self.UPPER], "off")
        go.set()
        await self.settle()
        self.assertIsNone(self.hold())

    async def test_an_off_the_engine_would_send_in_shadow_before_an_apps_off_of_the_other_lamp(self) -> None:
        """The home's old rule switches the upper lamp off, as the engine would have: the app's off of the lower lamp
        is a hand's."""
        await self.lit(shadow=True)
        await self.wish(slot="rule", look="off", address="stairs_top", source="dusk_rule")
        await self.report_off(self.UPPER)
        self.assertIsNone(self.hold())
        await self.report_off(self.LOWER)
        self.assertIsNotNone(self.hold())

    async def test_an_apps_off_of_one_lamp_before_an_off_the_engine_would_send_in_shadow(self) -> None:
        """The home's old rule switches the last lit lamp off, as the engine would have: nobody's hand."""
        await self.lit(shadow=True)
        await self.report_off(self.LOWER)
        await self.wish(slot="rule", look="off", address="stairs_top", source="dusk_rule")
        await self.report_off(self.UPPER)
        self.assertIsNone(self.hold())


class HandOffStreamTests(HoldCase):
    """A bridge ends a stream by switching its lamps off itself, with no sender. That off is the stream's end and no
    hand's: for the stream's lamps, and for 10 seconds. Here the atelier carries the `hand_off` row and the show
    player drives its board."""

    BOARD, BENCH = "light.atelier_board", "light.atelier_bench"
    SHOW = {"source": "show_player", "session": "s1"}

    async def an_atelier(self, *, lit: list[str]) -> None:
        """The atelier carries a `hand_off` row and its `lit` lamps are on."""
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        atelier = "  atelier:\n    lamps: [light.atelier_board, light.atelier_bench]\n"
        text = rooms.read_text(encoding="utf-8")
        self.assertIn(atelier, text)
        row = (
            "    hand_off:\n"
            "      slot: hand\n"
            "      source: wall_dimmer\n"
            '      look: "off"\n'
            f"      presence: {PRESENCE}\n"
            "      clear: 0.4\n"
        )
        if atelier + row not in text:
            rooms.write_text(text.replace(atelier, atelier + row), encoding="utf-8")
            await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
            await self.settle()
        self.bridge_sets(lit, "on", brightness=60)
        await self.settle()

    async def arm(self, arm: str, address: str, *, runs: bool = True) -> None:
        await self.call("reserve", address=address, arm=arm, **self.SHOW)
        if runs:
            await self.call("released", armed=True, arm=arm, **self.SHOW)
        await self.settle()

    async def a_show_ends(self, *, lit: list[str]) -> None:
        """A show ran over the board and has just stopped."""
        await self.an_atelier(lit=lit)
        await self.arm("a1", "show_area")
        self.assertEqual(await self.call("released", armed=False, arm="a1", **self.SHOW), {"result": "released"})
        await self.settle()
        self.assertIsNone(self.held())

    def held(self):
        """The atelier's hold, also where a stream's reservation stands over it."""
        return next((wish for wish in self.desk.wishes.values() if wish.source == "wall_dimmer"), None)

    async def reports_off(self, lamp: str) -> None:
        self.bridge_sets([lamp], "off")
        await self.settle()

    def long_ago(self) -> None:
        """Whatever said that the board's stream ended said so more than 10 seconds ago."""
        self.desk.let_go[self.BOARD] = self.hass.loop.time() - 11.0

    async def test_the_bridges_own_off_of_the_board_after_its_show(self) -> None:
        await self.a_show_ends(lit=[self.BOARD])
        await self.reports_off(self.BOARD)
        self.assertIsNone(self.held())
        self.assertEqual(self.calls.take(), [])

    async def test_an_apps_off_of_the_bench_after_the_show(self) -> None:
        """The bench was no lamp of the show: its off right after the show's end is a hand's."""
        await self.a_show_ends(lit=[self.BOARD, self.BENCH])
        await self.reports_off(self.BOARD)
        self.assertIsNone(self.held())
        await self.reports_off(self.BENCH)
        self.assertIsNotNone(self.held())

    async def test_an_off_of_the_board_long_after_its_show(self) -> None:
        await self.a_show_ends(lit=[self.BOARD])
        self.long_ago()
        await self.reports_off(self.BOARD)
        self.assertIsNotNone(self.held())

    async def test_a_new_arm_that_leaves_the_board(self) -> None:
        """The show moves to the reading lamp: the board's stream ends with the new arm, and its bridge switches the
        board off, before the player's answer or after it."""
        for answered in (False, True):
            with self.subTest(answered=answered):
                await self.an_atelier(lit=[self.BOARD])
                await self.arm("a1", "board")
                self.long_ago()
                await self.arm("a2", "reading_lamp", runs=False)
                if answered:
                    self.long_ago()
                    await self.call("released", armed=True, arm="a2", **self.SHOW)
                await self.reports_off(self.BOARD)
                self.assertIsNone(self.held())
                await self.call("released", armed=False, arm="a2", **self.SHOW)
                await self.settle()

    async def test_a_new_arm_over_the_same_board(self) -> None:
        """The show goes on over the board under a new arm: no stream of the board ended, so its off is a hand's."""
        await self.an_atelier(lit=[self.BOARD])
        await self.arm("a1", "show_area")
        self.long_ago()
        await self.arm("a2", "show_area")
        await self.reports_off(self.BOARD)
        self.assertIsNotNone(self.held())


class PartCase(HoldCase):
    """The library, whose corner (the reading lamp and the shelf) a person switches off while its ceiling stays lit."""

    CEILING, READING, SHELF = LIBRARY
    CORNER = LIBRARY[1:]
    LIBRARY_ROW = "    group: light.library # the bridge's room over these lamps\n"

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.hass.states.async_set("binary_sensor.library_presence", "on")

    async def tables(self, more: str = "", **hand_off: str) -> None:
        """The example home with a hand_off of the library that has these further keys, and with `more`."""
        folder = self.config_dir / "lightdesk"
        put_home(folder)
        if hand_off:
            rooms = folder / "rooms.yaml"
            row = "slot: hand, source: wall_dimmer, look: 'off', presence: binary_sensor.library_presence, clear: 60"
            row += "".join(f", {key}: {value}" for key, value in hand_off.items())
            text = rooms.read_text(encoding="utf-8")
            rooms.write_text(
                text.replace(self.LIBRARY_ROW, f"{self.LIBRARY_ROW}    hand_off: {{{row}}}\n"), encoding="utf-8"
            )
        (folder / "more.yaml").write_text(more, encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()
        self.bridge_sets(LIBRARY, "on", brightness=180)
        await self.settle()

    async def app(self, lamps: list[str], state: str, **attributes) -> None:
        self.bridge_sets(lamps, state, **attributes)
        await self.settle()

    def holds(self) -> list[tuple[str, str]]:
        return [(wish.source, wish.address) for wish in self.desk.wishes.values() if wish.presence is not None]

    def held(self) -> list[str]:
        """The library's lamps on which a hold wins."""
        return [lamp for lamp in LIBRARY if (wish := self.desk.winner(lamp)) is not None and wish.presence is not None]


class HandOffPartTests(PartCase):
    async def test_an_off_of_the_part_holds_what_it_names(self) -> None:
        """The ceiling stays lit: the corner's off is an off all the same. It holds the reading lamp, and a rule's look
        goes to the other lamps."""
        await self.tables(lamps="reading_corner", held="reading_lamp")
        await self.app([self.READING], "off")
        self.assertEqual(self.holds(), [])
        await self.app([self.SHELF], "off")
        self.assertEqual(self.holds(), [("wall_dimmer", "reading_lamp")])
        self.assertEqual(self.held(), [self.READING])
        self.assertEqual(self.calls.take(), [])
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        self.assertEqual(
            [data["entity_id"] for _, _, data in self.calls.take()],
            [[self.CEILING], [self.SHELF]],
        )

    async def test_the_part_without_what_it_holds_is_held_whole(self) -> None:
        await self.tables(lamps="reading_corner")
        await self.app(self.CORNER, "off")
        self.assertEqual(self.holds(), [("wall_dimmer", "reading_corner")])

    async def test_what_is_held_without_a_part_waits_for_the_whole_room(self) -> None:
        await self.tables(held="reading_corner")
        await self.app(self.CORNER, "off")
        self.assertEqual(self.holds(), [])
        await self.app([self.CEILING], "off")
        self.assertEqual(self.holds(), [("wall_dimmer", "reading_corner")])
        self.assertEqual(self.held(), self.CORNER)

    async def test_an_off_of_another_lamp_of_the_room(self) -> None:
        """The corner is dark, and no hold stands: the ceiling's off is no off of the corner."""
        await self.tables(lamps="reading_corner", held="reading_lamp")
        await self.app(self.CORNER, "off")
        await self.call("release", id=self.desk.winner(self.READING).id)
        await self.app([self.CEILING], "off")
        self.assertEqual(self.holds(), [])

    async def test_the_ceiling_gets_brighter_while_the_corner_fades(self) -> None:
        """The fade is the corner's, whose off starts a hold: another lamp of the room does not end it."""
        original = engine_module.HAND_OFF_GRACE
        engine_module.HAND_OFF_GRACE = 0.2
        self.addCleanup(setattr, engine_module, "HAND_OFF_GRACE", original)
        await self.tables(
            "looks:\n  slow_off:\n    values: {state: off}\n    transition: 0.6\n", lamps="reading_corner"
        )
        self.silent()
        await self.wish(slot="rule", look="slow_off", address="reading_corner", source="dusk_rule")
        await asyncio.sleep(0.3)
        await self.app([self.CEILING], "on", brightness=250)
        await asyncio.sleep(0.3)
        await self.app(self.CORNER, "off")
        self.assertEqual(self.holds(), [])

    async def test_a_lamp_of_the_part_that_is_away(self) -> None:
        await self.tables(lamps="reading_corner", held="reading_lamp")
        await self.app([self.SHELF], STATE_UNAVAILABLE)
        await self.app([self.READING], "off")
        self.assertEqual(self.held(), [self.READING])

    async def test_a_second_off_while_the_hold_stands(self) -> None:
        """The shelf is lit again and switched off again: the hold that stands goes on, with its start."""
        await self.tables(lamps="reading_corner", held="reading_lamp")
        await self.app(self.CORNER, "off")
        hold = self.desk.winner(self.READING)
        await self.app([self.SHELF], "on", brightness=90)
        await self.app([self.SHELF], "off")
        self.assertEqual(self.holds(), [("wall_dimmer", "reading_lamp")])
        self.assertIs(self.desk.winner(self.READING), hold)

    async def test_a_press_that_waits_keeps_back_only_its_own_lamps_off(self) -> None:
        """A row whose bridge steps the reading lamp waits for its report: the off of the corner is that press's. A
        row for the ceiling waits: the off of the corner is a hand's of its own."""
        row = (
            "  {name}:\n    event: event.library_tap\n    press: {name}\n    look: 'off'\n    lamps: {lamps}\n"
            "    source: library_remote\n    slot: hand\n    by: bridge\n"
            "    hold: {{presence: binary_sensor.library_presence, clear: 60}}\n"
        )
        more = "sets:\n  ceiling: [light.library_ceiling]\ncontrols:\n"
        more += row.format(name="tap_library", lamps="library") + row.format(name="tap_ceiling", lamps="ceiling")
        for name, expected in {"tap_library": [], "tap_ceiling": [("wall_dimmer", "reading_lamp")]}.items():
            with self.subTest(name):
                await self.tables(more, lamps="reading_corner", held="reading_lamp")
                self.hass.states.async_set("event.library_tap", BEFORE, {"event_type": name})
                await asyncio.sleep(0.002)
                self.press("event.library_tap", name)
                await self.app(self.CORNER, "off")
                self.assertIn(name, self.desk.waiting)
                self.assertEqual(self.holds(), expected)
                await asyncio.sleep(0.4)

    async def test_an_off_the_engine_sent(self) -> None:
        await self.tables(lamps="reading_corner", held="reading_lamp")
        await self.wish(slot="rule", look="off", address="library", source="dusk_rule")
        self.assertEqual(self.holds(), [])

    async def test_the_part_after_a_reload_and_a_restart(self) -> None:
        """The hold keeps its lamps over a restart; a reload that names other lamps meanwhile holds those."""
        await self.tables(lamps="reading_corner", held="reading_lamp")
        await self.app(self.CORNER, "off")
        await self.kill_and_start()
        self.hass.states.async_set("binary_sensor.library_presence", "on")
        await self.boot_home(presence="on")
        self.assertEqual(self.held(), [self.READING])
        self.assertEqual(self.calls.take(), [])
        await self.tables("sets:\n  ceiling: [light.library_ceiling]\n", lamps="library", held="ceiling")
        self.assertEqual(self.held(), [self.READING])
        await self.app(LIBRARY, "off")
        self.assertEqual(self.holds(), [("wall_dimmer", "ceiling")])

    async def test_a_reload_between_the_off_and_its_hold(self) -> None:
        """The shelf leaves the corner the row holds: it does not count as showing the hold's look."""
        await self.tables(held="reading_corner")
        row = self.desk.tables.hand_offs["library"]
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        text = rooms.read_text(encoding="utf-8")
        rooms.write_text(text.replace(f"[{', '.join(self.CORNER)}]", f"[{self.READING}]"), encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.desk._hold_hand_off(row, tuple(LIBRARY))
        await self.settle()
        self.assertEqual(self.held(), [self.READING])
        self.assertEqual(list(self.desk.shown), [self.READING])
        self.assertEqual(self.calls.take(), [])


class HandOffDarkenedTests(PartCase):
    """A show while the library carries a `hand_off` row. The show player drives the shelf, which was dark before and
    goes on reporting off, as a bridge's lamp under a stream does. Its reservation darkens the reading lamp and keeps
    its picture. The ceiling stays lit."""

    SHOW = {"source": "show_player", "session": "s1", "arm": "a1"}

    async def a_show(self) -> None:
        await self.tables(lamps="library")
        await self.app([self.SHELF], "off")
        await self.call("reserve", address="show_area", darken="reading_lamp", keep=True, **self.SHOW)
        await self.call("released", armed=True, **self.SHOW)
        await self.settle()
        self.assertEqual(self.calls.take(), off([self.READING]))
        self.assertEqual(self.holds(), [])

    async def the_show_ends(self) -> None:
        self.assertEqual(await self.call("released", armed=False, **self.SHOW), {"result": "released"})
        await self.settle()

    async def test_an_off_of_the_last_lit_lamp_during_the_show(self) -> None:
        """The reading lamp is dark by the show and owed its picture: no hand switched the library off, whether an app
        or a person in Home Assistant switched the ceiling off. The show's end gives the reading lamp back."""
        for user in (None, "person_1"):
            with self.subTest(user=user):
                await self.a_show()
                self.hass.states.async_set(self.CEILING, "off", {}, context=Context(user_id=user))
                await self.settle()
                self.assertEqual(self.holds(), [])
                await self.the_show_ends()
                self.assertEqual(self.holds(), [])
                self.assertEqual(
                    self.calls.take(), [("light", "turn_on", {"entity_id": [self.READING], "brightness": 180})]
                )

    async def test_a_person_lights_the_darkened_lamp_and_switches_the_room_off(self) -> None:
        """The reading lamp is the person's from the moment they lit it: the show's end does not light it again over
        their off."""
        await self.a_show()
        await self.app([self.READING], "on", brightness=90)
        self.assertEqual(self.calls.take(), [])
        await self.app([self.READING, self.CEILING], "off")
        self.assertEqual(self.holds(), [])
        await self.the_show_ends()
        self.assertEqual((self.calls.take(), self.hass.states.get(self.READING).state), ([], "off"))

    async def test_the_same_off_after_the_show(self) -> None:
        """Nothing is dark by a show any more: an app's off of the lit lamps, the ceiling last, is a hand's."""
        await self.a_show()
        await self.the_show_ends()
        self.calls.take()
        await self.app([self.READING, self.CEILING], "off")
        self.assertEqual(self.holds(), [("wall_dimmer", "library")])


class RowPartTests(PartCase):
    """A row that switches the library and holds its corner: a rule may light the ceiling again."""

    ROW = (
        "controls:\n  library_part:\n    event: event.library_tap\n    press: short_release\n    look: 'off'\n"
        "    lamps: library\n    held: reading_corner\n    source: library_remote\n    slot: hand\n    by: {by}\n"
        "    card: true\n    hold: {{presence: binary_sensor.library_presence, clear: 60}}\n"
    )

    async def row(self, by: str) -> None:
        await self.tables(self.ROW.format(by=by))
        self.hass.states.async_set("event.library_tap", BEFORE, {"event_type": "short_release"})
        await asyncio.sleep(0.002)

    async def test_a_press_the_engine_carries_out(self) -> None:
        for run in ("control", "card"):
            with self.subTest(run):
                await self.row("engine")
                if run == "control":
                    self.press("event.library_tap", "short_release")
                else:
                    await self.call("press", control="library_part")
                await self.settle()
                self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": [lamp]}) for lamp in LIBRARY])
                self.assertEqual(self.holds(), [("library_remote", "reading_corner")])
                self.assertEqual(self.held(), self.CORNER)
                rule = await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
                self.assertEqual([data["entity_id"] for _, _, data in self.calls.take()], [[self.CEILING]])
                await self.call("release", id=rule)
                await self.call("release", id=self.desk.winner(self.READING).id)
                await self.settle()

    async def test_a_press_a_bridge_carries_out(self) -> None:
        """All of the row's lamps confirm it, not only those it holds."""
        await self.row("bridge")
        self.press("event.library_tap", "short_release")
        await self.app(self.CORNER, "off")
        self.assertEqual(self.holds(), [])
        await asyncio.sleep(0.4)
        await self.app([self.CEILING], "off")
        self.assertEqual(self.holds(), [])
        await self.app(LIBRARY, "on", brightness=180)
        self.press("event.library_tap", "short_release")
        await self.app(LIBRARY, "off")
        self.assertEqual(self.holds(), [("library_remote", "reading_corner")])
        self.assertEqual(self.held(), self.CORNER)
        self.assertEqual(self.calls.take(), [])


class ScriptOffTests(HandOffCase):
    """The offs of a look's script in a room with hand_off: the engine's own, however late the lamps report them. The
    lamps report without the call's context, as a bridge's do."""

    GRACE = 0.2
    AREA = {"area_id": "{{ area_id('light.stairs_upper') }}"}
    DEVICE = {"device_id": "{{ ['light.stairs_upper', 'light.stairs_lower'] | map('device_id') | list }}"}

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        original = engine_module.HAND_OFF_GRACE
        engine_module.HAND_OFF_GRACE = self.GRACE
        self.addCleanup(setattr, engine_module, "HAND_OFF_GRACE", original)
        self.hass.states.async_set("light.stairs", "on", {"entity_id": STAIRS})
        off = {"action": "light.turn_off", "target": {"entity_id": "light.stairs"}}
        scripts = {
            "stairs_dark": [off],
            "stairs_dark_later": [{"delay": 3 * self.GRACE}, off],
            "stairs_fade": [{**off, "data": {"transition": 3 * self.GRACE}}],
            "stairs_dark_area": [{**off, "target": self.AREA}],
            "stairs_dark_device": [{**off, "target": self.DEVICE}],
        }
        self.assertTrue(
            await async_setup_component(
                self.hass, "script", {"script": {name: {"sequence": steps} for name, steps in scripts.items()}}
            )
        )
        await self.enable_hand_off()
        started = "      - action: script.turn_on\n        target: {{entity_id: script.{name}}}\n"
        looks = {
            "stairs_dark": "      - action: script.stairs_dark\n",
            "stairs_dark_later": started.format(name="stairs_dark_later"),
            "stairs_fade": started.format(name="stairs_fade"),
            "stairs_wave": "      - action: rest_command.atelier_board\n",
            "stairs_dark_area": "      - action: script.stairs_dark_area\n",
            "stairs_dark_device": "      - action: script.stairs_dark_device\n",
        }
        for name, target in (("fade_area", self.AREA), ("fade_device", self.DEVICE)):
            looks[name] = (
                f"      - action: light.turn_off\n        target: {json.dumps(target)}\n"
                f"        data: {{transition: {3 * self.GRACE}}}\n"
            )
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "looks:\n"
            + "".join(f"  {name}:\n    lamps: stairs\n    actions:\n{calls}" for name, calls in looks.items())
            + "  board_dark:\n    lamps: board\n    actions:\n      - action: rest_command.atelier_board\n"
            "        data: {body: '{\"on\": false}'}\n"
            + f"  slow_off:\n    values: {{state: off}}\n    transition: {3 * self.GRACE}\n"
            "  stairs_off_call:\n    lamps: stairs\n    actions:\n      - action: light.turn_off\n"
            "        target: {entity_id: light.stairs}\n"
            "  library_lit_off:\n    lamps: library\n    actions:\n      - action: light.turn_off\n"
            "        target:\n          entity_id: >-\n"
            "            {{ ['light.library_ceiling'] | select('is_state', 'on') | list }}\n"
            "  fade_and_board:\n    lamps: stairs\n    actions:\n      - action: light.turn_off\n"
            f"        target: {{entity_id: light.stairs}}\n        data: {{transition: {3 * self.GRACE}}}\n"
            "      - action: rest_command.atelier_board\n",
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        self.bridge_sets(STAIRS, "on", brightness=60)
        await self.settle()

    def offs(self) -> int:
        return sum(action == "turn_off" for _, action, _ in self.calls.take())

    async def dark(self, look: str) -> None:
        await self.wish(slot="rule", look=look, address="stairs", source="stairs_motion")

    async def test_an_off_a_looks_script_sends_at_once(self) -> None:
        await self.dark("stairs_dark")
        self.assertEqual(self.offs(), 1)
        self.assertEqual([self.hass.states.get(lamp).state for lamp in STAIRS], ["off", "off"])
        self.assertIsNone(self.hold())

    async def test_an_off_a_looks_script_sends_later(self) -> None:
        """A script the look only starts switches the stairs off after the grace of the engine's call has passed."""
        await self.dark("stairs_dark_later")
        await asyncio.sleep(4 * self.GRACE)
        await self.settle()
        self.assertEqual(self.offs(), 1)
        self.assertEqual([self.hass.states.get(lamp).state for lamp in STAIRS], ["off", "off"])
        self.assertIsNone(self.hold())

    async def dark_through(self, groups: dict) -> None:
        """The script's off names a group whose members Home Assistant gives like this."""
        for group, members in groups.items():
            self.hass.states.async_set(group, "on", {"entity_id": members})
        self.silent()
        await self.dark("stairs_dark")
        self.assertEqual(self.offs(), 1)
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())

    async def test_an_off_of_a_bridges_room(self) -> None:
        """A bridge's room names its lamps as a set."""
        await self.dark_through({"light.stairs": set(STAIRS)})

    async def test_an_off_of_a_group_of_bridges_rooms(self) -> None:
        upper, lower = STAIRS
        await self.dark_through(
            {"light.stairs": ["light.stairs_top", "light.stairs_foot"]}
            | {"light.stairs_top": {upper}, "light.stairs_foot": {lower}}
        )

    async def place(self) -> None:
        """The stairs' lamps are devices of an area of their own."""
        await self.add_targets()
        entities, devices = er.async_get(self.hass), dr.async_get(self.hass)
        area = ar.async_get(self.hass).async_create("Upper Stairwell")
        for lamp in STAIRS:
            entry_id = entities.async_get(lamp).config_entry_id
            device = devices.async_get_or_create(config_entry_id=entry_id, identifiers={("zha", lamp)})
            devices.async_update_device(device.id, area_id=area.id)
            entities.async_update_entity(lamp, device_id=device.id)
        await self.settle()

    async def test_an_off_of_the_lamps_area_or_devices(self) -> None:
        await self.place()
        self.silent()
        for look in ("stairs_dark_area", "stairs_dark_device"):
            with self.subTest(look):
                self.bridge_sets(STAIRS, "on", brightness=60)
                await self.dark(look)
                self.assertEqual(self.offs(), 1)
                self.bridge_sets(STAIRS, "off")
                await self.settle()
                self.assertIsNone(self.hold())
                await asyncio.sleep(1.5 * self.GRACE)

    async def fade(self, look: str) -> None:
        """The lamps report off at the end of the fade, later than the grace after the call; once the fade and its
        grace are over, an off is a hand's."""
        self.silent()
        await self.dark(look)
        self.assertGreaterEqual(self.offs(), 1)
        await asyncio.sleep(3 * self.GRACE)
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())
        self.bridge_sets(STAIRS, "on", brightness=60)
        await asyncio.sleep(1.5 * self.GRACE)
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_a_looks_script_that_fades_to_off(self) -> None:
        await self.fade("stairs_fade")

    async def test_a_look_that_fades_to_off(self) -> None:
        await self.fade("slow_off")

    async def test_a_fade_whose_lamps_report_each_step(self) -> None:
        """Levels that fall are the fade's own reports."""
        self.silent()
        await self.dark("slow_off")
        for brightness in (40, 20):
            await asyncio.sleep(1.4 * self.GRACE)
            self.bridge_sets(STAIRS, "on", brightness=brightness)
        await self.settle()
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())

    async def test_a_person_lights_the_stairs_during_a_fade(self) -> None:
        """That ends the fade: the off after it is a hand's, although the fade would still go on."""
        self.silent()
        for look in ("slow_off", "stairs_fade"):
            for shown in ("off", "on"):
                with self.subTest(look=look, shown_during_the_fade=shown):
                    self.bridge_sets(STAIRS, "on", brightness=60)
                    await self.dark(look)
                    if shown == "off":
                        self.bridge_sets(STAIRS, "off")
                    await asyncio.sleep(1.2 * self.GRACE)
                    self.assertIsNone(self.hold())
                    self.bridge_sets(STAIRS, "on", brightness=200)
                    await self.settle()
                    self.bridge_sets(STAIRS, "off")
                    await self.settle()
                    self.assertIsNotNone(self.hold())
                    for wish_id in list(self.desk.wishes):
                        await self.call("release", id=wish_id)
                    await asyncio.sleep(4 * self.GRACE)

    async def test_a_person_lights_one_lamp_during_the_fade_of_both(self) -> None:
        """That ends the fade of the other one too: the off of both after it is a hand's."""
        self.silent()
        for look in ("slow_off", "stairs_fade"):
            with self.subTest(look):
                self.bridge_sets(STAIRS, "on", brightness=60)
                await self.dark(look)
                await asyncio.sleep(1.2 * self.GRACE)
                self.bridge_sets(STAIRS[:1], "on", brightness=200)
                await self.settle()
                self.bridge_sets(STAIRS, "off")
                await self.settle()
                self.assertIsNotNone(self.hold())
                for wish_id in list(self.desk.wishes):
                    await self.call("release", id=wish_id)
                await asyncio.sleep(4 * self.GRACE)

    async def refused_fade(self, look: str, calls: int) -> None:
        """The stairs stay lit and the wish ends: an app's off after the grace of the call is a hand's."""
        self.calls.refuse("light", "turn_off", calls)
        await self.dark(look)
        self.assertEqual(self.offs(), calls)
        await self.call("release", id=next(iter(self.desk.wishes)))
        await asyncio.sleep(1.2 * self.GRACE)
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_a_fade_the_bridge_refuses(self) -> None:
        await self.refused_fade("slow_off", 2)

    async def test_a_refused_fade_of_the_lamps_area(self) -> None:
        await self.place()
        await self.refused_fade("fade_area", 1)

    async def test_a_refused_fade_of_the_lamps_devices(self) -> None:
        await self.place()
        await self.refused_fade("fade_device", 1)

    async def test_a_fade_without_an_answer(self) -> None:
        """The call may have reached the stairs all the same: their off at its end is the engine's."""
        original = send_module.LIMIT
        send_module.LIMIT = 0.05
        self.addCleanup(setattr, send_module, "LIMIT", original)
        self.calls.hold("light", "turn_off")
        await self.dark("fade_and_board")
        self.assertEqual(self.offs(), 1)
        self.assertEqual(self.desk.sent["light.stairs_lower light.stairs_upper"].answer, send_module.NO_ANSWER)
        await asyncio.sleep(3 * self.GRACE)
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())

    async def test_a_fade_before_a_call_that_is_refused(self) -> None:
        """The look's second call is refused, but its first one fades the stairs to off."""
        self.silent()
        self.calls.refuse("rest_command", "atelier_board")
        await self.dark("fade_and_board")
        self.assertEqual(self.offs(), 1)
        await asyncio.sleep(3 * self.GRACE)
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNone(self.hold())

    async def test_a_rules_own_fade_counts_from_its_call(self) -> None:
        """A rule's off with a transition, not a look's: the grace is the call's, and does not wait for the end."""
        self.silent()
        fade = {"entity_id": "light.stairs", "transition": 3 * self.GRACE}
        await self.hass.services.async_call("light", "turn_off", fade, blocking=True, context=Context())
        await asyncio.sleep(1.2 * self.GRACE)
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def lit_during_the_fade(self, look: str) -> None:
        """The engine lights the stairs during their fade: an off after that and its grace is a hand's."""
        self.silent()
        await self.dark(look)
        await self.walk()
        await asyncio.sleep(1.5 * self.GRACE)
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_a_look_that_lights_the_stairs_ends_a_scripts_fade(self) -> None:
        await self.lit_during_the_fade("stairs_fade")

    async def test_a_look_that_lights_the_stairs_ends_a_looks_fade(self) -> None:
        await self.lit_during_the_fade("slow_off")

    async def test_a_persons_own_call_of_the_same_script(self) -> None:
        await self.hass.services.async_call("script", "stairs_dark", blocking=True, context=Context(user_id="person_1"))
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_an_off_by_hand_after_the_scripts(self) -> None:
        await self.dark("stairs_dark")
        self.bridge_sets(STAIRS, "on", brightness=60)
        await asyncio.sleep(1.5 * self.GRACE)
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_an_off_that_names_no_lamp(self) -> None:
        """No lamp of the library is lit, so its look's off names none: it counts for no lamp, also where a look of
        the stairs makes such a call."""
        self.hass.states.async_set("light.library_ceiling", "off")
        await self.wish(slot="rule", look="library_lit_off", address="library", source="dusk_rule")
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": []})])
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())

    async def test_a_looks_script_is_no_call_from_outside(self) -> None:
        """The stairs are in shadow, and a look of the atelier's board calls the script that switches them off: that is
        no call from outside in the record; the script's call is one when a person starts it."""
        await self.enable_hand_off(shadow=True)
        (self.config_dir / "lightdesk" / "board.yaml").write_text(
            "looks:\n  board_and_stairs:\n    lamps: board\n    actions:\n      - action: script.stairs_dark\n",
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)

        def observed() -> list[list[str]]:
            return [entry["calls"] for entry in self.desk.record if entry["kind"] == "observed_call"]

        await self.wish(slot="rule", look="board_and_stairs", address="board", source="dusk_rule")
        self.assertEqual(self.offs(), 1)
        self.assertEqual(observed(), [])
        await self.hass.services.async_call("script", "stairs_dark", blocking=True, context=Context(user_id="person_1"))
        self.assertEqual(observed(), [["light.turn_off light.stairs"]])

    async def test_the_engines_own_call_counts_for_its_own_lamps(self) -> None:
        """The atelier's board goes dark by an action a look of the stairs calls too: the stairs' off by an app right
        after it is a hand's."""
        await self.wish(slot="rule", look="board_dark", address="board", source="dusk_rule")
        self.bridge_sets(STAIRS, "off")
        await self.settle()
        self.assertIsNotNone(self.hold())
