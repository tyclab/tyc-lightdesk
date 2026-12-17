"""Sending: one queue per target, the answer read per send, a look that is gone, a lamp that comes back.

The example home's targets: the library's lamps, the atelier's bench and the scenes on one bridge; the atelier's
board and its preset select on a board of their own; the stairs on a Zigbee network.
"""

from __future__ import annotations

import asyncio

from homeassistant.const import ATTR_RESTORED, STATE_UNAVAILABLE

from custom_components.tyc_lightdesk import DATA
from custom_components.tyc_lightdesk import send as send_module
from harness import EngineCase, put_home

STAIRS = ["light.stairs_upper", "light.stairs_lower"]
LIBRARY = ["light.library_ceiling", "light.library_reading", "light.library_shelf"]
WARM_LOW = {"brightness": 60, "color_temp_kelvin": 2400}
ALARM_RED = {"brightness": 255, "rgb_color": (255, 0, 0)}
TIDE = ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"})


def on(lamps: list[str], values: dict) -> list[tuple[str, str, dict]]:
    return [("light", "turn_on", {"entity_id": [lamp], **values}) for lamp in lamps]


def off(lamps: list[str]) -> list[tuple[str, str, dict]]:
    return [("light", "turn_off", {"entity_id": [lamp]}) for lamp in lamps]


def lamp_of(call: tuple[str, str, dict]) -> str:
    return call[2]["entity_id"][0]


class SendCase(EngineCase):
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

    async def wish(self, settle: bool = True, /, **data) -> str:
        answer = await self.call("wish", **data)
        if settle:
            await self.settle()
        return answer["id"]


class TargetTests(SendCase):
    async def test_a_silent_board_and_an_off_on_another_target(self) -> None:
        entered, release = self.calls.hold("select", "select_option")
        await self.wish(False, slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        await entered.wait()
        await self.wish(False, slot="rule", look="off", address="stairs", source="stairs_motion")
        await asyncio.sleep(0.05)
        self.assertEqual(self.calls.take(), [TIDE, *off(STAIRS)])
        release.set()
        await self.settle()
        self.assertEqual(self.desk.sent[self.target("light.atelier_board")].answer, "sent")

    async def test_another_rooms_wish_during_a_signal(self) -> None:
        """A signal blinks on its own target's queue; the stairs, on another target, do not wait for it."""
        self.hass.states.async_set("light.library_reading", "on", {"brightness": 150})
        await self.call("command", action="signal", address="reading_lamp", source="wall_dimmer", blinks=3, period=0.4)
        await asyncio.sleep(0.05)
        await self.wish(False, slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await asyncio.sleep(0.1)
        made = self.calls.take()
        self.assertEqual([call for call in made if lamp_of(call) in STAIRS], on(STAIRS, WARM_LOW))
        self.assertLess(len(made), 2 + 6)  # the signal has not ended: six calls of its blinks
        await asyncio.sleep(1.2)
        self.assertEqual(len(self.calls.take()) + len(made), 2 + 6)

    async def test_a_board_that_gives_no_answer(self) -> None:
        """A call past the time limit counts as no answer; the board's next send goes out."""
        self.calls.hold("select", "select_option")
        original = send_module.LIMIT
        send_module.LIMIT = 0.1
        self.addCleanup(setattr, send_module, "LIMIT", original)
        await self.wish(False, slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        await asyncio.sleep(0.2)
        await self.settle()
        board = self.target("light.atelier_board")
        self.assertEqual(self.desk.sent[board].answer, "no answer")
        self.assertNotIn("light.atelier_board", self.desk.shown)
        await self.wish(slot="hand", look="alarm_red", address="board", source="wall_dimmer")
        self.assertEqual(self.desk.sent[board].answer, "sent")

    async def test_a_hands_command_behind_a_beat(self) -> None:
        """Spike S7: a command leaves within half a second while a beat's sends wait on its bridge.

        Each call to the bridge takes a fifth of a second here; a beat of four lamps keeps it busy for 0.8 s.
        """
        for lamp in (*LIBRARY, "light.atelier_bench"):
            self.calls.slow[lamp] = 0.2
        await self.wish(False, slot="rule", look="warm_low", address="library", source="dusk_rule")
        await self.wish(False, slot="rule", look="warm_low", address="atelier", source="stairs_motion")
        await asyncio.sleep(0.05)
        handed_in = asyncio.get_running_loop().time()
        await self.call("command", action="toggle", address="reading_lamp", source="wall_dimmer")
        await self.settle()
        made = list(zip(self.calls.take(), self.calls.at, strict=True))
        toggle = [at for (_, action, data), at in made if action == "turn_off" or data.keys() == {"entity_id"}]
        self.assertEqual(len(toggle), 1)
        self.assertLess(toggle[0] - handed_in, 0.5)

    async def test_a_stream_takes_a_lamp_inside_a_beat(self) -> None:
        entered, release = self.calls.hold("light", "turn_on", "light.library_ceiling")
        await self.wish(False, slot="rule", look="warm_low", address="library", source="dusk_rule")
        await entered.wait()
        await self.wish(False, slot="stream", look="alarm_red", address="show_area", source="show_player")
        release.set()
        await self.settle()
        made = self.calls.take()
        self.assertEqual(made[0], *on(["light.library_ceiling"], WARM_LOW))
        self.assertEqual(
            sorted(made[1:], key=lamp_of),
            sorted(
                [
                    *on(["light.library_reading"], WARM_LOW),
                    *on(["light.library_shelf", "light.atelier_board"], ALARM_RED),
                ],
                key=lamp_of,
            ),
        )


class AnswerTests(SendCase):
    async def test_a_refused_send(self) -> None:
        self.calls.refuse("select", "select_option")
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        record = self.desk.sent[self.target("light.atelier_board")]
        self.assertEqual(
            (record.answer, record.calls), ("refused", ("select.select_option select.atelier_board_preset",))
        )
        self.assertIn("the device refused the call", record.why)
        self.assertNotIn("light.atelier_board", self.desk.shown)
        # Not counted as sent: the board gets the look at the next decision.
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), [TIDE, TIDE, *on(STAIRS, WARM_LOW)])
        self.assertEqual(self.desk.shown["light.atelier_board"], self.desk.winner("light.atelier_board").id)

    async def test_an_answer_of_400_is_a_refusal(self) -> None:
        self.calls.responses[("rest_command", "atelier_board")] = {"status": 400, "content": "no"}
        await self.wish(slot="rule", look="atelier_wave", address="board", source="dusk_rule")
        record = self.desk.sent[self.target("light.atelier_board")]
        self.assertEqual((record.answer, record.why), ("refused", "rest_command.atelier_board: status 400"))
        self.assertNotIn("light.atelier_board", self.desk.shown)

    async def test_action_calls_are_worked_out_at_each_send(self) -> None:
        self.hass.states.async_set("input_number.atelier_level", "40")
        await self.call("command", action="recall", look="atelier_wave", address="board", source="dusk_rule")
        await self.settle()
        self.hass.states.async_set("input_number.atelier_level", "90")
        await self.call("command", action="recall", look="atelier_wave", address="board", source="dusk_rule")
        await self.settle()
        bodies = [data["body"] for _, _, data in self.calls.take()]
        self.assertEqual([body[:23] for body in bodies], ['{"on": true, "bri": 40,', '{"on": true, "bri": 90,'])


class LookTests(SendCase):
    async def test_a_dynamic_scene(self) -> None:
        await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        self.assertEqual(
            self.calls.take(), [("hue", "activate_scene", {"entity_id": "scene.library_dusk", "dynamic": True})]
        )
        await self.wish(slot="rule", look="library_bright", address="library", source="dusk_rule")
        self.assertEqual(
            self.calls.take(), [("scene", "turn_on", {"entity_id": "scene.library_bright", "transition": 2.0})]
        )

    async def test_values_go_lamp_by_lamp(self) -> None:
        """Each lamp's answer is read: a recall of values to the stairs is a call per lamp."""
        await self.call("command", action="recall", look="warm_low", address="stairs", source="wall_dimmer")
        await self.settle()
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))

    async def test_a_scene_was_deleted(self) -> None:
        self.hass.states.async_remove("scene.library_dusk")
        with self.assertLogs("custom_components.tyc_lightdesk", "WARNING") as logs:
            dusk = await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
            await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.assertEqual(self.desk.gone, {dusk: "scene.library_dusk is gone"})
        self.assertIn(
            "Look library_dusk of dusk_rule is gone, nothing is sent: scene.library_dusk is gone", logs.output[0]
        )
        self.assertNotIn("light.library_ceiling", self.desk.shown)

    async def test_a_preset_whose_option_is_gone(self) -> None:
        self.hass.states.async_set("select.atelier_board_preset", "Wave", {"options": ["Wave"]})
        tide = await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.desk.gone, {tide: "option Tide of select.atelier_board_preset is gone"})


class ReturnTests(SendCase):
    async def test_a_lamp_comes_back_in_a_lit_room(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await self.call(
            "command", action="step", step="quarter", direction="down", address="stairs", source="wall_dimmer"
        )
        await self.settle()
        self.calls.take()
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE)
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        self.hass.states.async_set("light.stairs_lower", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), on(["light.stairs_lower"], WARM_LOW))

    async def test_a_lamp_unavailable_at_the_send(self) -> None:
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE)
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), on(["light.stairs_upper"], WARM_LOW))
        self.assertNotIn("light.stairs_lower", self.desk.shown)
        self.hass.states.async_set("light.stairs_lower", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), on(["light.stairs_lower"], WARM_LOW))

    async def test_a_lamp_in_a_dark_room_stays_as_it_comes(self) -> None:
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE)
        await self.settle()
        self.hass.states.async_set("light.stairs_lower", "on", {"brightness": 255})
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_a_state_restored_while_its_integration_starts_is_no_return(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.calls.take()
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE, {ATTR_RESTORED: True})
        await self.settle()
        self.hass.states.async_set("light.stairs_lower", "on", WARM_LOW)
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_a_lamp_that_reboots(self) -> None:
        """The board's uptime falls: it rebooted while Home Assistant kept it available."""
        uptime = "sensor.atelier_board_uptime"
        self.hass.states.async_set(uptime, "100")
        await self.desk.async_reload()
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.calls.take()
        for reading in ("105", STATE_UNAVAILABLE, "110"):
            self.hass.states.async_set(uptime, reading)
            await self.settle()
        self.assertEqual(self.calls.take(), [])
        self.hass.states.async_set(uptime, STATE_UNAVAILABLE)
        await self.settle()
        self.hass.states.async_set(uptime, "3")
        await self.settle()
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_a_look_that_may_not_go_again(self) -> None:
        await self.wish(slot="rule", look="atelier_wave", address="board", source="dusk_rule")
        self.calls.take()
        self.hass.states.async_set("light.atelier_board", STATE_UNAVAILABLE)
        await self.settle()
        self.hass.states.async_set("light.atelier_board", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [])
