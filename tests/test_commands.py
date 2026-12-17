"""Commands: step, toggle, recall and signal, checked when they leave the queue and sent once; the kept level."""

from __future__ import annotations

import asyncio

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.tyc_lightdesk import DATA
from harness import DOMAIN, EngineCase, put_home

TECHNOLOGY = {
    "light.library_ceiling": "hue",
    "light.library_reading": "hue",
    "light.library_shelf": "hue",
    "light.atelier_board": "wled",
    "light.atelier_bench": "hue",
    "light.stairs_upper": "zha",
    "light.stairs_lower": "zha",
}


def turn_on(lamps: list[str], **values) -> tuple[str, str, dict]:
    return ("light", "turn_on", {"entity_id": lamps, **values})


def turn_off(lamps: list[str]) -> tuple[str, str, dict]:
    return ("light", "turn_off", {"entity_id": lamps})


class CommandCase(EngineCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        put_home(self.config_dir / "lightdesk")
        registry = er.async_get(self.hass)
        for lamp, platform in TECHNOLOGY.items():
            registry.async_get_or_create("light", platform, lamp, suggested_object_id=lamp.split(".")[1])
        self.lamps("off")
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

    async def command(self, settle: bool = True, /, **data) -> str:
        answer = await self.call("command", **data)
        if settle:
            await self.settle()
        return answer["result"]


class StepTests(CommandCase):
    async def test_a_step_to_a_room_that_went_off(self) -> None:
        for lamp in ("light.library_ceiling", "light.library_reading", "light.library_shelf"):
            self.lamp(lamp, 150)
        entered, release = self.calls.hold("light", "turn_on")
        await self.call("wish", slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await entered.wait()
        self.assertEqual(
            await self.command(
                False, action="step", step="quarter", direction="down", address="library", source="wall_dimmer"
            ),
            "queued",
        )
        self.lamps("off")
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            release.set()
            await self.settle()
        self.assertEqual(len(self.calls.take()), 1)
        self.assertIn("step for library from wall_dimmer dropped: no lamp of library is lit", logs.output[-1])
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
        entered, release = self.calls.hold("light", "turn_on")
        await self.call("wish", slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await entered.wait()
        await self.command(
            False,
            action="step",
            step="quarter",
            direction="down",
            address="library",
            source="wall_dimmer",
            limit=0.05,
        )
        await asyncio.sleep(0.1)
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            release.set()
            await self.settle()
        self.assertEqual(len(self.calls.take()), 1)
        self.assertIn("dropped: its time limit passed", logs.output[-1])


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
        await self.release(dim)
        self.assertEqual(self.calls.take(), [turn_on(["light.atelier_board"], brightness=200)])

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

    async def test_the_kept_level_survives_a_restart(self) -> None:
        self.lamp("light.atelier_board", 200)
        dim = await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True)
        await self.kill_and_start()
        self.lamp("light.atelier_board", 60)
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.calls.take(), [])
        await self.release(dim)
        self.assertEqual(self.calls.take(), [turn_on(["light.atelier_board"], brightness=200)])
