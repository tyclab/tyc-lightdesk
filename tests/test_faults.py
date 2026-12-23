"""What a call leaves that is refused, late or cut by a kill: the level kept before it, its retries, the turns and the
order of what waits behind it, a reboot whose reports come in either order, and the pictures of darkened lamps."""

from __future__ import annotations

import asyncio
import json

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError
from test_streams import DUSK, STAIRS, TIDE, WARM_LOW, StreamCase, on
from test_wled_levels import BOARD, UPTIME, WLEDLevelCase

from custom_components.tyc_lightdesk import engine as engine_module
from custom_components.tyc_lightdesk import send as send_module
from harness import DOMAIN

LIBRARY = ["light.library_ceiling", "light.library_reading", "light.library_shelf"]
CEILING, READING, SHELF = LIBRARY
MORE = """\
looks:
  party_board:
    lamps: board
    again: false
    actions:
      - action: light.turn_on
        target: {entity_id: light.atelier_board}
        data: {brightness: 255}
      - action: rest_command.atelier_board
        data: {body: '{"on": true, "bri": 255}'}
  show_wave:
    lamps: show_area
    actions:
      - action: rest_command.atelier_board
        data: {body: wave}
  library_pair:
    lamps: library
    actions:
      - action: scene.turn_on
        target: {entity_id: scene.library_bright}
      - action: rest_command.atelier_board
        data: {body: pair}
  stairs_once:
    lamps: stairs
    again: false
    values: {state: on, brightness: 60, color_temp_kelvin: 2400}
"""


class Faults:
    """Beside an `EngineCase`: more looks, short waits, and light calls whose answers go wrong."""

    async def more_looks(self) -> None:
        (self.config_dir / "lightdesk" / "faults.yaml").write_text(MORE, encoding="utf-8")
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)
        await self.settle()

    def short(self, module, **values: float) -> None:
        for name, value in values.items():
            self.addCleanup(setattr, module, name, getattr(module, name))
            setattr(module, name, value)

    def light_on(self, entity_id: str, *, late: float = 0, refuse: bool = False, times: int = 1) -> None:
        """The next `light.turn_on` calls for a light take effect, and answer late or with a refusal."""
        real = self.calls.handle
        left = [times]

        async def turn_on(call):
            if entity_id not in call.data["entity_id"] or not left[0]:
                return await real(call)
            left[0] -= 1
            self.calls.made.append(("light", "turn_on", dict(call.data)))
            self.calls.report(entity_id, "turn_on", dict(call.data))
            if refuse:
                raise HomeAssistantError("the answer was lost")
            await asyncio.sleep(late)
            return None

        self.hass.services.async_register("light", "turn_on", turn_on)

    async def pause(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        await self.settle()


class BoardCase(Faults, WLEDLevelCase):
    """The board as Home Assistant's WLED light drives it: a `light.turn_on` writes its master and is reported."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.more_looks()
        self.board_reports()

    def board_reports(self) -> None:
        original = self.calls.report

        def report(entity_id, action, data):
            if entity_id != BOARD:
                return original(entity_id, action, data)
            self.device.state.on = action != "turn_off"
            if "brightness" in data:
                self.device.state.brightness = data["brightness"]
            return self.sync_ha_state(BOARD)

        self.calls.report = report

    async def party(self) -> str:
        return await self.wish(slot="hand", look="party_board", address="board", source="wall_dimmer", keep_level=True)

    async def master(self, level: int) -> None:
        self.device.state.brightness = level
        self.sync_ha_state(BOARD)
        await self.settle()

    async def uptime(self, seconds: int) -> None:
        self.hass.states.async_set(UPTIME, str(seconds))
        await self.settle()


class KeptLevelTests(BoardCase):
    async def test_an_override_whose_second_call_is_refused(self) -> None:
        """The first call lifted the board to 255 before the second was refused: the retry does not take 255 for the
        board's own level."""
        self.short(engine_module, RETRY_BASE=0.05)
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.calls.refuse("rest_command", "atelier_board")
        party = await self.party()
        self.assertEqual(self.device.state.brightness, 255)
        await self.pause(0.2)
        self.assertEqual(self.desk.sent[self.target(BOARD)].answer, "sent")
        self.assertEqual(self.desk.wishes[party].kept, {BOARD: 50})
        self.wled_client.take()
        await self.release(party)
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])

    async def test_an_override_that_ends_before_its_retry(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.calls.refuse("rest_command", "atelier_board")
        party = await self.party()
        await self.release(party)
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])
        self.assertEqual(self.device.state.brightness, 50)

    async def test_an_override_that_answers_too_late(self) -> None:
        self.short(send_module, LIMIT=0.05)
        self.light_on(BOARD, late=0.2)
        party = await self.party()
        self.assertEqual(self.desk.wishes[party].kept, {BOARD: 50})
        await self.pause(0.2)
        self.assertEqual(self.desk.wishes[party].kept, {BOARD: 50})

    async def test_an_override_cut_by_a_kill(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        entered, _ = self.calls.hold("rest_command", "atelier_board")
        await self.call("wish", slot="hand", look="party_board", address="board", source="wall_dimmer", keep_level=True)
        await entered.wait()
        await self.kill_and_start()
        await self.add_targets()
        self.lamps("off")
        self.looks()
        self.device, self.wled_client, self.coordinator = self.attach_wled(BOARD, master_bri=255)
        self.board_reports()
        self.assertTrue(await self.setup_engine())
        await self.start()
        party = next(wish for wish in self.desk.wishes.values() if wish.slot == "hand")
        self.assertEqual(party.kept, {BOARD: 50})
        await self.release(party.id)
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])

    async def test_the_overrides_own_level_reported_after_its_refusal(self) -> None:
        """The board's report of the 255 the refused override wrote comes after the refusal: it is no hand's."""
        self.calls.report = lambda *_: None
        self.calls.refuse("rest_command", "atelier_board")
        party = await self.party()
        await self.master(255)
        self.assertEqual(self.desk.wishes[party].kept, {BOARD: 50})

    async def test_a_lamp_of_a_bridge_whose_override_took_effect_and_was_refused(self) -> None:
        self.hass.states.async_set(READING, "on", {"brightness": 200})
        await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        self.calls.take()
        self.light_on(READING, refuse=True)
        dim = await self.wish(
            slot="hand", look="warm_low", address="reading_lamp", source="wall_dimmer", keep_level=True
        )
        self.assertEqual(self.hass.states.get(READING).attributes["brightness"], 60)
        await self.release(dim)
        self.assertEqual(self.hass.states.get(READING).attributes["brightness"], 200)

    async def test_a_report_while_the_engines_call_is_on_its_way(self) -> None:
        """What the board reports during an engine call to it is that call's, whatever level it names."""
        await self.release(await self.party())
        self.assertEqual(self.desk.levels[BOARD].level, 50)
        entered, go = self.calls.hold("select", "select_option")
        self.wled_client.refused = 1
        await self.call("wish", slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        await entered.wait()
        self.device.state.brightness = 128
        self.sync_ha_state(BOARD)
        await asyncio.sleep(0.05)
        go.set()
        await self.settle()
        self.assertEqual(self.desk.levels[BOARD].level, 50)


class RebootOrderTests(BoardCase):
    async def test_the_uptime_falls_before_the_light_reports(self) -> None:
        await self.uptime(100)
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        party = await self.party()
        await self.uptime(3)
        await self.master(128)
        await self.uptime(8)
        self.assertEqual(self.desk.wishes[party].kept, {BOARD: 50})
        self.wled_client.take()
        await self.release(party)
        self.assertEqual(self.wled_client.take(), [{"bri": 50}])

    async def test_a_pending_restore_when_the_uptime_falls_first(self) -> None:
        await self.uptime(100)
        await self.release(await self.party())
        await self.uptime(3)
        await self.master(128)
        await self.uptime(8)
        self.assertEqual(self.desk.levels[BOARD].level, 50)

    async def test_a_hand_after_the_boot_level_counts(self) -> None:
        await self.uptime(100)
        party = await self.party()
        await self.uptime(3)
        await self.master(128)
        await self.master(90)
        await self.uptime(8)
        self.assertEqual(self.desk.wishes[party].kept, {})

    async def test_a_board_that_was_unavailable_when_its_uptime_fell(self) -> None:
        await self.uptime(100)
        party = await self.party()
        self.hass.states.async_set(BOARD, STATE_UNAVAILABLE)
        await self.uptime(3)
        await self.master(128)
        self.device.state.segments[0].brightness = 100
        self.sync_ha_state(BOARD)
        await self.uptime(8)
        self.assertEqual(self.desk.wishes[party].kept, {BOARD: 50})


class RetryTests(Faults, StreamCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.more_looks()

    async def dusk(self, times: int = 1) -> str:
        """The library's scene, refused."""
        self.calls.refuse("hue", "activate_scene", times)
        return await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")

    async def test_a_look_that_is_always_refused(self) -> None:
        self.short(engine_module, RETRY_BASE=0.01, RETRY_CAP=0.02)
        await self.dusk(99)
        await self.pause(0.6)
        self.assertEqual(self.calls.take(), [DUSK] * (engine_module.RETRIES + 1))
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        # A lamp of its bridge that comes back shows that the bridge answers: the look goes out.
        self.calls.refuse("hue", "activate_scene", 0)
        self.hass.states.async_set("light.atelier_bench", STATE_UNAVAILABLE)
        await self.settle()
        self.hass.states.async_set("light.atelier_bench", "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [DUSK])

    async def test_a_look_given_up_goes_out_after_another_look(self) -> None:
        """The hand's look went over the lamps: when it ends, the rule's look gets its tries anew."""
        self.short(engine_module, RETRY_BASE=0.01, RETRY_CAP=0.02, RETRIES=1)
        await self.dusk(2)
        await self.pause(0.2)
        self.assertEqual(self.calls.take(), [DUSK, DUSK])
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        hand = await self.wish(slot="hand", look="warm_low", address="reading_lamp", source="wall_dimmer")
        self.calls.take()
        await self.call("release", id=hand)
        await self.settle()
        self.assertEqual(self.calls.take(), [DUSK])

    async def test_a_look_whose_first_call_changes_its_scene(self) -> None:
        """Its first call goes out and changes the scene's state at each try: that is no sign to start over."""
        self.short(engine_module, RETRY_BASE=0.01, RETRY_CAP=0.02)
        self.calls.refuse("rest_command", "atelier_board", 99)
        real, count = self.calls.handle, [0]

        async def recall(call):
            count[0] += 1
            self.hass.states.async_set("scene.library_bright", str(count[0]))
            return await real(call)

        self.hass.services.async_register("scene", "turn_on", recall)
        await self.wish(slot="rule", look="library_pair", address="library", source="dusk_rule")
        await self.pause(0.6)
        self.assertEqual(count[0], engine_module.RETRIES + 1)

    async def test_a_late_look_that_may_not_go_again(self) -> None:
        self.short(engine_module, RETRY_BASE=0.01)
        self.short(send_module, LIMIT=0.02)
        self.calls.slow[STAIRS[0]] = 0.05
        wish = await self.wish(slot="rule", look="stairs_once", address="stairs", source="stairs_motion")
        await self.pause(0.2)
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.assertEqual(self.desk.shown[STAIRS[0]], wish)

    async def test_a_look_that_may_not_go_again_cut_before_its_last_call(self) -> None:
        """Its first call got no answer, so its second was never made: the look was not sent, and goes out again."""
        self.short(engine_module, RETRY_BASE=0.05)
        self.short(send_module, LIMIT=0.02)
        self.light_on(BOARD, late=0.05)
        await self.wish(slot="rule", look="party_board", address="board", source="dusk_rule")
        self.assertEqual([call[0] for call in self.calls.take()], ["light"])
        await self.pause(0.2)
        self.assertEqual([call[0] for call in self.calls.take()], ["light", "rest_command"])

    async def test_a_hand_before_the_retry(self) -> None:
        """The hand's room stays: no retry, no later decision and no restart sends the refused scene over it."""
        self.short(engine_module, RETRY_BASE=0.1)
        await self.dusk()
        self.hass.states.async_set(CEILING, "on", {"brightness": 30})
        await self.pause(0.3)
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), [DUSK, *on(STAIRS, WARM_LOW)])
        await self.kill_and_start()
        await self.boot()
        self.assertEqual(self.calls.take(), [])

    async def test_a_hand_while_the_retry_waits_for_its_bridge(self) -> None:
        self.short(engine_module, RETRY_BASE=0.05)
        await self.dusk()
        self.calls.take()
        async with self.desk._turn(self.target(CEILING)):
            await asyncio.sleep(0.15)
            self.assertTrue(self.desk.queued)
            self.hass.states.async_set(CEILING, "on", {"brightness": 30})
            await asyncio.sleep(0.02)
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_a_command_before_the_retry(self) -> None:
        self.short(engine_module, RETRY_BASE=0.1)
        await self.dusk()
        self.calls.take()
        await self.call("command", action="toggle", address="reading_lamp", source="wall_dimmer")
        await self.pause(0.3)
        self.assertEqual(self.calls.take(), [("light", "turn_on", {"entity_id": [READING]})])

    async def test_what_the_calls_brought_about_is_no_hand(self) -> None:
        """A look of two calls: the first went out, the second was refused, and the lamps report the first late. The
        look is tried again; a person's change through Home Assistant drops it all the same."""
        self.short(engine_module, RETRY_BASE=0.1)
        for context, tries in ((None, 1), (Context(user_id="someone"), 0)):
            with self.subTest(tries=tries):
                self.calls.refuse("rest_command", "atelier_board")
                await self.wish(slot="rule", look="library_pair", address="library", source="dusk_rule")
                self.calls.take()
                self.hass.states.async_set(CEILING, "on", {"brightness": 30 + tries}, context=context)
                await self.pause(0.3)
                self.assertEqual(len(self.calls.take()), 2 * tries)

    async def test_a_late_look_over_an_ended_wish(self) -> None:
        """The hand's red took effect and its answer never came; the hand let go: the rule's look goes out again."""
        self.short(send_module, LIMIT=0.05)
        await self.wish(slot="rule", look="warm_low", address="reading_lamp", source="dusk_rule")
        self.calls.take()
        for wait in (0.02, 0.1):  # the hand ends during its call, or after it
            with self.subTest(wait=wait):
                self.light_on(READING, late=0.2)
                hand = (
                    await self.call("wish", slot="hand", look="alarm_red", address="reading_lamp", source="wall_dimmer")
                )["id"]
                await asyncio.sleep(wait)
                self.assertEqual(self.hass.states.get(READING).attributes["brightness"], 255)
                await self.call("release", id=hand)
                await self.settle()
                self.assertEqual(self.hass.states.get(READING).attributes["brightness"], 60)


class TurnTests(Faults, StreamCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.more_looks()

    async def recall(self, look: str, address: str) -> None:
        await self.call("command", action="recall", look=look, address=address, source="wall_dimmer")

    async def test_a_look_that_waits_for_a_silent_board_holds_no_bridge(self) -> None:
        entered, go = self.calls.hold("select", "select_option")
        await self.call("wish", slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        await entered.wait()
        await self.recall("show_wave", "show_area")
        await asyncio.sleep(0.02)
        await self.call("command", action="toggle", address="reading_lamp", source="wall_dimmer")
        await asyncio.sleep(0.05)
        toggle = ("light", "turn_on", {"entity_id": [READING]})
        self.assertEqual(self.calls.take(), [TIDE, toggle])
        go.set()
        await self.settle()
        self.assertEqual(self.calls.take(), [("rest_command", "atelier_board", {"body": "wave"})])

    async def test_commands_for_a_lamp_keep_their_order_across_queues(self) -> None:
        entered, go = self.calls.hold("rest_command", "atelier_board")
        await self.recall("show_wave", "show_area")
        await self.recall("show_wave", "show_area")
        await entered.wait()
        await self.recall("off", "reading_corner")
        await asyncio.sleep(0.02)
        go.set()
        await self.settle()
        self.assertEqual(
            [(domain, action) for domain, action, _ in self.calls.take()],
            [("rest_command", "atelier_board")] * 2 + [("light", "turn_off")] * 2,
        )

    async def test_a_command_waits_longer_than_two_silent_calls(self) -> None:
        async with self.desk._turn(self.target(STAIRS[0])):
            await self.recall("off", "stairs")
            (part,) = self.desk.commands.values()
            self.assertGreater(part.command.deadline - self.hass.loop.time(), 2 * send_module.LIMIT + 1)


class PictureFaultTests(Faults, StreamCase):
    PICTURE = {"brightness": 100, "color_temp_kelvin": 3000}

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.more_looks()

    async def darkened(self) -> None:
        for lamp in STAIRS:
            self.hass.states.async_set(
                lamp, "on", {"brightness": 100, "color_mode": "color_temp", "color_temp_kelvin": 3000}
            )
        await self.reserve(address="board", darken="stairs", keep=True)
        self.calls.take()

    async def test_a_refused_picture_without_a_look_to_give_way_to(self) -> None:
        self.short(engine_module, RETRY_BASE=0.05)
        for look in ("stairs_once", None):
            with self.subTest(winner=look):
                if look:
                    wish = await self.wish(slot="rule", look=look, address="stairs", source="stairs_motion")
                await self.darkened()
                self.calls.refuse("light", "turn_on", times=2)
                await self.answer(armed=False)
                self.assertEqual(self.calls.take(), on(STAIRS, self.PICTURE))
                await self.pause(0.2)
                self.assertEqual(self.calls.take(), on(STAIRS, self.PICTURE))
                if look:
                    await self.call("release", id=wish)

    async def test_a_picture_that_is_always_refused(self) -> None:
        self.short(engine_module, RETRY_BASE=0.01, RETRY_CAP=0.02)
        await self.darkened()
        self.calls.refuse("light", "turn_on", times=99)
        await self.answer(armed=False)
        await self.pause(0.6)
        self.assertEqual(len(self.calls.take()), 2 * (engine_module.RETRIES + 1))
        self.assertEqual(self.desk.pictures, {})

    async def test_a_kill_before_the_pictures_went_out(self) -> None:
        await self.darkened()
        entered, _ = self.calls.hold("light", "turn_on", STAIRS[0])
        await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
        await entered.wait()
        await self.kill_and_start()
        await self.boot()
        self.assertEqual(self.calls.take(), on(STAIRS, self.PICTURE))
        self.assertEqual(self.desk.pictures, {})

    async def test_a_stored_picture_that_lost_its_state(self) -> None:
        """A damaged store: the upper lamp's picture has no state. It is dropped at the start with one line, and the
        lower lamp gets its picture."""
        await self.darkened()
        entered, _ = self.calls.hold("light", "turn_on", STAIRS[0])
        await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
        await entered.wait()
        await self.kill_and_start()
        store = self.config_dir / ".storage" / "tyc_lightdesk.wishes"
        stored = json.loads(store.read_text(encoding="utf-8"))
        del stored["data"]["pictures"][STAIRS[0]]["picture"]["state"]
        store.write_text(json.dumps(stored), encoding="utf-8")
        await self.add_targets()
        self.lamps("off")
        self.looks()
        try:
            with self.assertLogs("custom_components.tyc_lightdesk", "ERROR") as logs:
                self.assertTrue(await self.setup_engine())
                await self.hass.async_start()
                await asyncio.sleep(0.1)
            errors = [record.getMessage() for record in logs.records]
            self.assertEqual(
                errors[:2], [f"Stored picture of {STAIRS[0]} in tyc_lightdesk.wishes could not be read, skipping"]
            )
            self.assertEqual(self.calls.take(), on(STAIRS[1:], self.PICTURE))
            self.assertEqual(self.desk.pictures, {})
        finally:
            # A picture whose send fails is queued again at once: none may be left for the teardown to wait for.
            self.desk.pictures.clear()

    async def test_a_lamp_unavailable_at_the_release(self) -> None:
        await self.darkened()
        self.hass.states.async_set(STAIRS[0], STATE_UNAVAILABLE)
        await self.settle()
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), on(STAIRS[1:], self.PICTURE))
        self.hass.states.async_set(STAIRS[0], "off")
        await self.settle()
        self.assertEqual(self.calls.take(), on(STAIRS[:1], self.PICTURE))

    async def test_a_hand_before_the_pictures_retry(self) -> None:
        self.short(engine_module, RETRY_BASE=0.1)
        await self.darkened()
        self.calls.refuse("light", "turn_on", times=2)
        await self.answer(armed=False)
        self.calls.take()
        self.hass.states.async_set(STAIRS[0], "on", {"brightness": 200})
        await self.pause(0.3)
        self.assertEqual(self.calls.take(), on(STAIRS[1:], self.PICTURE))

    async def test_a_new_stream_before_the_pictures_retry(self) -> None:
        """The stairs are still dark by the stream before: the new one keeps what they showed before that."""
        await self.darkened()
        self.calls.refuse("light", "turn_on", times=2)
        await self.answer(armed=False)
        await self.reserve("a2", address="board", darken="stairs", keep=True)
        self.calls.take()
        await self.answer("a2", armed=False)
        self.assertEqual(self.calls.take(), on(STAIRS, self.PICTURE))


class DarkFaultTests(Faults, StreamCase):
    """The off a reservation gives the lamps it darkens, where it does not go out: here the lit stairs."""

    DARK = ("light", "turn_off", {"entity_id": STAIRS})

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 60})
        await self.settle()

    def stairs(self) -> list[str]:
        return [self.hass.states.get(lamp).state for lamp in STAIRS]

    async def test_a_refused_off_goes_again_by_itself(self) -> None:
        """Nothing else is decided meanwhile: the off is tried again as a look is, and the stairs go dark."""
        self.short(engine_module, RETRY_BASE=0.05)
        self.calls.refuse("light", "turn_off")
        await self.reserve(darken="stairs")
        self.assertEqual((self.calls.take(), self.stairs()), ([self.DARK], ["on", "on"]))
        await self.pause(0.2)
        self.assertEqual((self.calls.take(), self.stairs()), ([self.DARK], ["off", "off"]))
        self.assertEqual(self.desk.failures, {})

    async def test_a_hand_before_the_offs_retry(self) -> None:
        """A look's retry ends where someone changes its lamp meanwhile. This one does not: the stairs are to be dark
        for the stream."""
        self.short(engine_module, RETRY_BASE=0.1)
        self.calls.refuse("light", "turn_off")
        await self.reserve(darken="stairs")
        self.calls.take()
        self.hass.states.async_set(STAIRS[0], "on", {"brightness": 200})
        await self.pause(0.3)
        self.assertEqual((self.calls.take(), self.stairs()), ([self.DARK], ["off", "off"]))

    async def test_an_off_without_an_answer_goes_again_by_itself(self) -> None:
        self.short(engine_module, RETRY_BASE=0.05)
        self.short(send_module, LIMIT=0.02)
        self.calls.slow[STAIRS[0]] = 0.1
        await self.reserve(darken="stairs")
        self.calls.slow.clear()
        self.assertEqual((self.calls.take(), self.stairs()), ([self.DARK], ["on", "on"]))
        await self.pause(0.2)
        self.assertEqual((self.calls.take(), self.stairs()), ([self.DARK], ["off", "off"]))

    async def test_an_off_that_is_always_refused(self) -> None:
        """After its tries no decision sends the off again, until a lamp of its target comes back."""
        self.short(engine_module, RETRY_BASE=0.01, RETRY_CAP=0.02)
        self.calls.refuse("light", "turn_off", 99)
        await self.reserve(darken="stairs")
        await self.pause(0.6)
        self.assertEqual(self.calls.take(), [self.DARK] * (engine_module.RETRIES + 1))
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])
        self.calls.refuse("light", "turn_off", 0)
        self.hass.states.async_set(STAIRS[0], STATE_UNAVAILABLE)
        await self.settle()
        self.hass.states.async_set(STAIRS[0], "on", {"brightness": 60})
        await self.settle()
        self.assertEqual((self.calls.take(), self.stairs()), ([self.DARK], ["off", "off"]))

    async def test_a_stream_that_ends_before_its_offs_retry(self) -> None:
        self.short(engine_module, RETRY_BASE=0.05)
        self.calls.refuse("light", "turn_off")
        await self.reserve(darken="stairs")
        await self.answer(armed=False)
        await self.pause(0.2)
        self.assertEqual((self.calls.take(), self.stairs()), ([self.DARK], ["on", "on"]))
        self.assertEqual((self.desk.failures, self.desk.retry_timers), ({}, {}))

    async def test_an_off_that_fails_after_its_stream_ended(self) -> None:
        """The stream ends while its off is on the way, and the off is refused then: nothing is left to try again."""
        self.short(engine_module, RETRY_BASE=0.05)
        entered, release = self.calls.hold("light", "turn_off")
        self.calls.refuse("light", "turn_off")
        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area", darken="stairs")
        await entered.wait()
        await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
        release.set()
        await self.pause(0.2)
        self.assertEqual((self.calls.take(), self.stairs()), ([self.DARK], ["on", "on"]))
        self.assertEqual((self.desk.failures, self.desk.retry_timers), ({}, {}))

    async def test_darkened_lamps_that_are_away(self) -> None:
        """No off waits in a queue for lamps Home Assistant cannot reach; when they come back, they get it."""
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, STATE_UNAVAILABLE)
        await self.settle()
        handed = self.desk.handed
        await self.reserve(darken="stairs")
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual((self.desk.handed, self.calls.take()), (handed, []))
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 60})
        await self.settle()
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": [lamp]}) for lamp in STAIRS])
        self.assertEqual(self.stairs(), ["off", "off"])
