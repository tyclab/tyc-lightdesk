"""Commands: step, toggle, recall and signal, checked when they leave the queue and sent once; the kept level; a step
by the caller's amount and a room's group."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import patch

import probatio
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from custom_components.tyc_lightdesk import DATA
from harness import DOMAIN, EngineCase, put_home

ATELIER = ["light.atelier_bench", "light.atelier_board"]
LIBRARY = ["light.library_ceiling", "light.library_reading", "light.library_shelf"]
STAIRS = ["light.stairs_upper", "light.stairs_lower"]
GROUP = "light.library"
"""The library's bridge room over its three lamps: the library's group in the example home."""


def turn_on(lamps: list[str], **values) -> tuple[str, str, dict]:
    return ("light", "turn_on", {"entity_id": lamps, **values})


def turn_off(lamps: list[str]) -> tuple[str, str, dict]:
    return ("light", "turn_off", {"entity_id": lamps})


def toggle(lights: list[str]) -> tuple[str, str, dict]:
    return ("light", "toggle", {"entity_id": lights})


class CommandCase(EngineCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        put_home(self.config_dir / "lightdesk")
        await self.add_targets()
        self.lamps("off")
        self.looks()
        self.assertTrue(await self.setup_engine())
        await self.start()

    @property
    def desk(self):
        return self.hass.data[DATA]

    def lamp(self, lamp: str, brightness: int | None) -> None:
        if brightness:
            self.hass.states.async_set(lamp, "on", {"brightness": brightness})
        else:
            self.hass.states.async_set(lamp, "off", {})

    async def command(self, settle: bool = True, /, **data) -> dict:
        answer = await self.call("command", **data)
        if settle:
            await self.settle()
        return answer


class StepTests(CommandCase):
    async def test_a_step_to_a_room_that_went_off(self) -> None:
        """The knob's up reaches every lamp of a lit room, so only the check at the queue's end keeps it off.
        The step waits behind a send to the bench, on the library's bridge."""
        for lamp in ("light.library_ceiling", "light.library_reading", "light.library_shelf"):
            self.lamp(lamp, 150)
        entered, release = self.calls.hold("light", "turn_on", "light.atelier_bench")
        await self.call("wish", slot="rule", look="warm_low", address="atelier", source="stairs_motion")
        await entered.wait()
        await self.command(False, action="step", step="knob", direction="up", address="library", source="wall_dimmer")
        self.lamps("off")
        release.set()
        await self.settle()
        self.assertEqual(sorted(call[2]["entity_id"][0] for call in self.calls.take()), ATELIER)
        self.assertEqual(self.hass.states.get("light.library_ceiling").state, "off")

    async def test_a_step_down_that_never_goes_off(self) -> None:
        self.lamp("light.library_ceiling", 150)
        self.lamp("light.library_reading", 1)
        await self.command(action="step", step="quarter", direction="down", address="library", source="wall_dimmer")
        self.assertEqual(
            self.calls.take(),
            [turn_on(["light.library_ceiling"], brightness=86), turn_on(["light.library_reading"], brightness=1)],
        )

    async def test_a_step_up_reaches_the_lit_lamps(self) -> None:
        self.lamp("light.library_ceiling", 200)
        await self.command(action="step", step="quarter", direction="up", address="library", source="wall_dimmer")
        self.assertEqual(self.calls.take(), [turn_on(["light.library_ceiling"], brightness=255)])

    async def test_the_amount_per_technology(self) -> None:
        self.lamp("light.library_shelf", 100)
        self.lamp("light.atelier_board", 100)
        await self.command(action="step", step="knob", direction="down", address="show_area", source="wall_dimmer")
        self.assertEqual(
            self.calls.take(),
            [turn_on(["light.library_shelf"], brightness=80), turn_on(["light.atelier_board"], brightness=49)],
        )

    async def test_a_row_that_reaches_all_lamps_and_may_go_off(self) -> None:
        self.lamp("light.stairs_upper", 100)
        await self.command(action="step", step="knob", direction="up", address="stairs", source="wall_dimmer")
        self.assertEqual(
            self.calls.take(),
            [turn_on(["light.stairs_upper"], brightness=126), turn_on(["light.stairs_lower"], brightness=26)],
        )
        self.lamp("light.stairs_upper", 20)
        self.lamp("light.stairs_lower", 50)
        await self.command(action="step", step="knob", direction="down", address="stairs", source="wall_dimmer")
        self.assertEqual(
            self.calls.take(), [turn_off(["light.stairs_upper"]), turn_on(["light.stairs_lower"], brightness=24)]
        )

    async def test_a_command_past_its_time_limit(self) -> None:
        self.lamp("light.library_ceiling", 150)
        entered, release = self.calls.hold("light", "turn_on", "light.atelier_bench")
        await self.call("wish", slot="rule", look="warm_low", address="atelier", source="stairs_motion")
        await entered.wait()
        answer = await self.command(
            False,
            action="step",
            step="quarter",
            direction="down",
            address="library",
            source="wall_dimmer",
            limit=0.05,
        )
        self.assertEqual(answer["result"], "queued")
        self.assertRegex(answer["id"], r"^[0-9A-Z]{26}$")
        await asyncio.sleep(0.1)
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            release.set()
            await self.settle()
        self.assertEqual(sorted(call[2]["entity_id"][0] for call in self.calls.take()), ATELIER)
        self.assertIn(
            f"Command {answer['id']} (step for library from wall_dimmer) expired: its time limit passed",
            logs.output[-1],
        )

    async def test_each_command_has_its_own_id(self) -> None:
        answers = [await self.command(action="toggle", address="library", source="wall_dimmer") for _ in range(3)]
        self.assertEqual(len({answer["id"] for answer in answers}), 3)


class ToggleRecallTests(CommandCase):
    async def test_a_toggle(self) -> None:
        self.lamp("light.library_reading", 80)
        await self.command(action="toggle", address="library", source="wall_dimmer")
        self.assertEqual(self.calls.take(), [turn_off(["light.library_reading"])])
        await self.command(action="toggle", address="library", source="wall_dimmer")
        self.assertEqual(
            self.calls.take(), [turn_on(["light.library_ceiling", "light.library_reading", "light.library_shelf"])]
        )

    async def test_a_recall_is_sent_once_and_holds_nothing(self) -> None:
        await self.command(action="recall", look="library_bright", address="library", source="wall_dimmer")
        self.assertEqual(
            self.calls.take(), [("scene", "turn_on", {"entity_id": "scene.library_bright", "transition": 2.0})]
        )
        self.assertEqual(self.desk.wishes, {})
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_refusals(self) -> None:
        cases = {
            "an unknown source": ({"action": "toggle", "source": "doorbell"}, "'doorbell' is no source"),
            "an unknown address": ({"action": "toggle", "address": "cellar"}, "no room or set is named 'cellar'"),
            "a single lamp's entity": (
                {"action": "toggle", "address": "light.library_reading"},
                "'light.library_reading' is a lamp's entity, no address: name a set that holds it",
            ),
            "an unknown step": ({"action": "step", "step": "half", "direction": "up"}, "'half' is no step"),
            "a step without direction": ({"action": "step", "step": "quarter"}, "a step goes up or down"),
            "an amount on a toggle": ({"action": "toggle", "amount": 3}, "only a step takes an amount"),
            "a recall without look": ({"action": "recall"}, "a recall names its look"),
            "a recall of part of a whole look": (
                {"action": "recall", "look": "library_dusk", "address": "reading_corner"},
                "look library_dusk goes out whole: its address is all of library",
            ),
        }
        for case, (change, reason) in cases.items():
            with self.subTest(case):
                data = {"address": "library", "source": "wall_dimmer", **change}
                with self.assertRaises(ServiceValidationError) as refused:
                    await self.command(**data)
                self.assertIn(reason, str(refused.exception))
        self.assertEqual(self.calls.take(), [])


class RankTests(CommandCase):
    """A command acts only on lamps where no higher slot than its source's wins, unless its source's row names it."""

    async def wish(self, **data) -> None:
        await self.call("wish", **data)
        await self.settle()
        self.calls.take()

    async def test_a_toggle_leaves_lamps_a_higher_slot_holds(self) -> None:
        await self.wish(slot="alarm", look="alarm_red", address="reading_lamp", source="smoke_alarm")
        await self.command(action="toggle", address="library", source="wall_dimmer")
        self.assertEqual(self.calls.take(), [turn_on(["light.library_ceiling", "light.library_shelf"])])
        await self.command(action="toggle", address="library", source="wall_dimmer")
        self.assertEqual(self.calls.take(), [turn_off(["light.library_ceiling", "light.library_shelf"])])
        self.assertEqual(self.hass.states.get("light.library_reading").state, "on")
        self.assertEqual(self.desk.winner("light.library_reading").source, "smoke_alarm")

    async def test_a_toggle_where_a_higher_slot_holds_every_lamp(self) -> None:
        await self.wish(slot="alarm", look="alarm_red", address="stairs", source="smoke_alarm")
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            await self.command(action="toggle", address="stairs", source="wall_dimmer")
        self.assertEqual(self.calls.take(), [])
        self.assertIn("dropped: a higher slot holds every lamp of stairs", logs.output[-1])

    async def test_a_lower_slot_does_not_keep_a_command_off(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        await self.command(action="toggle", address="library", source="wall_dimmer")
        self.assertEqual(
            self.calls.take(), [turn_off(["light.library_ceiling", "light.library_reading", "light.library_shelf"])]
        )

    async def test_a_whole_look_beside_a_held_lamp(self) -> None:
        await self.wish(slot="alarm", look="alarm_red", address="reading_lamp", source="smoke_alarm")
        await self.command(action="recall", look="library_bright", address="library", source="wall_dimmer")
        self.assertEqual(self.calls.take(), [])

    async def test_a_command_the_source_row_names(self) -> None:
        slots = self.config_dir / "lightdesk" / "slots.yaml"
        text = slots.read_text(encoding="utf-8")
        slots.write_text(
            text.replace("wall_dimmer: {slots: [hand]}", "wall_dimmer: {slots: [hand], regardless: [toggle]}"),
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.wish(slot="alarm", look="alarm_red", address="reading_lamp", source="smoke_alarm")
        await self.command(action="toggle", address="library", source="wall_dimmer")
        self.assertEqual(self.calls.take(), [turn_off(["light.library_reading"])])
        await self.command(action="recall", look="library_bright", address="library", source="wall_dimmer")
        self.assertEqual(self.calls.take(), [])


class SignalTests(CommandCase):
    async def test_a_lamp_is_identified(self) -> None:
        await self.call("wish", slot="rule", look="warm_low", address="library", source="dusk_rule")
        await self.settle()
        self.calls.take()
        await self.command(action="signal", address="reading_lamp", source="wall_dimmer", blinks=2, period=0.1)
        reading = ["light.library_reading"]
        self.assertEqual(
            self.calls.take(),
            [
                turn_on(reading, brightness=180),
                turn_on(reading, brightness=60),
                turn_on(reading, brightness=180),
                turn_on(reading, brightness=60),
            ],
        )
        self.assertEqual(self.hass.states.get("light.library_reading").attributes["brightness"], 60)
        self.assertEqual([wish.look for wish in self.desk.wishes.values()], ["warm_low"])

    async def test_a_wish_during_a_signal_goes_out_after_it(self) -> None:
        self.lamp("light.library_reading", 150)
        await self.command(False, action="signal", address="reading_lamp", source="wall_dimmer", period=0.2)
        await asyncio.sleep(0.05)
        await self.call("wish", slot="hand", look="alarm_red", address="reading_lamp", source="wall_dimmer")
        await self.settle()
        made = self.calls.take()
        self.assertEqual(len(made), 7)
        self.assertEqual(made[-1], turn_on(["light.library_reading"], brightness=255, rgb_color=(255, 0, 0)))

    async def test_a_lit_lamp_without_a_level_is_lit_again(self) -> None:
        self.hass.states.async_set("light.library_reading", "on", {})
        await self.command(action="signal", address="reading_lamp", source="wall_dimmer", blinks=1, period=0.1)
        reading = ["light.library_reading"]
        self.assertEqual(self.calls.take(), [turn_on(reading, brightness=180), turn_on(reading)])
        self.assertEqual(self.hass.states.get("light.library_reading").state, "on")

    async def test_a_signal_to_lamps_that_show_nothing(self) -> None:
        self.hass.states.async_set("light.library_reading", "unknown")
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            await self.command(action="signal", address="reading_lamp", source="wall_dimmer", period=0.1)
        self.assertEqual(self.calls.take(), [])
        self.assertIn("dropped: none of its lamps shows on or off", logs.output[-1])

    async def test_a_higher_slot_ends_a_signal(self) -> None:
        """The alarm takes the lamp after the first flash: no more blinks, and the alarm's look goes out next."""
        self.lamp("light.library_reading", 150)
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            await self.command(False, action="signal", address="reading_lamp", source="wall_dimmer", period=0.2)
            await asyncio.sleep(0.05)
            await self.call("wish", slot="alarm", look="alarm_red", address="reading_lamp", source="smoke_alarm")
            await self.settle()
        reading = ["light.library_reading"]
        self.assertEqual(
            self.calls.take(),
            [turn_on(reading, brightness=40), turn_on(reading, brightness=255, rgb_color=(255, 0, 0))],
        )
        self.assertTrue(any("stopped: a higher slot took one of its lamps" in line for line in logs.output))


class KeptLevelTests(CommandCase):
    async def wish(self, **data) -> str:
        answer = await self.call("wish", **data)
        await self.settle()
        return answer["id"]

    async def release(self, wish_id: str) -> None:
        await self.call("release", id=wish_id)
        await self.settle()

    async def test_a_kept_level_comes_back(self) -> None:
        self.lamp("light.atelier_board", 200)
        dim = await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True)
        self.assertEqual(self.calls.take(), [turn_on(["light.atelier_board"], brightness=60, color_temp_kelvin=2400)])
        # F7: releasing the last wish sends nothing; the kept level waits until a non-level look wins.
        await self.release(dim)
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.desk.levels["light.atelier_board"].level, 200)
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(
            self.calls.take(),
            [
                ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"}),
                turn_on(["light.atelier_board"], brightness=200),
            ],
        )

    async def test_after_the_look_that_wins_then(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.lamp("light.atelier_board", 180)
        dim = await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True)
        self.calls.take()
        await self.release(dim)
        self.assertEqual(
            self.calls.take(),
            [
                ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"}),
                turn_on(["light.atelier_board"], brightness=180),
            ],
        )

    async def test_not_under_values_that_set_their_own(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="board", source="dusk_rule")
        dim = await self.wish(slot="hand", look="alarm_red", address="board", source="wall_dimmer", keep_level=True)
        self.calls.take()
        await self.release(dim)
        self.assertEqual(self.calls.take(), [turn_on(["light.atelier_board"], brightness=60, color_temp_kelvin=2400)])

    async def test_not_over_a_higher_slots_look(self) -> None:
        self.lamp("light.atelier_board", 200)
        dim = await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True)
        await self.wish(slot="away", look="atelier_tide", address="board", source="away_mode")
        self.calls.take()
        await self.release(dim)
        self.assertEqual(self.calls.take(), [])

    async def test_the_level_waits_for_the_winners_look(self) -> None:
        """The rule's look may not be sent again, so the lamp keeps the dim: its level is not given back over it."""
        self.lamp("light.atelier_board", 200)
        await self.wish(slot="rule", look="atelier_wave", address="board", source="dusk_rule")
        dim = await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True)
        self.calls.take()
        await self.release(dim)
        self.assertEqual(self.calls.take(), [])

    async def test_back_when_the_end_passed_while_home_assistant_was_down(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.lamp("light.atelier_board", 200)
        until = (dt_util.utcnow() + timedelta(seconds=0.3)).isoformat()
        await self.wish(
            slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True, until=until
        )
        await self.kill_and_start()
        await asyncio.sleep(0.4)
        self.lamps("off")
        self.looks()
        self.lamp("light.atelier_board", 60)
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(
            self.calls.take(),
            [
                ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"}),
                turn_on(["light.atelier_board"], brightness=200),
            ],
        )

    async def test_back_when_a_reload_drops_the_wish(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.lamp("light.atelier_board", 200)
        await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True)
        self.calls.take()
        slots = self.config_dir / "lightdesk" / "slots.yaml"
        slots.write_text(
            slots.read_text(encoding="utf-8").replace("  wall_dimmer: {slots: [hand]}\n", ""), encoding="utf-8"
        )
        (self.config_dir / "lightdesk" / "controls.yaml").unlink()  # its rows name the source
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()
        self.assertEqual([w.source for w in self.desk.wishes.values()], ["dusk_rule"])
        self.assertEqual(
            self.calls.take(),
            [
                ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"}),
                turn_on(["light.atelier_board"], brightness=200),
            ],
        )

    async def test_a_release_while_its_own_look_is_on_the_way(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.calls.take()
        self.lamp("light.atelier_board", 200)
        entered, go = self.calls.hold("light", "turn_on")
        dim = (
            await self.call(
                "wish", slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True
            )
        )["id"]
        async with asyncio.timeout(2):
            await entered.wait()
        await self.call("release", id=dim)
        go.set()
        await self.settle()
        board = ["light.atelier_board"]
        self.assertEqual(
            self.calls.take(),
            [
                turn_on(board, brightness=60, color_temp_kelvin=2400),
                ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"}),
                turn_on(board, brightness=200),
            ],
        )

    async def test_each_kept_level_goes_back_once(self) -> None:
        """The dim reached the board first and the bench later; it ends while its look is on the way to the bench:
        the board gets its level at the end, the bench after its send, each once."""
        self.hass.states.async_set("scene.atelier_dusk", "unknown")
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "sets:\n  bench: [light.atelier_bench]\n"
            "looks:\n  atelier_dusk:\n    lamps: atelier\n    scene: scene.atelier_dusk\n",
            encoding="utf-8",
        )
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.wish(slot="rule", look="atelier_dusk", address="atelier", source="dusk_rule")
        self.lamp("light.atelier_board", 200)
        self.lamp("light.atelier_bench", 150)
        away = await self.wish(slot="away", look="warm_low", address="bench", source="away_mode")
        dim = await self.wish(slot="hand", look="alarm_red", address="atelier", source="wall_dimmer", keep_level=True)
        self.calls.take()
        entered, go = self.calls.hold("light", "turn_on")
        await self.call("release", id=away)
        async with asyncio.timeout(2):
            await entered.wait()
        await self.call("release", id=dim)
        go.set()
        await self.settle()
        made = self.calls.take()
        self.assertEqual(
            [c for c in made if c[:2] == ("light", "turn_on")],
            [
                turn_on(["light.atelier_bench"], brightness=255, rgb_color=(255, 0, 0)),
                turn_on(["light.atelier_board"], brightness=200),
                turn_on(["light.atelier_bench"], brightness=60),
            ],
        )

    async def test_two_ends_while_home_assistant_was_down(self) -> None:
        """Both wishes on the board end at the start: the level goes back once both are gone, not under the rule's
        look that was about to end too."""
        self.lamp("light.atelier_board", 200)
        for sensor in ("binary_sensor.dimmed", "binary_sensor.red"):
            self.hass.states.async_set(sensor, "on")
        await self.wish(
            slot="hand",
            look="warm_low",
            address="board",
            source="wall_dimmer",
            keep_level=True,
            **{"while": "{{ is_state('binary_sensor.dimmed', 'on') }}"},
        )
        await self.wish(
            slot="rule",
            look="alarm_red",
            address="board",
            source="dusk_rule",
            **{"while": "{{ is_state('binary_sensor.red', 'on') }}"},
        )
        await self.kill_and_start()
        self.lamps("off")
        self.looks()
        self.lamp("light.atelier_board", 60)
        for sensor in ("binary_sensor.dimmed", "binary_sensor.red"):
            self.hass.states.async_set(sensor, "off")
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.desk.wishes, {})
        self.assertEqual(self.calls.take(), [])
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(
            self.calls.take(),
            [
                ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"}),
                turn_on(["light.atelier_board"], brightness=200),
            ],
        )

    async def test_two_ends_that_pass_while_home_assistant_starts(self) -> None:
        """Both ends are still to come when the engine is set up and have passed when Home Assistant has started."""
        self.lamp("light.atelier_board", 200)
        end = dt_util.utcnow() + timedelta(minutes=5)
        until = end.isoformat()
        await self.wish(
            slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True, until=until
        )
        await self.wish(slot="rule", look="alarm_red", address="board", source="dusk_rule", until=until)
        await self.kill_and_start()
        self.lamps("off")
        self.looks()
        self.lamp("light.atelier_board", 60)
        self.assertTrue(await self.setup_engine())
        self.assertEqual(len(self.desk.wishes), 2)
        with patch.object(dt_util, "utcnow", return_value=end + timedelta(seconds=1)):
            await self.start()
            await self.settle()
        self.assertEqual(self.desk.wishes, {})
        self.assertEqual(self.calls.take(), [])
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(
            self.calls.take(),
            [
                ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"}),
                turn_on(["light.atelier_board"], brightness=200),
            ],
        )

    async def test_a_release_before_home_assistant_has_started(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.lamp("light.atelier_board", 200)
        dim = await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True)
        await self.kill_and_start()
        self.lamps("off")
        self.looks()
        self.lamp("light.atelier_board", 60)
        self.assertTrue(await self.setup_engine())
        await self.call("release", id=dim)
        await self.start()
        self.assertEqual(
            self.calls.take(),
            [
                ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"}),
                turn_on(["light.atelier_board"], brightness=200),
            ],
        )

    async def test_the_kept_level_survives_a_restart(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.lamp("light.atelier_board", 200)
        dim = await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True)
        await self.kill_and_start()
        self.lamps("off")
        self.looks()
        self.lamp("light.atelier_board", 60)
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.calls.take(), [])
        await self.release(dim)
        self.assertEqual(
            self.calls.take(),
            [
                ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"}),
                turn_on(["light.atelier_board"], brightness=200),
            ],
        )

    async def test_non_wled_kept_level_skips_dark_lamp_and_respects_hand_change_during_wish(self) -> None:
        """F3 & F4: on a non-WLED lamp, a kept level never wakes a dark lamp (Nor overwrites a scene that reports
        lit only later), and a hand brightness change while the keep_level wish is active clears the saved level."""
        # F3: Hue lamp kept 180, goes off, then a room scene wins while the lamp is off -> stays off, and a delayed
        # bridge "on" report from the scene keeps the scene's own brightness (100) rather than replaying 180.
        self.lamp("light.library_reading", 180)
        dim = await self.wish(
            slot="hand", look="warm_low", address="reading_lamp", source="wall_dimmer", keep_level=True
        )
        self.lamp("light.library_reading", None)
        await self.settle()
        self.calls.take()
        await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        await self.release(dim)
        self.assertEqual(
            self.calls.take(),
            [("hue", "activate_scene", {"entity_id": "scene.library_dusk", "dynamic": True})],
        )
        self.assertEqual(self.hass.states.get("light.library_reading").state, "off")
        self.lamp("light.library_reading", 100)
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        self.assertNotIn("light.library_reading", self.desk.levels)

        # F4: Hue lamp at 180, dimmed to 60 with keep_level=True, then hand sets 120 during the dim -> 180 is cleared.
        self.lamp("light.library_reading", 180)
        await self.settle()
        dim2 = await self.wish(
            slot="hand", look="warm_low", address="reading_lamp", source="wall_dimmer", keep_level=True
        )
        self.assertEqual(self.desk.wishes[dim2].kept["light.library_reading"], 180)
        self.calls.take()
        self.lamp("light.library_reading", 120)
        await self.settle()
        self.assertNotIn("light.library_reading", self.desk.wishes[dim2].kept)
        await self.release(dim2)
        self.assertEqual(
            self.calls.take(),
            [("hue", "activate_scene", {"entity_id": "scene.library_dusk", "dynamic": True})],
        )
        self.assertEqual(self.hass.states.get("light.library_reading").attributes["brightness"], 120)

    async def test_signal_refused_restore_retries_winner_instead_of_leaving_lamp_flashed(self) -> None:
        """F9: if the post-blink restore of a signal is refused, shown is cleared so the winning wish re-sends."""
        await self.wish(slot="rule", look="warm_low", address="reading_lamp", source="dusk_rule")
        self.calls.take()
        orig_handle = self.calls.handle
        call_num = 0

        async def fail_second_turn_on(call):
            nonlocal call_num
            if (call.domain, call.service) == ("light", "turn_on"):
                call_num += 1
                if call_num == 2:
                    from homeassistant.exceptions import HomeAssistantError

                    self.calls.made.append((call.domain, call.service, dict(call.data)))
                    raise HomeAssistantError("bridge dropped restore")
            return await orig_handle(call)

        self.hass.services.async_register("light", "turn_on", fail_second_turn_on)
        await self.command(action="signal", address="reading_lamp", source="wall_dimmer", blinks=1, period=0.1)
        await self.settle()
        self.assertEqual(self.hass.states.get("light.library_reading").attributes["brightness"], 60)

    async def test_multi_lamp_signal_stopped_by_higher_slot_restores_remaining_lamps(self) -> None:
        """B4: when a signal flashes the library and the alarm takes only the reading lamp, ceiling and shelf get
        their pre-signal brightness back instead of staying flashed."""
        for lamp in ("light.library_ceiling", "light.library_reading", "light.library_shelf"):
            self.lamp(lamp, 150)
        await self.command(False, action="signal", address="library", source="wall_dimmer", period=0.2)
        await asyncio.sleep(0.05)
        await self.call("wish", slot="alarm", look="alarm_red", address="reading_lamp", source="smoke_alarm")
        await self.settle()
        self.assertEqual(self.hass.states.get("light.library_ceiling").attributes["brightness"], 150)
        self.assertEqual(self.hass.states.get("light.library_shelf").attributes["brightness"], 150)
        self.assertEqual(self.hass.states.get("light.library_reading").attributes["brightness"], 255)


class GroupCase(CommandCase):
    """The library and its group, light.library, which its bridge reports with the library's lamps as members."""

    def room(self, *levels: int | None, members: list[str] = LIBRARY) -> None:
        """The library's lamps at these levels, None for off, and its group as the bridge reports it."""
        for lamp, level in zip(LIBRARY, levels, strict=True):
            self.lamp(lamp, level)
        lit = [level for level in levels if level]
        level = {"brightness": round(sum(lit) / len(lit))} if lit else {}
        self.hass.states.async_set(GROUP, "on" if lit else "off", {"entity_id": members, **level})

    def states(self) -> list[str]:
        return [self.hass.states.get(lamp).state for lamp in LIBRARY]

    async def change_library(self, extra: str) -> None:
        """The library's row with more fields, reloaded."""
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        line = "    group: light.library # the bridge's room over these lamps\n"
        rooms.write_text(rooms.read_text(encoding="utf-8").replace(line, line + extra), encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()

    async def hand_off(self) -> None:
        await self.change_library(
            '    hand_off:\n      slot: hand\n      source: wall_dimmer\n      look: "off"\n'
            "      presence: binary_sensor.library_presence\n      clear: 60\n"
        )


class RelativeStepTests(GroupCase):
    """A knob that knows how far it was turned hands the turn as the step's amount: Home Assistant works each level
    out from what the light shows."""

    async def step(self, direction: str, address: str = "library", step: str = "knob", amount: int = 3) -> None:
        await self.command(
            action="step", step=step, direction=direction, amount=amount, address=address, source="wall_dimmer"
        )

    async def test_a_turn_up_and_down_goes_to_the_whole_room_in_one_call(self) -> None:
        self.room(150, 150, 150)
        await self.step("up")
        self.assertEqual(self.calls.take(), [turn_on([GROUP], brightness_step_pct=3)])
        await self.step("down")
        self.assertEqual(self.calls.take(), [turn_on([GROUP], brightness_step_pct=-3)])

    async def test_a_turn_down_in_a_partly_lit_room_reaches_only_its_lit_lamps(self) -> None:
        """A step of the group would give the dark lamps the group's level: a step down goes to the lit ones."""
        self.room(150, None, None)
        await self.step("down")
        self.assertEqual(self.calls.take(), [turn_on(["light.library_ceiling"], brightness_step_pct=-3)])
        self.assertEqual(self.states(), ["on", "off", "off"])
        # The knob's row reaches every lamp on the way up; the quarter's only the lit ones.
        await self.step("up")
        self.assertEqual(self.calls.take(), [turn_on([GROUP], brightness_step_pct=3)])
        self.room(150, None, None)
        await self.step("up", step="quarter")
        self.assertEqual(self.calls.take(), [turn_on(["light.library_ceiling"], brightness_step_pct=3)])

    async def test_a_room_without_a_group_by_name(self) -> None:
        for lamp in STAIRS:
            self.lamp(lamp, 100)
        await self.step("down", address="stairs")
        self.assertEqual(self.calls.take(), [turn_on(STAIRS, brightness_step_pct=-3)])

    async def test_a_group_that_holds_other_lamps_or_does_not_answer(self) -> None:
        self.room(150, 150, 150, members=LIBRARY[:2])
        await self.step("up")
        self.assertEqual(self.calls.take(), [turn_on(LIBRARY, brightness_step_pct=3)])
        self.room(150, 150, 150)
        self.hass.states.async_set(GROUP, "unavailable", {"entity_id": LIBRARY})
        await self.step("up")
        self.assertEqual(self.calls.take(), [turn_on(LIBRARY, brightness_step_pct=3)])

    async def test_a_turn_beside_the_alarm(self) -> None:
        self.room(150, 150, 150)
        await self.call("wish", slot="alarm", look="alarm_red", address="reading_lamp", source="smoke_alarm")
        await self.settle()
        self.calls.take()
        await self.step("down")
        self.assertEqual(
            self.calls.take(), [turn_on(["light.library_ceiling", "light.library_shelf"], brightness_step_pct=-3)]
        )
        self.assertEqual(self.hass.states.get("light.library_reading").attributes["brightness"], 255)

    async def test_a_turn_supersedes_a_pending_restore(self) -> None:
        self.lamp("light.atelier_board", 200)
        dim = await self.call(
            "wish", slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True
        )
        await self.settle()
        await self.call("release", id=dim["id"])
        await self.settle()
        self.assertEqual(self.desk.levels["light.atelier_board"].level, 200)
        self.calls.take()
        await self.step("up", address="board", amount=10)
        self.assertEqual(self.calls.take(), [turn_on(["light.atelier_board"], brightness_step_pct=10)])
        self.assertNotIn("light.atelier_board", self.desk.levels)
        await self.call("wish", slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        await self.settle()
        self.assertEqual(
            self.calls.take(),
            [("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"})],
        )

    async def test_a_turn_down_to_nothing_is_the_engines_off(self) -> None:
        """Home Assistant switches off a light the step leaves without brightness: in a room with a hand_off that
        off is the engine's, as a step's off is, and starts no hold."""
        await self.hand_off()
        self.room(3, None, None)
        await self.step("down")
        self.assertEqual(self.calls.take(), [turn_on(["light.library_ceiling"], brightness_step_pct=-3)])
        self.room(3, 3, 3)
        await self.step("down")
        self.assertEqual(self.calls.take(), [turn_on([GROUP], brightness_step_pct=-3)])
        self.assertEqual(self.states(), ["off", "off", "off"])
        self.assertEqual(self.desk.wishes, {})

    async def test_a_turn_down_that_leaves_light_is_no_off(self) -> None:
        """An app's off right after it is a hand's: the room's hand_off holds it."""
        await self.hand_off()
        self.room(150, 150, 150)
        await self.step("down")
        self.calls.take()
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, "off", {})
        await self.settle()
        self.assertEqual([wish.source for wish in self.desk.wishes.values()], ["wall_dimmer"])

    async def test_a_turn_of_the_group_supersedes_the_restores_of_its_lamps(self) -> None:
        self.room(200, 200, 200)
        dim = await self.call(
            "wish", slot="hand", look="warm_low", address="library", source="wall_dimmer", keep_level=True
        )
        await self.settle()
        await self.call("release", id=dim["id"])
        await self.settle()
        self.assertEqual({lamp: self.desk.levels[lamp].level for lamp in LIBRARY}, dict.fromkeys(LIBRARY, 200))
        self.room(60, 60, 60)
        self.calls.take()
        await self.step("up")
        self.assertEqual(self.calls.take(), [turn_on([GROUP], brightness_step_pct=3)])
        self.assertEqual([lamp for lamp in LIBRARY if lamp in self.desk.levels], [])

    async def test_a_turn_of_a_room_in_shadow_is_recorded(self) -> None:
        await self.change_library("    shadow: true\n")
        self.room(150, 150, 150)
        await self.step("up")
        self.assertEqual(self.calls.take(), [])
        record = (await self.call("record", room="library"))["record"]
        self.assertEqual(
            [entry["calls"] for entry in record if entry["kind"] == "shadow"], [["light.turn_on light.library"]]
        )

    async def test_an_amount_out_of_range(self) -> None:
        self.room(150, 150, 150)
        for amount in (0, 101):
            with self.subTest(amount), self.assertRaises(probatio.Invalid):
                await self.step("up", amount=amount)
        self.assertEqual(self.calls.take(), [])


class GroupToggleTests(GroupCase):
    """A toggle that reaches the whole room is Home Assistant's toggle of its group."""

    async def toggle(self) -> None:
        await self.command(action="toggle", address="library", source="wall_dimmer")

    async def test_a_toggle_of_the_whole_room(self) -> None:
        self.room(None, 80, None)
        await self.toggle()
        self.assertEqual(self.calls.take(), [toggle([GROUP])])
        self.assertEqual(self.states(), ["off", "off", "off"])
        await self.toggle()
        self.assertEqual(self.calls.take(), [toggle([GROUP])])
        self.assertEqual(self.states(), ["on", "on", "on"])

    async def test_a_toggle_beside_the_alarm_goes_by_name(self) -> None:
        self.room(None, None, None)
        await self.call("wish", slot="alarm", look="alarm_red", address="reading_lamp", source="smoke_alarm")
        await self.settle()
        self.calls.take()
        await self.toggle()
        self.assertEqual(self.calls.take(), [turn_on(["light.library_ceiling", "light.library_shelf"])])

    async def test_a_toggle_where_the_group_does_not_answer(self) -> None:
        self.room(None, 80, None)
        self.hass.states.async_set(GROUP, "unavailable", {"entity_id": LIBRARY})
        await self.toggle()
        self.assertEqual(self.calls.take(), [turn_off(["light.library_reading"])])

    async def test_a_toggle_off_is_the_engines_off(self) -> None:
        await self.hand_off()
        self.room(150, 80, None)
        await self.toggle()
        self.assertEqual(self.calls.take(), [toggle([GROUP])])
        self.assertEqual(self.states(), ["off", "off", "off"])
        self.assertEqual(self.desk.wishes, {})
