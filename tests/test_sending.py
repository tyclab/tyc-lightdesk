"""Sending: one queue per target, the answer read per send, a look that is gone, a lamp that comes back.

The example home's targets: the library's lamps, the atelier's bench and the scenes on one bridge; the atelier's
board and its preset select on a board of their own; the stairs on a Zigbee network.
"""

from __future__ import annotations

import asyncio

from homeassistant.const import ATTR_RESTORED, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.helpers import entity_registry as er

from custom_components.tyc_lightdesk import DATA
from custom_components.tyc_lightdesk import engine as engine_module
from custom_components.tyc_lightdesk import send as send_module
from harness import DOMAIN, EngineCase, put_home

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

    async def more(self, text: str) -> None:
        """More tables, reloaded."""
        (self.config_dir / "lightdesk" / "more.yaml").write_text(text, encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()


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

    async def test_a_send_to_two_targets_waits_for_both(self) -> None:
        """An action look over the library's shelf and the board goes out on the bridge and the board together: it
        waits while the bridge sends to the reading lamp."""
        await self.more(
            "looks:\n  show_wave:\n    lamps: show_area\n    actions:\n      - action: rest_command.atelier_board\n"
            "        data: {body: on}\n"
        )
        entered, go = self.calls.hold("light", "turn_on", "light.library_reading")
        await self.wish(False, slot="rule", look="warm_low", address="reading_lamp", source="dusk_rule")
        async with asyncio.timeout(2):
            await entered.wait()
        await self.wish(False, slot="rule", look="show_wave", address="show_area", source="stairs_motion")
        await asyncio.sleep(0.05)
        self.assertEqual([call[0] for call in self.calls.made], ["light"])
        go.set()
        await self.settle()
        self.assertEqual([call[0] for call in self.calls.take()], ["light", "rest_command"])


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

    async def test_a_first_refusal_is_tried_again_without_another_decision(self) -> None:
        """N16: a look refused once goes out again after the retry's base wait, though nothing else is decided."""
        original = engine_module.RETRY_BASE
        engine_module.RETRY_BASE = 0.05
        self.addCleanup(setattr, engine_module, "RETRY_BASE", original)
        self.calls.refuse("select", "select_option")
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertNotIn("light.atelier_board", self.desk.shown)

        await asyncio.sleep(0.2)
        await self.settle()
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertEqual(self.desk.shown["light.atelier_board"], self.desk.winner("light.atelier_board").id)

    async def test_action_calls_stop_at_the_first_refusal(self) -> None:
        await self.more(
            "looks:\n  twice:\n    lamps: board\n    actions:\n      - action: rest_command.atelier_board\n"
            "        data: {body: one}\n      - action: rest_command.atelier_board\n        data: {body: two}\n"
        )
        self.calls.refuse("rest_command", "atelier_board")
        await self.wish(slot="rule", look="twice", address="board", source="dusk_rule")
        self.assertEqual(self.calls.take(), [("rest_command", "atelier_board", {"body": "one"})])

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

    async def test_an_action_call_that_cannot_be_worked_out_now(self) -> None:
        await self.more(
            "looks:\n  stairs_level:\n    lamps: stairs\n    actions:\n      - action: rest_command.atelier_board\n"
            "        data: {body: \"{{ states('sensor.stairs_level') | float }}\"}\n"
        )
        self.hass.states.async_set("sensor.stairs_level", STATE_UNAVAILABLE)
        await self.wish(slot="rule", look="stairs_level", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), [])
        record = self.desk.sent[" ".join(sorted({self.target(lamp) for lamp in STAIRS}))]
        self.assertEqual((record.answer, record.calls), ("refused", ()))
        self.assertIn("look stairs_level: ValueError: Template error: float got invalid input", record.why)
        self.assertNotIn("light.stairs_upper", self.desk.shown)

    async def test_values_recalled_past_a_lamp_that_refuses(self) -> None:
        self.calls.refuse("light", "turn_on")
        await self.call("command", action="recall", look="warm_low", address="stairs", source="wall_dimmer")
        await self.settle()
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.assertEqual(self.hass.states.get("light.stairs_lower").attributes["brightness"], 60)
        self.assertEqual(self.desk.sent[self.target("light.stairs_upper")].answer, "refused")

    async def test_a_step_past_a_lamp_that_refuses(self) -> None:
        self.hass.states.async_set("light.stairs_upper", "on", {"brightness": 200})
        self.hass.states.async_set("light.stairs_lower", "on", {"brightness": 100})
        self.calls.refuse("light", "turn_on")
        await self.call(
            "command", action="step", step="quarter", direction="down", address="stairs", source="wall_dimmer"
        )
        await self.settle()
        self.assertEqual(len(self.calls.take()), 2)
        self.assertLess(self.hass.states.get("light.stairs_lower").attributes["brightness"], 100)

    async def test_a_recall_of_a_look_that_is_gone_or_cannot_be_reached(self) -> None:
        self.hass.states.async_remove("scene.library_dusk")
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            await self.call("command", action="recall", look="library_dusk", address="library", source="dusk_rule")
            await self.settle()
        self.assertIn("dropped: look library_dusk is gone: scene.library_dusk is gone", logs.output[-1])
        self.hass.states.async_set("select.atelier_board_preset", STATE_UNAVAILABLE)
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            await self.call("command", action="recall", look="atelier_tide", address="board", source="dusk_rule")
            await self.settle()
        self.assertIn("dropped: Home Assistant cannot reach select.atelier_board_preset", logs.output[-1])
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE)
        await self.call("command", action="recall", look="off", address="stairs", source="wall_dimmer")
        await self.call("command", action="toggle", address="stairs", source="wall_dimmer")
        await self.settle()
        self.assertEqual(
            self.calls.take(),
            [*off(["light.stairs_upper"]), ("light", "turn_on", {"entity_id": ["light.stairs_upper"]})],
        )

    async def test_a_signal_that_is_refused(self) -> None:
        self.hass.states.async_set("light.library_reading", "on", {"brightness": 150})
        self.calls.refuse("light", "turn_on")
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            await self.call(
                "command", action="signal", address="reading_lamp", source="wall_dimmer", blinks=2, period=0.1
            )
            await self.settle()
        self.assertEqual(len(self.calls.take()), 1)
        self.assertIn("stopped: refused", logs.output[-1])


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

    async def test_a_scene_that_comes_back(self) -> None:
        state = self.hass.states.get("scene.library_dusk")
        self.hass.states.async_remove("scene.library_dusk")
        dusk = await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])
        self.hass.states.async_set("scene.library_dusk", state.state, state.attributes)
        await self.settle()
        self.assertEqual(
            self.calls.take(), [("hue", "activate_scene", {"entity_id": "scene.library_dusk", "dynamic": True})]
        )
        self.assertNotIn(dusk, self.desk.gone)

    async def test_a_preset_whose_option_is_gone(self) -> None:
        self.hass.states.async_set("select.atelier_board_preset", "Wave", {"options": ["Wave"]})
        tide = await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.desk.gone, {tide: "option Tide of select.atelier_board_preset is gone"})
        self.hass.states.async_set("select.atelier_board_preset", "Wave", {"options": ["Wave", "Tide"]})
        await self.settle()
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertEqual(self.desk.gone, {})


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

    async def test_a_whole_look_with_a_lamp_away_goes_once(self) -> None:
        self.hass.states.async_set("light.library_shelf", STATE_UNAVAILABLE)
        await self.wish(slot="rule", look="library_bright", address="library", source="dusk_rule")
        self.assertEqual(len(self.calls.take()), 1)
        stairs = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await self.call("release", id=stairs)
        await self.settle()
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.hass.states.async_set("light.library_shelf", "off")
        await self.settle()
        self.assertEqual(
            self.calls.take(), [("scene", "turn_on", {"entity_id": "scene.library_bright", "transition": 2.0})]
        )

    async def test_a_whole_look_that_may_not_go_again_with_a_lamp_away(self) -> None:
        await self.more(
            "looks:\n  stairs_once:\n    lamps: stairs\n    again: false\n    actions:\n"
            "      - action: rest_command.atelier_board\n        data: {body: on}\n"
        )
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE)
        await self.wish(slot="rule", look="stairs_once", address="stairs", source="stairs_motion")
        self.assertEqual(len(self.calls.take()), 1)
        await self.wish(slot="rule", look="warm_low", address="reading_lamp", source="dusk_rule")
        self.hass.states.async_set("light.stairs_lower", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), on(["light.library_reading"], WARM_LOW))

    async def test_a_lamp_back_while_its_scene_is_on_the_way(self) -> None:
        self.hass.states.async_set("light.library_shelf", STATE_UNAVAILABLE)
        entered, go = self.calls.hold("hue", "activate_scene")
        await self.wish(False, slot="rule", look="library_dusk", address="library", source="dusk_rule")
        async with asyncio.timeout(2):
            await entered.wait()
        self.hass.states.async_set("light.library_shelf", "off")
        await asyncio.sleep(0.01)
        go.set()
        await self.settle()
        self.assertEqual(len(self.calls.take()), 2)
        self.assertEqual(self.desk.shown["light.library_shelf"], self.desk.winner("light.library_shelf").id)

    async def test_a_wish_while_a_lamps_integration_starts(self) -> None:
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE, {ATTR_RESTORED: True})
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), on(["light.stairs_upper"], WARM_LOW))
        self.hass.states.async_set("light.stairs_lower", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), on(["light.stairs_lower"], WARM_LOW))

    async def test_a_preset_whose_select_comes_back_after_its_lamp(self) -> None:
        self.hass.states.async_set("light.atelier_board", STATE_UNAVAILABLE)
        select = self.hass.states.get("select.atelier_board_preset")
        self.hass.states.async_set("select.atelier_board_preset", STATE_UNAVAILABLE)
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.hass.states.async_set("light.atelier_board", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        self.hass.states.async_set("select.atelier_board_preset", select.state, select.attributes)
        await self.settle()
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_a_lamp_back_through_unknown(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.calls.take()
        for state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self.hass.states.async_set("light.stairs_lower", state)
            await self.settle()
        self.assertEqual(self.calls.take(), [])
        self.hass.states.async_set("light.stairs_lower", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), on(["light.stairs_lower"], WARM_LOW))

    async def test_a_lamp_away_at_the_start_comes_back(self) -> None:
        """The stairs' lower lamp lost its power while Home Assistant was down: it gets its look when it is back."""
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await self.kill_and_start()
        await self.add_targets()
        self.lamps("on", **WARM_LOW)
        self.looks()
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE)
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.calls.take(), [])
        self.hass.states.async_set("light.stairs_lower", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), on(["light.stairs_lower"], WARM_LOW))

    async def test_a_lamp_away_across_a_reload(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.calls.take()
        for state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self.hass.states.async_set("light.stairs_lower", state)
            await self.settle()
        await self.desk.async_reload()
        self.hass.states.async_set("light.stairs_lower", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), on(["light.stairs_lower"], WARM_LOW))

    async def test_a_lamp_back_in_a_dark_room_says_nothing(self) -> None:
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE)
        await self.settle()
        with self.assertNoLogs("custom_components.tyc_lightdesk", "INFO"):
            self.hass.states.async_set("light.stairs_lower", "off")
            await self.settle()

    async def test_a_reboot_behind_a_reload(self) -> None:
        uptime = "sensor.atelier_board_uptime"
        self.hass.states.async_set(uptime, "100")
        await self.desk.async_reload()
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.calls.take()
        self.hass.states.async_set(uptime, STATE_UNAVAILABLE)
        await self.desk.async_reload()
        self.hass.states.async_set(uptime, "3")
        await self.settle()
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_an_uptime_that_reads_no_finite_number(self) -> None:
        uptime = "sensor.atelier_board_uptime"
        self.hass.states.async_set(uptime, "100")
        await self.desk.async_reload()
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.calls.take()
        for reading in ("nan", "3"):
            self.hass.states.async_set(uptime, reading)
            await self.settle()
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_a_reload_before_the_start_watches_nothing(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await self.kill_and_start()
        await self.add_targets()
        self.lamps("on", **WARM_LOW)
        self.looks()
        self.assertTrue(await self.setup_engine())
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        self.hass.states.async_set("light.stairs_lower", STATE_UNAVAILABLE)
        self.hass.states.async_set("light.stairs_lower", "on", WARM_LOW)
        await self.start()
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_a_kept_level_after_a_look_on_another_target(self) -> None:
        """The scene of a rule (made in Home Assistant, no bridge's) goes out on its own queue and slowly: the dim's
        kept levels wait for it."""
        er.async_get(self.hass).async_remove("scene.library_bright")
        self.lamps("on", brightness=180)
        await self.wish(slot="rule", look="library_bright", address="library", source="dusk_rule")
        dim = await self.wish(slot="hand", look="warm_low", address="library", source="wall_dimmer", keep_level=True)
        self.calls.take()
        self.calls.slow["scene.library_bright"] = 0.05
        await self.call("release", id=dim)
        await self.settle()
        made = self.calls.take()
        self.assertEqual(made[0][:2], ("scene", "turn_on"))
        self.assertEqual(made[1:], [("light", "turn_on", {"entity_id": [lamp], "brightness": 180}) for lamp in LIBRARY])

    async def test_a_kept_level_for_a_lamp_that_left_the_tables(self) -> None:
        self.hass.states.async_set("light.atelier_board", "on", {"brightness": 200})
        dim = await self.wish(slot="hand", look="warm_low", address="board", source="wall_dimmer", keep_level=True)
        self.calls.take()
        entered, go = self.calls.hold("select", "select_option")
        await self.call("command", action="recall", look="atelier_tide", address="board", source="wall_dimmer")
        async with asyncio.timeout(2):
            await entered.wait()
        await self.call("release", id=dim)
        folder = self.config_dir / "lightdesk"
        (folder / "rooms.yaml").write_text(
            "rooms:\n  library:\n    lamps: [light.library_ceiling, light.library_reading, light.library_shelf]\n"
            "  atelier:\n    lamps: [light.atelier_bench]\n"
            "  stairs:\n    lamps: [light.stairs_upper, light.stairs_lower]\n"
            "sets:\n  reading_lamp: [light.library_reading]\n",
            encoding="utf-8",
        )
        (folder / "looks.yaml").write_text(
            "looks:\n  warm_low:\n    values: {state: on, brightness: 60, color_temp_kelvin: 2400}\n"
            '  "off":\n    values: {state: off}\n',
            encoding="utf-8",
        )
        (folder / "uptimes.yaml").unlink()
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        go.set()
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

    async def test_a_static_hue_scene_with_dynamic_false(self) -> None:
        await self.more(
            "looks:\n  library_still:\n    lamps: library\n    scene: scene.library_bright\n"
            "    dynamic: false\n    transition: 1.5\n"
        )
        await self.wish(slot="rule", look="library_still", address="library", source="dusk_rule")
        self.assertEqual(
            self.calls.take(),
            [
                (
                    "hue",
                    "activate_scene",
                    {"entity_id": "scene.library_bright", "dynamic": False, "transition": 1.5},
                )
            ],
        )

    async def test_an_action_look_whose_scene_is_missing_then_comes_back(self) -> None:
        await self.more(
            "looks:\n  library_action_scene:\n    lamps: library\n    actions:\n"
            "      - action: hue.activate_scene\n        target: {entity_id: scene.library_dusk}\n"
            "        data: {dynamic: false}\n"
        )
        state = self.hass.states.get("scene.library_dusk")
        self.hass.states.async_remove("scene.library_dusk")
        wish_id = await self.wish(slot="rule", look="library_action_scene", address="library", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.desk.gone, {wish_id: "scene.library_dusk is gone"})
        self.hass.states.async_set("scene.library_dusk", state.state, state.attributes)
        await self.settle()
        self.assertEqual(
            self.calls.take(),
            [("hue", "activate_scene", {"entity_id": ["scene.library_dusk"], "dynamic": False})],
        )
        self.assertNotIn(wish_id, self.desk.gone)

    async def test_repeated_refusals_back_off_across_unrelated_decisions_until_target_changes(self) -> None:
        self.calls.refuse("select", "select_option", times=10)
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        # One immediate retry is allowed on the next decision, then backoff stops unrelated decisions from hammering.
        s1 = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), [TIDE, TIDE, *on(STAIRS, WARM_LOW)])
        await self.call("release", id=s1)
        await self.settle()
        await self.wish(slot="rule", look="off", address="stairs", source="stairs_motion")
        await self.wish(slot="hand", look="warm_low", address="reading_lamp", source="wall_dimmer")
        self.assertEqual(
            self.calls.take(),
            [*off(STAIRS), *on(["light.library_reading"], WARM_LOW)],
        )
        # When the preset select updates and stops refusing, backoff clears immediately and sends TIDE.
        self.calls.refuse("select", "select_option", times=0)
        self.hass.states.async_set("select.atelier_board_preset", "Wave", {"options": ["Wave", "Tide"]})
        await self.settle()
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_an_older_in_flight_send_does_not_overwrite_shown_of_a_newer_once_winner(self) -> None:
        """B3: a slow HA scene on its own target finishes after a newer again: false look already ran on the lamp's
        bridge: shown keeps the newer winner."""
        er.async_get(self.hass).async_remove("scene.library_bright")
        await self.more(
            "looks:\n  reading_once:\n    lamps: reading_lamp\n    again: false\n"
            "    values: {state: on, brightness: 90, color_temp_kelvin: 2500}\n"
        )
        entered, go = self.calls.hold("scene", "turn_on", "scene.library_bright")
        await self.wish(False, slot="rule", look="library_bright", address="library", source="dusk_rule")
        async with asyncio.timeout(2):
            await entered.wait()
        newer = await self.wish(slot="hand", look="reading_once", address="reading_lamp", source="wall_dimmer")
        self.assertEqual(self.desk.shown["light.library_reading"], newer)
        go.set()
        await self.settle()
        self.assertEqual(self.desk.shown["light.library_reading"], newer)

    async def test_f6_f10_n15_backoff_reboot_generation_and_non_hue_dynamic_scene(self) -> None:
        """F6: routine bulb report on the same bridge does not reset backoff.
        F10: reboot during an in-flight look bumps shown_gen so the rebooted board gets a re-send.
        N15: dynamic flag on a non-Hue scene falls back to scene.turn_on."""
        # F6: scene on Library bridge refuses twice (entering backoff); a routine on->on report on a Library bulb
        # does NOT reset backoff or re-trigger the refused scene.
        self.calls.refuse("scene", "turn_on", times=10)
        await self.wish(slot="rule", look="library_bright", address="library", source="dusk_rule")
        s1 = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(
            [c[:2] for c in self.calls.take() if c[:2] == ("scene", "turn_on")],
            [("scene", "turn_on"), ("scene", "turn_on")],
        )
        self.hass.states.async_set("light.library_ceiling", "on", {"brightness": 100})
        await self.hass.services.async_call(DOMAIN, "release", {"id": s1}, blocking=True)
        await self.settle()
        self.assertEqual([c[:2] for c in self.calls.take() if c[:2] == ("scene", "turn_on")], [])
        self.calls.refuse("scene", "turn_on", times=0)

        # F10: board reboots while select.select_option is in flight -> re-sends once in-flight send finishes!
        self.hass.states.async_set("sensor.atelier_board_uptime", "100")
        await self.desk.async_reload()
        entered, go = self.calls.hold("select", "select_option", "select.atelier_board_preset")
        await self.wish(False, slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        async with asyncio.timeout(2):
            await entered.wait()
        self.hass.states.async_set("sensor.atelier_board_uptime", "2")
        go.set()
        await self.settle()
        self.assertEqual([c for c in self.calls.take() if c == TIDE], [TIDE, TIDE])

        # N15: non-Hue scene with dynamic: false uses scene.turn_on instead of hue.activate_scene.
        registry = er.async_get(self.hass)
        registry.async_get_or_create("scene", "homeassistant", "ha_still", suggested_object_id="ha_still")
        self.hass.states.async_set("scene.ha_still", "unknown")
        await self.more(
            "looks:\n  stairs_ha_still:\n    lamps: stairs\n    scene: scene.ha_still\n    dynamic: false\n"
        )
        self.calls.take()
        await self.wish(slot="hand", look="stairs_ha_still", address="stairs", source="wall_dimmer")
        self.assertEqual(self.calls.take(), [("scene", "turn_on", {"entity_id": "scene.ha_still"})])
