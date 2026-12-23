"""Streams: a reservation by handover, the player's answers for one session and arm, what may write over a stream,
the kept picture of the lamps a reservation darkens, and a look that goes out whole beside a running stream, also one
that may not go again.

The example home's stream: the show player drives the show area, the library's shelf (on the library's bridge) and
the atelier's board (on a board of its own). Its row lets a look that goes out whole pass beside its bridge lamps.
"""

from __future__ import annotations

from itertools import product

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context, ServiceCall
from homeassistant.exceptions import ServiceValidationError

from custom_components.tyc_lightdesk import DATA
from harness import EngineCase, put_home

STAIRS = ["light.stairs_upper", "light.stairs_lower"]
LIBRARY = ["light.library_ceiling", "light.library_reading", "light.library_shelf"]
SHELF = "light.library_shelf"
BOARD = "light.atelier_board"
WARM_LOW = {"brightness": 60, "color_temp_kelvin": 2400}
TIDE = ("select", "select_option", {"entity_id": "select.atelier_board_preset", "option": "Tide"})
DUSK = ("hue", "activate_scene", {"entity_id": "scene.library_dusk", "dynamic": True})


def on(lamps: list[str], values: dict) -> list[tuple[str, str, dict]]:
    return [("light", "turn_on", {"entity_id": [lamp], **values}) for lamp in lamps]


def off(lamps: list[str]) -> list[tuple[str, str, dict]]:
    return [("light", "turn_off", {"entity_id": [lamp]}) for lamp in lamps]


class StreamCase(EngineCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        put_home(self.config_dir / "lightdesk")
        await self.boot()

    async def boot(self) -> None:
        await self.add_targets()
        self.lamps("off")
        self.looks()
        self.assertTrue(await self.setup_engine())
        await self.start()

    @property
    def desk(self):
        return self.hass.data[DATA]

    async def wish(self, **data) -> str:
        answer = await self.call("wish", **data)
        await self.settle()
        return answer["id"]

    async def reserve(self, arm: str = "a1", session: str = "s1", **data) -> dict:
        data.setdefault("address", "show_area")
        answer = await self.call("reserve", source="show_player", session=session, arm=arm, **data)
        await self.settle()
        return answer

    async def answer(self, arm: str = "a1", session: str = "s1", **data) -> dict:
        answer = await self.call("released", source="show_player", session=session, arm=arm, **data)
        await self.settle()
        return answer

    async def reload(self) -> None:
        await self.hass.services.async_call("tyc_lightdesk", "reload", blocking=True)
        await self.settle()

    def holder(self, lamp: str) -> str | None:
        winner = self.desk.winner(lamp)
        return winner.source if winner else None


class HandoverTests(StreamCase):
    async def test_a_reservation_sends_its_lamps_nothing(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        self.calls.take()
        answer = await self.reserve()
        self.assertEqual(answer["result"], "reserved")
        self.assertNotIn("waits", answer)
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.holder(SHELF), "show_player")

    async def test_the_player_gives_no_answer(self) -> None:
        """An answer without an armed state is unknown: the reserved lamps wait and say why; the others go on."""
        await self.reserve()
        self.assertEqual(await self.answer(armed=None), {"result": "unknown"})
        self.assertEqual(await self.answer(armed="maybe"), {"result": "unknown"})
        wish_id = await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        self.assertEqual(self.calls.take(), on(LIBRARY[:2], WARM_LOW))
        self.assertEqual(
            self.desk.why_waiting()[wish_id],
            {SHELF: "reserved by the stream of show_player (session s1, arm a1; its player's state is unknown)"},
        )
        self.assertEqual(self.holder(SHELF), "show_player")

    async def test_a_disarm_while_an_arm_waits(self) -> None:
        """The disarm's answer releases; the arm's acknowledgement that arrives afterwards releases nothing and
        reserves nothing."""
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        await self.reserve()
        self.calls.take()
        self.assertEqual(await self.answer(armed=False), {"result": "released"})
        self.assertEqual(self.calls.take(), on([SHELF], WARM_LOW))
        late = await self.answer(armed=True)
        self.assertEqual(late, {"result": "nothing", "why": "show_player holds no reservation"})
        self.assertEqual(self.desk.reservations, {})
        self.assertEqual(self.holder(SHELF), "dusk_rule")
        self.assertEqual(self.calls.take(), [])

    async def test_an_older_disarmed_arrives_late(self) -> None:
        """A disarmed for the arm before releases nothing of the arm after it, nor of another session."""
        await self.reserve("a1")
        await self.reserve("a2")
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        self.calls.take()
        late = await self.answer("a1", armed=False)
        self.assertEqual(late["result"], "nothing")
        self.assertEqual(late["why"], "the reservation of show_player is for session s1, arm a2")
        self.assertEqual((await self.answer("a2", "s0", armed=False))["result"], "nothing")
        self.assertEqual(self.holder(SHELF), "show_player")
        self.assertEqual(self.calls.take(), [])

    async def test_a_stream_ends(self) -> None:
        """Each lamp gets its winning wish of that moment once; what it showed before the stream is not restored."""
        self.hass.states.async_set(SHELF, "on", {"brightness": 200})
        await self.reserve()
        await self.answer(armed=True)
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        self.calls.take()
        self.assertEqual(await self.answer(armed=False), {"result": "released"})
        self.assertEqual(self.calls.take(), on([SHELF], WARM_LOW))
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))

    async def test_a_lamp_lit_before_the_stream_gets_its_look_again(self) -> None:
        """A lamp whose winner is the same before and after the stream gets that look again: the stream drove it."""
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        await self.reserve()
        await self.answer(armed=True)
        self.calls.take()
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), on([SHELF], WARM_LOW))

    async def test_a_reservation_answers_what_a_higher_slot_holds(self) -> None:
        await self.wish(slot="alarm", look="alarm_red", address="library", source="smoke_alarm")
        answer = await self.reserve()
        self.assertEqual(answer["waits"], {SHELF: "held by smoke_alarm in slot alarm"})
        self.assertEqual(self.holder(BOARD), "show_player")
        wish_id = await self.wish(slot="rule", look="warm_low", address="show_area", source="dusk_rule")
        self.assertEqual(
            self.desk.why_waiting()[wish_id],
            {
                SHELF: "held by smoke_alarm in slot alarm",
                BOARD: "reserved by the stream of show_player (session s1, arm a1; no answer yet)",
            },
        )

    async def test_the_same_reservation_asked_again(self) -> None:
        first = await self.reserve()
        self.assertEqual((await self.reserve())["id"], first["id"])

    async def test_a_reservation_the_tables_cannot_take(self) -> None:
        with self.assertRaisesRegex(ServiceValidationError, "no room or set is named 'stage'"):
            await self.reserve(address="stage")
        with self.assertRaisesRegex(ServiceValidationError, "'film_player' is no source"):
            await self.call("reserve", source="film_player", session="s1", arm="a1", address="show_area")

    async def test_a_new_arm_keeps_the_area_before_until_it_is_settled(self) -> None:
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        await self.reserve("a1")
        await self.reserve("a2", address="reading_corner")
        self.calls.take()
        self.assertEqual(self.holder(BOARD), "show_player")
        await self.answer("a2", armed=True)
        self.assertEqual(self.calls.take(), [TIDE])
        self.assertEqual(self.holder(BOARD), "dusk_rule")
        self.assertEqual(self.holder(SHELF), "show_player")

    async def test_a_reservation_survives_a_restart(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        await self.reserve()
        await self.answer(armed=True)
        await self.kill_and_start()
        await self.boot()
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.holder(SHELF), "show_player")
        self.assertEqual(await self.answer(armed=False), {"result": "released"})
        self.assertEqual(self.calls.take(), on([SHELF], WARM_LOW))

    async def test_a_reload_drops_a_reservation_the_tables_no_longer_take(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        await self.reserve()
        self.calls.take()
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        text = rooms.read_text(encoding="utf-8")
        rooms.write_text(text.replace("  show_area: [light.library_shelf, light.atelier_board]\n", ""), "utf-8")
        await self.reload()
        self.assertEqual(self.desk.reservations, {})
        self.assertEqual(self.calls.take(), on([SHELF], WARM_LOW))

    async def test_a_reservation_takes_its_sources_highest_slot(self) -> None:
        slots = self.config_dir / "lightdesk" / "slots.yaml"
        text = slots.read_text(encoding="utf-8")
        slots.write_text(text.replace("show_player: {slots: [stream]", "show_player: {slots: [rule, stream]"), "utf-8")
        await self.reload()
        await self.reserve()
        self.assertEqual(self.desk.reservations["show_player"].slot, "stream")
        slots.write_text(text.replace("show_player: {slots: [stream]", "show_player: {slots: [rule]"), "utf-8")
        await self.reload()
        self.assertEqual(self.desk.reservations, {})

    async def test_a_refused_off_goes_again_at_the_next_decision(self) -> None:
        self.calls.refuse("light", "turn_off")
        await self.reserve(darken="stairs")
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": STAIRS})])
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        self.assertIn(("light", "turn_off", {"entity_id": STAIRS}), self.calls.take())

    async def test_a_kept_level_that_ends_on_a_darkened_lamp(self) -> None:
        """A wish that kept a level ends while its lamps' off is on its way: the stream holds them, no level goes."""
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", {"brightness": 150})
        answer = await self.call(
            "wish", slot="rule", look="warm_low", address="stairs", source="stairs_motion", keep_level=True
        )
        await self.settle()
        self.calls.take()
        entered, release = self.calls.hold("light", "turn_off")
        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area", darken="stairs")
        await entered.wait()
        await self.call("release", id=answer["id"])
        release.set()
        await self.settle()
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": STAIRS})])

    async def test_a_release_while_the_off_is_on_its_way(self) -> None:
        """The stream ends while its off to the stairs is on the way: once it is out, the stairs get the rule's look
        again."""
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.calls.take()
        entered, release = self.calls.hold("light", "turn_off")
        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area", darken="stairs")
        await entered.wait()
        await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
        release.set()
        await self.settle()
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": STAIRS}), *on(STAIRS, WARM_LOW)])


class OverStreamTests(StreamCase):
    async def test_a_hands_off_writes_over_a_stream(self) -> None:
        """The library remote's off is a row of what may write over a stream; a rule's look and its other looks
        are not."""
        await self.reserve()
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        await self.wish(slot="hand", look="warm_low", address="library", source="library_remote")
        self.assertEqual(self.holder(SHELF), "show_player")
        self.calls.take()
        await self.wish(slot="hand", look="off", address="library", source="library_remote")
        self.assertEqual(self.calls.take(), off(LIBRARY))
        self.assertEqual(self.holder(SHELF), "library_remote")
        self.assertEqual(self.holder(BOARD), "show_player")

    async def test_a_command_keeps_to_a_stream(self) -> None:
        self.hass.states.async_set(SHELF, "on", {"brightness": 200})
        await self.reserve()
        await self.call("command", action="toggle", address="reading_corner", source="wall_dimmer")
        await self.settle()
        self.assertEqual(self.calls.take(), [("light", "turn_on", {"entity_id": ["light.library_reading"]})])


class BesideTests(StreamCase):
    async def test_a_scene_waits_for_a_reserved_lamp_until_the_stream_runs(self) -> None:
        await self.reserve()
        wish_id = await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])
        whole = "its look goes out whole and waits for the others"
        self.assertEqual(
            self.desk.why_waiting()[wish_id],
            {
                "light.library_ceiling": whole,
                "light.library_reading": whole,
                SHELF: "reserved by the stream of show_player (session s1, arm a1; no answer yet)",
            },
        )
        await self.answer(armed=True)
        self.assertEqual(self.calls.take(), [DUSK])
        self.assertEqual(self.holder(SHELF), "show_player")

    async def test_a_technology_the_row_does_not_name_lets_nothing_pass(self) -> None:
        slots = self.config_dir / "lightdesk" / "slots.yaml"
        slots.write_text(slots.read_text(encoding="utf-8").replace("beside: [hue]", "beside: [wled]"), "utf-8")
        await self.reload()
        await self.reserve()
        await self.answer(armed=True)
        await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])

    async def test_a_recall_of_a_scene_beside_a_running_stream(self) -> None:
        await self.reserve()
        await self.answer(armed=True)
        self.calls.take()
        await self.call("command", action="recall", look="library_dusk", address="library", source="wall_dimmer")
        await self.settle()
        self.assertEqual(self.calls.take(), [DUSK])


class PictureTests(StreamCase):
    LIT = {"brightness": 100, "color_mode": "color_temp", "color_temp_kelvin": 3000}

    async def test_an_arm_with_the_picture_kept(self) -> None:
        """The stairs go dark at the arm and show at the disarm what they showed before, across a reload and a
        restart."""
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(darken="stairs", keep=True)
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": STAIRS})])
        await self.reload()
        await self.kill_and_start()
        await self.boot()
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(await self.answer(armed=False), {"result": "released"})
        self.assertEqual(self.calls.take(), on(STAIRS, {"brightness": 100, "color_temp_kelvin": 3000}))

    async def test_a_release_that_declines_the_picture(self) -> None:
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(darken="stairs", keep=True)
        self.calls.take()
        await self.answer(armed=False, restore=False)
        self.assertEqual(self.calls.take(), [])

    async def test_a_wish_that_won_meanwhile_beats_the_picture(self) -> None:
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(darken="stairs", keep=True)
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.calls.take()
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))

    async def test_a_wish_after_the_release_beats_a_queued_picture(self) -> None:
        """The upper lamp's picture is on its way when a rule wishes the stairs lit: the lower lamp's picture, still
        queued behind it, does not go."""
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(darken="stairs", keep=True)
        self.calls.take()
        entered, release = self.calls.hold("light", "turn_on", STAIRS[0])
        await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
        await entered.wait()
        await self.call("wish", slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        release.set()
        await self.settle()
        picture = {"brightness": 100, "color_temp_kelvin": 3000}
        self.assertEqual(self.calls.take(), on(STAIRS[:1], picture) + on(STAIRS, WARM_LOW))

    async def test_a_new_arm_keeps_the_picture_and_the_dark(self) -> None:
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve("a1", darken="stairs", keep=True)
        self.calls.take()
        await self.reserve("a2", darken="stairs", keep=True)
        self.assertEqual(self.calls.take(), [])
        await self.answer("a2", armed=False)
        self.assertEqual(self.calls.take(), on(STAIRS, {"brightness": 100, "color_temp_kelvin": 3000}))

    async def test_a_new_arm_that_darkens_less_gives_the_rest_back(self) -> None:
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve("a1", darken="stairs", keep=True)
        self.calls.take()
        await self.reserve("a2", keep=True)
        self.assertEqual(self.calls.take(), on(STAIRS, {"brightness": 100, "color_temp_kelvin": 3000}))

    async def a_film_on_the_stairs(self) -> None:
        """A second stream: a film box drives the lit stairs."""
        more = self.config_dir / "lightdesk" / "more.yaml"
        more.write_text("sources:\n  film_box: {slots: [stream]}\n", encoding="utf-8")
        await self.reload()
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.call("reserve", source="film_box", session="f1", arm="a1", address="stairs")
        await self.call("released", source="film_box", session="f1", arm="a1", armed=True)
        await self.settle()

    async def test_a_picture_of_a_lamp_another_stream_held(self) -> None:
        """A show darkens the stairs while the film box streams to them: the box's reservation is no wish to come back
        to. The box lets go, the show ends, and the stairs show what they showed before the show."""
        await self.a_film_on_the_stairs()
        await self.reserve(darken="stairs", keep=True)
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": STAIRS})])
        await self.call("released", source="film_box", session="f1", arm="a1", armed=False)
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), on(STAIRS, {"brightness": 100, "color_temp_kelvin": 3000}))

    async def test_a_picture_while_the_other_stream_still_holds_the_lamp(self) -> None:
        """The show ends while the film box still streams to the stairs: they are the box's, and get no picture, also
        not when the box lets go later."""
        await self.a_film_on_the_stairs()
        await self.reserve(darken="stairs", keep=True)
        self.calls.take()
        await self.answer(armed=False)
        self.assertEqual(self.holder(STAIRS[0]), "film_box")
        self.assertEqual(self.calls.take(), [])
        await self.call("released", source="film_box", session="f1", arm="a1", armed=False)
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_a_person_lights_a_darkened_lamp_meanwhile(self) -> None:
        """The upper stairs lamp is the person's from then on and keeps what they left it at, here off. The lower one,
        which nobody touched, gets its picture back, whatever the stream did to its own shelf meanwhile."""
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(darken="stairs", keep=True)
        await self.answer(armed=True)
        self.calls.take()
        self.hass.states.async_set(SHELF, "on", {"brightness": 200})
        self.hass.states.async_set(STAIRS[0], "on", {"brightness": 40})
        await self.settle()
        self.hass.states.async_set(STAIRS[0], "off")
        self.hass.states.async_set(SHELF, "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), on(STAIRS[1:], {"brightness": 100, "color_temp_kelvin": 3000}))

    async def test_the_streams_own_lamps_keep_no_picture(self) -> None:
        self.hass.states.async_set(SHELF, "on", self.LIT)
        await self.reserve(darken="library", keep=True)
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": LIBRARY[:2]})])
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), off(LIBRARY[:2]))

    async def test_a_lamp_a_higher_slot_holds_gets_no_picture(self) -> None:
        """The alarm holds the stairs for the whole stream: the stream never darkened them, and the release sends
        them nothing over the alarm's look."""
        await self.wish(slot="alarm", look="alarm_red", address="stairs", source="smoke_alarm")
        self.calls.take()
        await self.reserve(darken="stairs", keep=True)
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), [])

    async def test_an_off_that_did_not_go_out_leaves_no_picture_to_give_back(self) -> None:
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        self.calls.refuse("light", "turn_off")
        await self.reserve(darken="stairs", keep=True)
        self.calls.take()
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), [])

    async def test_a_refused_picture_gives_way_to_the_winner(self) -> None:
        """The stairs' pictures are refused: the stairs get the rule's look, not the dark."""
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(darken="stairs", keep=True)
        self.calls.take()
        self.calls.refuse("light", "turn_on", times=2)
        await self.answer(armed=False)
        picture = {"brightness": 100, "color_temp_kelvin": 3000}
        self.assertEqual(self.calls.take(), on(STAIRS, picture) + on(STAIRS, WARM_LOW))

    async def test_a_picture_follows_the_scene_that_goes_out_whole(self) -> None:
        """The library's scene goes out again for the shelf the stream drove; the pictures of the lamps it darkened
        come after it."""
        await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(darken="library", keep=True)
        self.calls.take()
        await self.answer(armed=False)
        picture = {"brightness": 100, "color_temp_kelvin": 3000}
        self.assertEqual(self.calls.take(), [DUSK, *on(LIBRARY[:2], picture)])

    async def test_a_picture_whose_wish_lost_meanwhile_stays_behind(self) -> None:
        """The pictures wait for the library's scene, which waits behind the alarm's toggle; a hand's look takes the
        library meanwhile and goes out. When the scene wins again, it comes without the old pictures."""
        await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(darken="library", keep=True)
        entered, release = self.calls.hold("light", "turn_off", SHELF)
        await self.call("command", action="toggle", address="library", source="smoke_alarm")
        await entered.wait()
        await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
        hand = (await self.call("wish", slot="hand", look="warm_low", address="library", source="wall_dimmer"))["id"]
        release.set()
        await self.settle()
        self.calls.take()
        await self.call("release", id=hand)
        await self.settle()
        self.assertEqual(self.calls.take(), [DUSK])

    async def test_a_picture_goes_only_to_a_lamp_still_darkened(self) -> None:
        """A reload takes the lower stairs out of the tables while the stream darkens them: neither its queued
        picture nor a later one goes out."""
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(darken="stairs", keep=True)
        self.calls.take()
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        text = rooms.read_text(encoding="utf-8")
        entered, release = self.calls.hold("light", "turn_on", STAIRS[0])
        await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
        await entered.wait()
        rooms.write_text(text.replace(f"[{', '.join(STAIRS)}]", f"[{STAIRS[0]}]"), encoding="utf-8")
        await self.reload()
        release.set()
        await self.settle()
        self.assertEqual(self.calls.take(), on(STAIRS[:1], {"brightness": 100, "color_temp_kelvin": 3000}))

    async def test_a_lamp_that_left_the_darkened_set_gets_no_picture(self) -> None:
        """A reload takes the shelf out of the reading corner the stream darkens: only the reading lamp gets its
        picture back."""
        for lamp in LIBRARY[1:]:
            self.hass.states.async_set(lamp, "on", self.LIT)
        await self.reserve(address="board", darken="reading_corner", keep=True)
        self.calls.take()
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        text = rooms.read_text(encoding="utf-8")
        rooms.write_text(text.replace(f"[{', '.join(LIBRARY[1:])}]", f"[{LIBRARY[1]}]"), encoding="utf-8")
        await self.reload()
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), on(LIBRARY[1:2], {"brightness": 100, "color_temp_kelvin": 3000}))

    async def test_a_release_while_the_kept_off_is_on_its_way(self) -> None:
        """The stream ends before its off reached the stairs: they were not dark by it at the release, so the off
        that arrives after it gives way to the rule's look, and a later decision sends them nothing."""
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "on", self.LIT)
        self.calls.take()
        entered, release = self.calls.hold("light", "turn_off")
        await self.call(
            "reserve", source="show_player", session="s1", arm="a1", address="show_area", darken="stairs", keep=True
        )
        await entered.wait()
        await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
        release.set()
        await self.settle()
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": STAIRS}), *on(STAIRS, WARM_LOW)])
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.assertEqual(self.calls.take(), [TIDE])

    async def test_darkened_lamps_without_a_picture_get_their_winner(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await self.reserve(darken="stairs")
        self.assertEqual(self.calls.take()[-1], ("light", "turn_off", {"entity_id": STAIRS}))
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))

    async def test_rearm_from_keep_false_to_keep_true_does_not_capture_darkened_off(self) -> None:
        """B1: arm 1 darkens stairs with keep=False; arm 2 re-arms darkening stairs with keep=True; release restores
        the winning lit wish instead of arm 1's darkened off."""
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.calls.take()
        await self.reserve("a1", darken="stairs", keep=False)
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": STAIRS})])
        await self.reserve("a2", darken="stairs", keep=True)
        self.assertEqual(self.desk.reservations["show_player"].picture, {})
        self.assertEqual(self.calls.take(), [])
        await self.answer("a2", armed=False)
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))


class OnceTests(StreamCase):
    """A standing wish whose look goes out whole and may not go again: the look goes out once, whatever takes the
    library's lamps from it and gives them back."""

    ONCE = ("hue", "activate_scene", {"entity_id": ["scene.library_dusk"], "dynamic": False})

    async def boot(self) -> None:
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "looks:\n  library_once:\n    lamps: library\n    again: false\n    actions:\n"
            "      - action: hue.activate_scene\n        target: {entity_id: scene.library_dusk}\n"
            "        data: {dynamic: false}\n"
            "  library_low_once:\n    lamps: library\n    again: false\n    actions:\n"
            "      - action: light.turn_on\n"
            f"        target: {{entity_id: [{', '.join(LIBRARY)}]}}\n        data: {{brightness: 40}}\n",
            encoding="utf-8",
        )
        await super().boot()

    async def once(self) -> str:
        return await self.wish(slot="rule", look="library_once", address="library", source="dusk_rule")

    async def stream(self) -> None:
        await self.reserve()
        await self.answer(armed=True)

    async def restart(self) -> None:
        await self.kill_and_start()
        await self.boot()

    async def test_handed_before_a_stream(self) -> None:
        await self.once()
        self.assertEqual(self.calls.take(), [self.ONCE])
        await self.stream()
        await self.answer(armed=False)
        self.assertEqual(self.holder(SHELF), "dusk_rule")
        self.assertEqual(self.calls.take(), [])

    async def test_handed_during_a_stream(self) -> None:
        await self.stream()
        await self.once()
        self.assertEqual(self.calls.take(), [self.ONCE])
        await self.answer(armed=False)
        self.assertEqual(self.holder(SHELF), "dusk_rule")
        self.assertEqual(self.calls.take(), [])

    async def test_handed_between_a_streams_reserve_and_its_run(self) -> None:
        await self.reserve()
        await self.once()
        self.assertEqual(self.calls.take(), [])
        await self.answer(armed=True)
        self.assertEqual(self.calls.take(), [self.ONCE])
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), [])

    async def test_a_stream_that_never_ran(self) -> None:
        """The look waited for the shelf, so it goes out when the stream lets go, and once."""
        await self.reserve()
        await self.once()
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), [self.ONCE])
        await self.stream()
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), [])

    async def test_a_wish_that_ends_during_a_stream_leaves_the_picture(self) -> None:
        """The stream darkened the ceiling and the reading lamp. A look that may not go again left them as they were, so
        its wish's end takes nothing from them; the end of a wish whose look stood takes the light with it."""
        lit = {"brightness": 100, "color_mode": "color_temp", "color_temp_kelvin": 3000}
        picture = {"brightness": 100, "color_temp_kelvin": 3000}
        for look, back in (("library_once", on(LIBRARY[:2], picture)), ("warm_low", [])):
            for again in (False, True):
                with self.subTest(look, restart=again):
                    wish = await self.wish(slot="rule", look=look, address="library", source="dusk_rule")
                    for lamp in LIBRARY:
                        self.hass.states.async_set(lamp, "on", lit)
                    await self.reserve(darken="library", keep=True)
                    await self.answer(armed=True)
                    await self.call("release", id=wish)
                    await self.settle()
                    if again:
                        await self.restart()
                        for lamp in LIBRARY[:2]:
                            self.hass.states.async_set(lamp, "off")
                    self.calls.take()
                    await self.answer(armed=False)
                    self.assertEqual(self.calls.take(), back)

    async def test_the_picture_is_not_given_back_over_something_newer(self) -> None:
        """As above, and before the show ends someone or something else had the darkened lamps."""

        async def wish(slot: str, look: str, source: str) -> None:
            await self.call("release", id=await self.wish(slot=slot, look=look, address="library", source=source))

        async def lit() -> None:
            self.hass.states.async_set(LIBRARY[0], "on", {"brightness": 33})

        newer = {
            "a hand's off over the show": lambda: wish("hand", "off", "library_remote"),
            "a hand's off beneath the show": lambda: wish("hand", "off", "wall_dimmer"),
            "Away's off": lambda: wish("away", "off", "away_mode"),
            "a later look": lambda: wish("rule", "library_low_once", "stairs_motion"),
            "an off without a hold": lambda: self.call(
                "command", action="recall", look="off", address="library", source="library_remote"
            ),
            "the ceiling lit by a person": lit,
        }
        for (what, happens), ended, again in product(newer.items(), ("before", "during"), (False, True)):
            with self.subTest(what, wish_ended=ended, restart=again):
                rule = await self.wish(slot="rule", look="library_once", address="library", source="dusk_rule")
                if ended == "before":
                    await self.call("release", id=rule)
                for lamp in LIBRARY:
                    self.hass.states.async_set(lamp, "on", {"brightness": 100})
                await self.reserve(darken="library", keep=True)
                await self.answer(armed=True)
                if ended == "during":
                    await self.call("release", id=rule)
                await self.settle()
                await happens()
                await self.settle()
                before = [self.hass.states.get(lamp) for lamp in LIBRARY[:2]]
                if again:
                    await self.restart()
                    for state in before:
                        self.hass.states.async_set(state.entity_id, state.state, state.attributes)
                self.calls.take()
                await self.answer(armed=False)
                dark = LIBRARY[1:2] if happens is lit else []
                self.assertEqual(
                    [call[2]["entity_id"] for call in self.calls.take()], [[lamp] for lamp in dark], before
                )

    async def test_a_step_down_during_a_stream_leaves_the_dark_lamps_their_pictures(self) -> None:
        """It reaches the lit lamps alone: nothing came for those the stream darkened."""
        slots = self.config_dir / "lightdesk" / "slots.yaml"
        text = slots.read_text()
        self.assertIn("wall_dimmer: {slots: [hand]}", text)
        slots.write_text(
            text.replace("wall_dimmer: {slots: [hand]}", "wall_dimmer: {slots: [hand], regardless: [step]}")
        )
        await self.reload()
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, "on", {"brightness": 100})
        await self.reserve(darken="library", keep=True)
        await self.answer(armed=True)
        self.hass.states.async_set(LIBRARY[0], "on", {"brightness": 100})
        await self.settle()
        self.calls.take()
        await self.call(
            "command", action="step", step="quarter", direction="down", address="library", source="wall_dimmer"
        )
        await self.settle()
        self.assertEqual([call[2]["entity_id"] for call in self.calls.take()], [[LIBRARY[0], LIBRARY[2]]])
        await self.answer(armed=False)
        self.assertEqual([call[2]["entity_id"] for call in self.calls.take()], [[LIBRARY[1]]])

    async def test_the_end_of_a_hold(self) -> None:
        await self.once()
        self.calls.take()
        for address in ("library", "reading_lamp"):
            with self.subTest(address):
                hand = await self.wish(slot="hand", look="off", address=address, source="wall_dimmer")
                self.calls.take()
                await self.call("release", id=hand)
                await self.settle()
                self.assertEqual(self.holder("light.library_reading"), "dusk_rule")
                self.assertEqual(self.calls.take(), [])

    async def test_a_lamp_that_comes_back(self) -> None:
        await self.stream()
        await self.once()
        await self.answer(armed=False)
        self.calls.take()
        for lamp in LIBRARY:
            with self.subTest(lamp):
                self.hass.states.async_set(lamp, STATE_UNAVAILABLE)
                await self.settle()
                self.hass.states.async_set(lamp, "on", {"brightness": 90})
                await self.settle()
                self.assertEqual(self.calls.take(), [])

    async def test_a_reload_and_a_restart(self) -> None:
        """Also between the hand-in and the stream's end."""
        await self.stream()
        await self.once()
        self.calls.take()
        await self.reload()
        self.assertEqual(self.calls.take(), [])
        await self.restart()
        self.assertEqual(self.holder(SHELF), "show_player")
        self.assertEqual(self.calls.take(), [])
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), [])
        await self.reload()
        await self.restart()
        self.assertEqual(self.holder(SHELF), "dusk_rule")
        self.assertEqual(self.calls.take(), [])

    async def test_one_whose_lamps_were_held_goes_out_once(self) -> None:
        hand = await self.wish(slot="hand", look="off", address="reading_lamp", source="wall_dimmer")
        self.calls.take()
        await self.once()
        await self.restart()
        self.assertEqual(self.calls.take(), [])
        await self.call("release", id=hand)
        await self.settle()
        self.assertEqual(self.calls.take(), [self.ONCE])
        hand = await self.wish(slot="hand", look="off", address="reading_lamp", source="wall_dimmer")
        self.calls.take()
        await self.call("release", id=hand)
        await self.settle()
        self.assertEqual(self.calls.take(), [])

    async def test_one_whose_lamps_were_unreachable_goes_out_once(self) -> None:
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, STATE_UNAVAILABLE)
        await self.settle()
        await self.once()
        self.assertEqual(self.calls.take(), [])
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, "off")
            await self.settle()
        self.assertEqual(self.calls.take(), [self.ONCE])

    def level(self, lamp: str = SHELF) -> int:
        return self.hass.states.get(lamp).attributes["brightness"]

    async def low_once(self) -> None:
        """A look that may not go again and sets a level of its own."""
        await self.wish(slot="rule", look="library_low_once", address="library", source="dusk_rule")

    async def raised(self) -> str:
        """A hand sets the library to 255 and keeps the level."""
        hand = await self.wish(slot="hand", look="alarm_red", address="library", source="wall_dimmer", keep_level=True)
        self.assertEqual(self.level(), 255)
        return hand

    async def kept(self) -> str:
        """As `raised`, over a library lit at 90."""
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, "on", {"brightness": 90})
        await self.settle()
        return await self.raised()

    async def test_a_kept_level_that_a_stream_holds_back(self) -> None:
        """The look goes out beside the stream, and not again at its end: the shelf gets its own level all the same."""
        hand = await self.kept()
        await self.stream()
        await self.call("release", id=hand)
        await self.settle()
        self.calls.take()
        await self.once()
        self.assertEqual(self.calls.take()[0], self.ONCE)
        self.assertEqual(self.level(), 255)
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), [("light", "turn_on", {"brightness": 90, "entity_id": [SHELF]})])
        self.assertEqual(self.desk.levels, {})

    async def test_a_kept_level_over_a_look_that_went_out(self) -> None:
        """The hand's look ends over one that went out before it: each lamp gets its own level, and no look."""
        await self.once()
        hand = await self.kept()
        self.calls.take()
        await self.call("release", id=hand)
        await self.settle()
        self.assertEqual(
            self.calls.take(), [("light", "turn_on", {"brightness": 90, "entity_id": [lamp]}) for lamp in LIBRARY]
        )

    async def test_a_kept_level_over_a_look_with_a_level_of_its_own(self) -> None:
        """The hand kept the look's level, and the look does not go again: each lamp gets the level with the next look
        that sets none."""
        await self.low_once()
        hand = await self.raised()
        self.calls.take()
        await self.call("release", id=hand)
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        await self.wish(slot="rule", look="library_bright", address="library", source="dusk_rule")
        self.assertEqual(
            self.calls.take()[1:], [("light", "turn_on", {"brightness": 40, "entity_id": [lamp]}) for lamp in LIBRARY]
        )
        self.assertEqual(self.desk.levels, {})

    async def test_a_look_with_a_level_of_its_own_after_a_kept_level(self) -> None:
        """It goes out beside the stream that holds the shelf back: its level is the newer one, for the shelf too, also
        where the shelf reports nothing while it streams."""
        hand = await self.kept()
        await self.stream()
        await self.call("release", id=hand)
        await self.settle()
        self.assertEqual(list(self.desk.levels), LIBRARY)

        async def turn_on(call: ServiceCall) -> None:
            self.calls.made.append((call.domain, call.service, dict(call.data)))

        self.hass.services.async_register("light", "turn_on", turn_on)
        self.calls.take()
        await self.low_once()
        self.assertEqual(self.calls.take(), [("light", "turn_on", {"entity_id": LIBRARY, "brightness": 40})])
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), [])
        self.assertEqual(self.desk.levels, {})

    async def test_a_kept_level_of_a_lamp_a_person_switched_off(self) -> None:
        """The shelf is dark at the hand's end: what it was owed is over. It keeps the level a person lights it at."""
        await self.once()
        hand = await self.kept()
        self.hass.states.async_set(SHELF, "off")
        await self.settle()
        await self.call("release", id=hand)
        await self.settle()
        await self.call("command", action="recall", look="off", address="library", source="wall_dimmer")
        await self.settle()
        self.calls.take()
        self.hass.states.async_set(SHELF, "on", {"brightness": 33})
        await self.settle()
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), on(STAIRS, WARM_LOW))
        self.assertEqual(self.level(), 33)
        self.assertEqual(self.desk.levels, {})

    async def test_a_kept_level_of_a_lamp_that_comes_back_dark(self) -> None:
        """What it was owed is over in the store too."""
        await self.once()
        hand = await self.kept()
        self.hass.states.async_remove(SHELF)
        await self.settle()
        await self.call("release", id=hand)
        await self.settle()
        self.assertEqual(list(self.desk.levels), [SHELF])
        self.hass.states.async_set(SHELF, "off")
        await self.settle()
        self.assertEqual(self.desk.levels, {})
        await self.kill_and_start()
        await self.add_targets()
        self.lamps("on", brightness=33)
        self.looks()
        self.assertTrue(await self.setup_engine())
        await self.start()
        self.assertEqual(self.calls.take(), [])

    async def test_a_kept_level_under_a_kept_picture(self) -> None:
        """A stream darkens the library before it got its own level back, and kept the picture of the hand's: at its
        end each lamp gets that picture, and then its own level."""
        await self.once()
        hand = await self.kept()
        self.calls.refuse("light", "turn_on", len(LIBRARY))
        await self.call("release", id=hand)
        await self.settle()
        await self.reserve(darken="library", keep=True)
        await self.answer(armed=True)
        self.assertEqual([self.hass.states.get(lamp).state for lamp in LIBRARY[:2]], ["off", "off"])
        for key in list(self.desk.failures):
            self.desk._clear_failure(key)
        await self.answer(armed=False, restore=True)
        self.assertEqual([self.level(lamp) for lamp in LIBRARY[:2]], [90, 90])

    async def test_a_kept_level_waits_for_the_look(self) -> None:
        """The look waits for a stream's answer, and its bridge refuses it twice: the levels wait for the look."""
        hand = await self.kept()
        await self.once()
        await self.reserve()
        self.calls.take()
        await self.call("release", id=hand)
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        self.calls.refuse("hue", "activate_scene", 2)
        await self.answer(armed=True)
        self.assertEqual(self.calls.take(), [self.ONCE])
        for sent in ([self.ONCE], []):  # tried again at the next decision, then not before its time
            self.desk._decide()
            await self.settle()
            self.assertEqual(self.calls.take(), sent)
        for key in list(self.desk.failures):
            self.desk._clear_failure(key)
        self.desk._decide()
        await self.settle()
        self.assertEqual(
            self.calls.take(),
            [self.ONCE, *(("light", "turn_on", {"brightness": 90, "entity_id": [lamp]}) for lamp in LIBRARY[:2])],
        )

    async def test_a_change_from_outside_before_its_retry(self) -> None:
        """The scene is refused beside the stream and a person sets the ceiling: the stream's end does not send the
        scene over that."""
        await self.stream()
        self.calls.refuse("hue", "activate_scene")
        await self.once()
        self.assertEqual(self.calls.take(), [self.ONCE])
        person = Context(user_id="person_1")
        self.hass.states.async_set(LIBRARY[0], "on", {"brightness": 40}, context=person)
        await self.settle()
        await self.answer(armed=False)
        self.assertEqual(self.calls.take(), [])
