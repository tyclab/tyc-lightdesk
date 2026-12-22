"""What the engine says per room (its light state, its holder, its sent record) and a room in shadow, which is decided
and recorded and never sent to.

The example library's light states: alarm where the alarm's slot holds one of its lamps; away while the away mode is
on; show where a stream holds one of its lamps; quiet where a hand holds one of them in quiet hours; free otherwise.
"""

from __future__ import annotations

import asyncio
import itertools
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.components.recorder.db_schema import StateAttributes
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.tyc_lightdesk import DATA
from custom_components.tyc_lightdesk import engine as engine_module
from harness import EngineCase, put_home

STAIRS = ["light.stairs_upper", "light.stairs_lower"]
LIBRARY = ["light.library_ceiling", "light.library_reading", "light.library_shelf"]
SHELF = "light.library_shelf"
DIMMER = "event.stairs_dimmer_button_1"
REMOTE = "event.library_remote"
BEFORE = "2026-01-01T08:00:00.000+00:00"
STAIRS_ROW = "  stairs:\n    lamps: [light.stairs_upper, light.stairs_lower]\n"
LIBRARY_ROW = "    lamps: [light.library_ceiling, light.library_reading, light.library_shelf]\n"


class RecordCase(EngineCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        put_home(self.config_dir / "lightdesk")
        original = engine_module.CONFIRM
        engine_module.CONFIRM = 0.3
        self.addCleanup(setattr, engine_module, "CONFIRM", original)
        await self.start_home()

    async def start_home(self) -> None:
        await self.add_targets()
        self.lamps("off")
        self.looks()
        for control, kind in ((DIMMER, "short_release"), (REMOTE, "off")):
            self.hass.states.async_set(control, BEFORE, {"event_type": kind})
        for presence in ("binary_sensor.stairs_presence", "binary_sensor.library_presence"):
            self.hass.states.async_set(presence, "on")
        self.hass.states.async_set("input_boolean.away", "off")
        self.hass.states.async_set("input_boolean.quiet_hours", "off")
        self.assertTrue(await self.setup_engine())
        await self.start()

    @property
    def desk(self):
        return self.hass.data[DATA]

    async def wish(self, **data) -> str:
        answer = await self.call("wish", **data)
        await self.settle()
        return answer["id"]

    def entity(self, room: str, kind: str):
        return self.hass.states.get(f"sensor.{room}_light_{kind}")

    async def rooms(self, old: str, new: str) -> None:
        """The rooms' table changes, and the tables are reloaded."""
        rooms = self.config_dir / "lightdesk" / "rooms.yaml"
        text = rooms.read_text(encoding="utf-8")
        self.assertIn(old, text)
        rooms.write_text(text.replace(old, new), encoding="utf-8")
        await self.hass.services.async_call("tyc_lightdesk", "reload", blocking=True)
        await self.settle()

    def press(self, control: str, kind: str) -> None:
        self.hass.states.async_set(control, dt_util.utcnow().isoformat(timespec="milliseconds"), {"event_type": kind})


class LightStateTests(RecordCase):
    async def test_a_rule_reads_one_value(self) -> None:
        """The example home's modes in every combination: the library's light state reads the first state of its
        table that holds."""
        for alarm, away, stream, hand, quiet in itertools.product((False, True), repeat=5):
            with self.subTest(alarm=alarm, away=away, stream=stream, hand=hand, quiet=quiet):
                for wish_id in list(self.desk.wishes):
                    await self.call("release", id=wish_id)
                if self.desk.reservations:
                    await self.call("released", source="show_player", session="s1", arm="a1", armed=False)
                self.hass.states.async_set("input_boolean.away", "on" if away else "off")
                self.hass.states.async_set("input_boolean.quiet_hours", "on" if quiet else "off")
                if alarm:
                    await self.call("wish", slot="alarm", look="alarm_red", address="library", source="smoke_alarm")
                if stream:
                    await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area")
                if hand:
                    await self.call("wish", slot="hand", look="warm_low", address="library", source="library_remote")
                await self.settle()
                if alarm:
                    expected = "alarm"
                elif away:
                    expected = "away"
                elif stream:
                    expected = "show"
                elif hand and quiet:
                    expected = "quiet"
                else:
                    expected = "free"
                self.assertEqual(self.entity("library", "state").state, expected)

    async def test_a_mode_alone_moves_the_light_state(self) -> None:
        self.assertEqual(self.entity("library", "state").state, "free")
        self.hass.states.async_set("input_boolean.away", "on")
        await self.settle()
        self.assertEqual(self.entity("library", "state").state, "away")

    async def test_a_room_without_light_states(self) -> None:
        self.assertEqual(self.entity("stairs", "state").state, "unknown")


class HolderTests(RecordCase):
    async def test_the_library_during_a_stream(self) -> None:
        """The library's holder reads which lamps the stream has, which wish waits and for what."""
        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area")
        wish_id = await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        holder = self.entity("library", "holder")
        self.assertEqual(holder.state, "dusk_rule, show_player")
        reservation = self.desk.reservations["show_player"].id
        self.assertEqual(
            holder.attributes["lamps"][SHELF], {"id": reservation, "slot": "stream", "source": "show_player"}
        )
        self.assertEqual(
            holder.attributes["lamps"][LIBRARY[0]],
            {"id": wish_id, "slot": "rule", "source": "dusk_rule", "look": "library_dusk", "until": None},
        )
        whole = "its look goes out whole and waits for the others"
        self.assertEqual(
            holder.attributes["waits"],
            {
                wish_id: {
                    "source": "dusk_rule",
                    "look": "library_dusk",
                    "lamps": {
                        LIBRARY[0]: whole,
                        LIBRARY[1]: whole,
                        SHELF: "reserved by the stream of show_player (session s1, arm a1; no answer yet)",
                    },
                }
            },
        )
        self.assertEqual(self.calls.take(), [])

    async def test_a_look_that_is_gone(self) -> None:
        self.hass.states.async_remove("scene.library_bright")
        wish_id = await self.wish(slot="rule", look="library_bright", address="library", source="dusk_rule")
        self.assertEqual(self.entity("atelier", "holder").attributes["gone"], {})
        gone = self.entity("library", "holder").attributes["gone"]
        self.assertEqual(
            gone,
            {
                wish_id: {
                    "source": "dusk_rule",
                    "look": "library_bright",
                    "why": "scene.library_bright is gone",
                }
            },
        )

    async def test_a_look_that_comes_back_leaves_the_gone_looks(self) -> None:
        """The scene comes back unavailable: it is no longer gone, and the holder says so at once."""
        self.hass.states.async_remove("scene.library_bright")
        await self.wish(slot="rule", look="library_bright", address="library", source="dusk_rule")
        self.hass.states.async_set("scene.library_bright", STATE_UNAVAILABLE)
        await self.settle()
        self.assertEqual(self.entity("library", "holder").attributes["gone"], {})

    async def test_an_empty_room(self) -> None:
        holder = self.entity("atelier", "holder")
        self.assertEqual(holder.state, "none")
        self.assertEqual(holder.attributes["lamps"], {"light.atelier_board": None, "light.atelier_bench": None})

    async def test_a_large_room_stays_under_the_recorders_limit(self) -> None:
        """A room of 400 lamps, a wish that wins on them and one that waits on each: the holder's attributes stay
        small, and the record gives the whole holder."""
        lamps = [f"light.hall_{number:03}" for number in range(400)]
        for lamp in lamps:
            self.hass.states.async_set(lamp, "off")
        await self.rooms(STAIRS_ROW, STAIRS_ROW + f"  hall:\n    lamps: [{', '.join(lamps)}]\n")
        await self.wish(slot="hand", look="warm_low", address="hall", source="wall_dimmer")
        await self.wish(slot="rule", look="warm_low", address="hall", source="dusk_rule")
        holder = self.entity("hall", "holder")
        self.assertLess(len(json.dumps(dict(holder.attributes))), engine_module.ATTRIBUTES + 200)
        self.assertEqual(holder.attributes["sources"], {"wall_dimmer": {"lamps": 400, "looks": ["warm_low"]}})
        self.assertEqual([wait["lamps"] for wait in holder.attributes["waits"].values()], [400])
        whole = await self.call("record", room="hall")
        self.assertEqual(len(whole["holder"]["lamps"]), 400)
        self.assertEqual(len(next(iter(whole["holder"]["waits"].values()))["lamps"]), 400)

    async def test_many_waiting_wishes_are_counted(self) -> None:
        sources = "".join(f"  rule_{number:03}: {{slots: [rule]}}\n" for number in range(250))
        (self.config_dir / "lightdesk" / "more.yaml").write_text(f"sources:\n{sources}", encoding="utf-8")
        await self.hass.services.async_call("tyc_lightdesk", "reload", blocking=True)
        await self.wish(slot="alarm", look="alarm_red", address="stairs", source="smoke_alarm")
        for number in range(250):
            await self.call("wish", slot="rule", look="warm_low", address="stairs", source=f"rule_{number:03}")
        await self.settle()
        holder = self.entity("stairs", "holder")
        self.assertEqual(holder.attributes["waits"], 250)
        self.assertEqual(holder.attributes["sources"], {"smoke_alarm": {"lamps": 2, "looks": ["alarm_red"]}})

    async def test_the_sources_and_their_looks(self) -> None:
        """Every source that wins a lamp of the room, with its lamps' number and its looks; a stream has no look."""
        self.assertEqual(self.entity("library", "holder").attributes["sources"], {})
        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area")
        await self.wish(slot="rule", look="warm_low", address="library", source="dusk_rule")
        await self.wish(slot="hand", look="off", address="reading_lamp", source="wall_dimmer")
        self.assertEqual(
            self.entity("library", "holder").attributes["sources"],
            {
                "dusk_rule": {"lamps": 1, "looks": ["warm_low"]},
                "wall_dimmer": {"lamps": 1, "looks": ["off"]},
                "show_player": {"lamps": 1, "looks": []},
            },
        )
        # One source in two slots.
        slots = self.config_dir / "lightdesk" / "slots.yaml"
        text = slots.read_text(encoding="utf-8")
        slots.write_text(text.replace("away_mode: {slots: [away]}", "away_mode: {slots: [away, rule]}"), "utf-8")
        await self.hass.services.async_call("tyc_lightdesk", "reload", blocking=True)
        await self.wish(slot="away", look="alarm_red", address="reading_corner", source="away_mode")
        await self.wish(slot="rule", look="warm_low", address="library", source="away_mode")
        self.assertEqual(
            self.entity("library", "holder").attributes["sources"],
            {"away_mode": {"lamps": 3, "looks": ["warm_low", "alarm_red"]}},
        )

    async def test_the_holds_of_a_room(self) -> None:
        """A hold is named from its start to its end, also while the away mode wins over it, and in its room only."""
        self.assertEqual(self.entity("stairs", "holder").attributes["holds"], [])
        await self.wish(slot="away", look="warm_low", address="stairs", source="away_mode")
        self.press(DIMMER, "short_release")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "off", {})
        await self.settle()
        hold = next(wish for wish in self.desk.wishes.values() if wish.source == "wall_dimmer")
        named = {"source": "wall_dimmer", "start": hold.started.isoformat(), "end": None}
        stairs = self.entity("stairs", "holder")
        self.assertEqual((list(stairs.attributes["sources"]), stairs.attributes["holds"]), (["away_mode"], [named]))
        self.assertEqual(self.entity("library", "holder").attributes["holds"], [])
        self.assertAlmostEqual((dt_util.utcnow() - hold.started).total_seconds(), 0, delta=1)
        # The stairs read nobody: the end is known.
        self.hass.states.async_set("binary_sensor.stairs_presence", "off")
        await self.settle()
        named["end"] = hold.until.isoformat()
        self.assertEqual(self.entity("stairs", "holder").attributes["holds"], [named])
        self.assertEqual((await self.call("record", room="stairs"))["holder"]["holds"], [named])
        await self.call("release", id=hold.id)
        await self.settle()
        self.assertEqual(self.entity("stairs", "holder").attributes["holds"], [])

    def stored(self, room: str) -> dict:
        """The holder's attributes as Home Assistant's recorder stores them."""
        state = self.entity(room, "holder")
        changed = Event("state_changed", {"entity_id": state.entity_id, "old_state": None, "new_state": state})
        return json.loads(StateAttributes.shared_attrs_bytes_from_event(changed, None))

    async def test_a_held_room_of_38_lamps_names_each(self) -> None:
        """A hold on 22 lamps of two bridges, a scene of each bridge that waits for them, and a look on twelve accents:
        nothing is left out."""
        window, corridor, accents = (
            [f"light.hall_{part}_lamp_{number:02}" for number in range(count)]
            for part, count in {"window_ceiling": 14, "corridor_ceiling": 12, "accent_shelf": 12}.items()
        )
        lamps = window + corridor + accents
        parts = {"window": window, "corridor": corridor, "accents": accents, "held": (window + corridor)[2:24]}
        more = "sets:\n" + "".join(f"  hall_{part}: [{', '.join(ids)}]\n" for part, ids in parts.items())
        more += "looks:\n" + "".join(
            f"  hall_{part}_evening:\n    lamps: hall_{part}\n    scene: scene.hall_{part}_evening\n"
            for part in ("window", "corridor", "accents")
        )
        more += "sources:\n" + "".join(
            f"  hall_evening_{part}: {{slots: [rule]}}\n" for part in ("window", "corridor", "accents")
        )
        more += (
            "controls:\n  hall_off: {event: event.hall, press: turn, look: 'off', lamps: hall, held: hall_held, "
            "source: wall_dimmer, slot: hand, by: bridge, "
            "hold: {presence: binary_sensor.stairs_presence, clear: 600}}\n"
        )
        for lamp in lamps:
            self.hass.states.async_set(lamp, "off")
        for part in ("window", "corridor", "accents"):
            self.hass.states.async_set(f"scene.hall_{part}_evening", "unknown")
        self.hass.states.async_set("binary_sensor.stairs_presence", "off")
        (self.config_dir / "lightdesk" / "more.yaml").write_text(more, encoding="utf-8")
        await self.rooms(STAIRS_ROW, STAIRS_ROW + f"  hall:\n    lamps: [{', '.join(lamps)}]\n")
        await self.desk._hold(self.desk.tables.controls["hall_off"], tuple(parts["held"]))
        for part in ("window", "corridor", "accents"):
            await self.wish(
                slot="rule", look=f"hall_{part}_evening", address=f"hall_{part}", source=f"hall_evening_{part}"
            )
        whole = (await self.call("record", room="hall"))["holder"]
        self.assertEqual(
            (len(whole["lamps"]), [len(wait["lamps"]) for wait in whole["waits"].values()]), (38, [14, 12])
        )
        self.assertGreater(len(json.dumps(whole)), engine_module.ATTRIBUTES)
        self.assertEqual({key: self.stored("hall").get(key) for key in whole}, whole)

    async def test_a_holder_too_long_for_its_lamps_as_the_recorder_stores_it(self) -> None:
        """A hall of 400 lamps in 80 parts, each with a source and a hold of its own, beside 80 wishes that wait: the
        recorder stores the attributes, with every source, look and hold in them."""
        lamps = [f"light.hall_{number:03}" for number in range(400)]
        parts = {f"hall_part_{number:02}": lamps[number * 5 : number * 5 + 5] for number in range(80)}
        more = "sets:\n" + "".join(f"  {part}: [{', '.join(ids)}]\n" for part, ids in parts.items())
        more += "sources:\n" + "".join(f"  {part}_dimmer: {{slots: [hand]}}\n" for part in parts)
        more += "".join(f"  rule_{number:02}: {{slots: [rule]}}\n" for number in range(80))
        more += "controls:\n" + "".join(
            f"  {part}_off: {{event: event.{part}, press: turn, look: 'off', lamps: {part}, source: {part}_dimmer, "
            f"slot: hand, by: bridge, hold: {{presence: binary_sensor.stairs_presence, clear: 60}}}}\n"
            for part in parts
        )
        for lamp in lamps:
            self.hass.states.async_set(lamp, "off")
        self.hass.states.async_set("binary_sensor.stairs_presence", "off")
        (self.config_dir / "lightdesk" / "more.yaml").write_text(more, encoding="utf-8")
        await self.rooms(STAIRS_ROW, STAIRS_ROW + f"  hall:\n    lamps: [{', '.join(lamps)}]\n")
        for part in parts:
            await self.desk._hold(self.desk.tables.controls[f"{part}_off"], tuple(parts[part]))
        for number in range(80):
            await self.call("wish", slot="rule", look="warm_low", address="hall", source=f"rule_{number:02}")
        await self.settle()
        stored = self.stored("hall")
        self.assertNotIn("lamps", stored)
        self.assertEqual(stored["sources"], {f"{part}_dimmer": {"lamps": 5, "looks": ["off"]} for part in parts})
        self.assertEqual([hold["source"] for hold in stored["holds"]], [f"{part}_dimmer" for part in parts])
        self.assertEqual(stored["waits"], 80)

    async def test_a_wish_across_rooms_waits_in_each_room_for_its_own_lamps(self) -> None:
        await self.call("reserve", source="show_player", session="s1", arm="a1", address="show_area")
        wish_id = await self.wish(slot="rule", look="warm_low", address="show_area", source="dusk_rule")
        waits = self.entity("atelier", "holder").attributes["waits"]
        self.assertEqual(list(waits[wish_id]["lamps"]), ["light.atelier_board"])


class StartedTests(RecordCase):
    """A wish's start, read from its id."""

    async def started(self, wish_id: str) -> str | None:
        wishes = (await self.call("record", room="stairs"))["wishes"]
        return next(wish["started"] for wish in wishes if wish["id"] == wish_id)

    async def test_the_start_follows_home_assistants_clock(self) -> None:
        clock = datetime(2027, 3, 5, 6, 30, 0, 250000, tzinfo=UTC)
        with patch.object(dt_util, "utcnow", lambda: clock):
            wish_id = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
            renewed = clock = clock + timedelta(minutes=30)
            self.assertEqual(await self.started(wish_id), "2027-03-05T06:30:00.250000+00:00")
            wish_id = await self.wish(slot="rule", look="off", address="stairs", source="stairs_motion")
        self.assertEqual(await self.started(wish_id), renewed.isoformat())

    async def test_a_hold_stored_by_an_earlier_release(self) -> None:
        """The store as release 0.2.3 wrote it: the hold has its start, and the store keeps its form."""
        store = json.loads((Path(__file__).parent / "stores" / "v0.2.3.json").read_text(encoding="utf-8"))
        hold = store["data"]["wishes"][0]
        await self.kill_and_start()
        storage = self.config_dir / ".storage" / "tyc_lightdesk.wishes"
        storage.write_text(json.dumps(store), encoding="utf-8")
        await self.start_home()
        self.assertEqual(await self.started(hold["id"]), "2026-12-22T17:05:11.250000+00:00")
        self.assertEqual(
            self.entity("stairs", "holder").attributes["holds"],
            [{"source": "wall_dimmer", "start": "2026-12-22T17:05:11.250000+00:00", "end": None}],
        )
        written = json.loads(storage.read_text(encoding="utf-8"))
        self.assertEqual((written["version"], set(written["data"])), (store["version"], set(store["data"])))
        self.assertEqual(written["data"]["wishes"], [hold])


class SentTests(RecordCase):
    async def test_the_stairs_sent_record(self) -> None:
        wish_id = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        sent = self.entity("stairs", "sent")
        record = sent.attributes["Stairs network"]
        self.assertEqual(record["answer"], "sent")
        self.assertEqual(record["calls"], ["light.turn_on light.stairs_lower"])
        self.assertEqual(record["by"], f"wish {wish_id} of stairs_motion")
        self.assertEqual(sent.state, dt_util.parse_datetime(record["time"]).replace(microsecond=0).isoformat())
        self.assertEqual(self.entity("library", "sent").state, "unknown")

    async def test_two_targets_of_one_name(self) -> None:
        """Two boards that share their entry's title, each in the cellar: each keeps its last send, and the room's
        time is that of the later one."""
        registry = er.async_get(self.hass)
        entries = []
        for number, lamp in enumerate(("light.cellar_left", "light.cellar_right")):
            entry = config_entries.ConfigEntry(
                data={},
                discovery_keys=MappingProxyType({}),
                domain="wled",
                minor_version=1,
                options=None,
                source=config_entries.SOURCE_IGNORE,
                subentries_data=None,
                title="Cellar strip",
                unique_id=f"cellar-{number}",
                version=1,
            )
            await self.hass.config_entries.async_add(entry)
            registry.async_get_or_create("light", "wled", lamp, suggested_object_id=lamp[6:], config_entry=entry)
            self.hass.states.async_set(lamp, "off")
            entries.append(entry.entry_id)
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "sets:\n  cellar_left: [light.cellar_left]\n  cellar_right: [light.cellar_right]\n", encoding="utf-8"
        )
        await self.rooms(STAIRS_ROW, STAIRS_ROW + "  cellar:\n    lamps: [light.cellar_left, light.cellar_right]\n")
        await self.wish(slot="rule", look="warm_low", address="cellar_left", source="dusk_rule")
        await self.wish(slot="rule", look="warm_low", address="cellar_right", source="stairs_motion")
        await asyncio.sleep(1.1)
        self.calls.refuse("light", "turn_on")
        await self.wish(slot="hand", look="alarm_red", address="cellar_left", source="wall_dimmer")
        sent = self.entity("cellar", "sent")
        left, right = (sent.attributes[f"Cellar strip ({entry})"] for entry in entries)
        self.assertEqual((left["answer"], right["answer"]), ("refused", "sent"))
        self.assertEqual(sent.state, dt_util.parse_datetime(left["time"]).replace(microsecond=0).isoformat())

    async def test_a_large_room_sent_record_stays_under_the_recorders_limit(self) -> None:
        """400 lamps without a bridge, each its own target: the entity keeps the latest sends that fit; the record
        gives them all."""
        lamps = [f"light.hall_{number:03}" for number in range(400)]
        for lamp in lamps:
            self.hass.states.async_set(lamp, "off")
        await self.rooms(STAIRS_ROW, STAIRS_ROW + f"  hall:\n    lamps: [{', '.join(lamps)}]\n")
        await self.wish(slot="hand", look="warm_low", address="hall", source="wall_dimmer")
        attributes = dict(self.entity("hall", "sent").attributes)
        self.assertLess(len(json.dumps(attributes)), engine_module.ATTRIBUTES + 200)
        whole = (await self.call("record", room="hall"))["sent"]
        self.assertEqual(len(whole), 400)
        latest = sorted(whole, key=lambda name: whole[name]["time"])[-1]
        self.assertIn(latest, attributes)

    async def test_a_refused_send_reads_refused(self) -> None:
        self.calls.refuse("light", "turn_on")
        await self.wish(slot="rule", look="warm_low", address="board", source="dusk_rule")
        record = self.entity("atelier", "sent").attributes["Atelier board"]
        self.assertEqual((record["answer"], record["why"]), ("refused", "light.turn_on: the device refused the call"))
        entries = (await self.call("record", room="atelier"))["record"]
        self.assertEqual([entry["kind"] for entry in entries], ["refused"])


class ShadowTests(RecordCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.rooms(STAIRS_ROW, STAIRS_ROW + "    shadow: true\n")

    async def test_the_stairs_in_shadow(self) -> None:
        """The record holds the calls the engine would send; no stairs lamp gets a call from the engine."""
        await self.wish(slot="rule", look="atelier_tide", address="board", source="dusk_rule")
        self.calls.take()
        wish_id = await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), [])
        holder = self.entity("stairs", "holder")
        self.assertEqual(holder.state, "stairs_motion")
        self.assertTrue(holder.attributes["shadow"])
        entries = (await self.call("record", room="stairs"))["record"]
        self.assertEqual(
            [(entry["kind"], entry["calls"], entry["by"]) for entry in entries],
            [("shadow", [f"light.turn_on {lamp}"], f"wish {wish_id} of stairs_motion") for lamp in STAIRS],
        )
        self.assertEqual(self.entity("stairs", "sent").state, "unknown")

    async def test_the_record_names_the_look_and_its_values(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await self.wish(slot="hand", look="alarm_red", address="stairs", source="wall_dimmer")
        entries = (await self.call("record", room="stairs"))["record"]
        self.assertEqual(
            [(entry["look"], entry["data"]) for entry in entries],
            [("warm_low", [{"brightness": 60, "color_temp_kelvin": 2400}])] * 2
            + [("alarm_red", [{"brightness": 255, "rgb_color": (255, 0, 0)}])] * 2,
        )

    async def test_action_calls_to_lamps_in_shadow_go_nowhere(self) -> None:
        """Action calls for the stairs that name no stairs lamp by itself: a group, an area, an id in the data, all
        lamps. None goes out; each is recorded for both stairs lamps."""
        targets = {
            "group": "target: {entity_id: light.stairs_group}",
            "area": "target: {area_id: stairs}",
            "data": "data: {entity_id: light.stairs_upper}",
            "all": "target: {entity_id: all}",
        }
        looks = "".join(
            f"  stairs_{name}:\n    lamps: stairs\n    actions:\n      - action: light.turn_on\n        {target}\n"
            for name, target in targets.items()
        )
        (self.config_dir / "lightdesk" / "more.yaml").write_text(f"looks:\n{looks}", encoding="utf-8")
        await self.hass.services.async_call("tyc_lightdesk", "reload", blocking=True)
        for name in targets:
            await self.wish(slot="rule", look=f"stairs_{name}", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), [])
        entries = (await self.call("record", room="stairs"))["record"]
        self.assertEqual(
            [(entry["look"], entry["lamps"]) for entry in entries], [(f"stairs_{name}", STAIRS) for name in targets]
        )

    async def test_an_area_call_in_shadow_reads_as_on(self) -> None:
        """A call that lights the stairs by their area: the dimmer's off right after it is a hand's."""
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "looks:\n  stairs_area:\n    lamps: stairs\n    actions:\n      - action: light.turn_on\n"
            "        target: {area_id: stairs}\n",
            encoding="utf-8",
        )
        await self.hass.services.async_call("tyc_lightdesk", "reload", blocking=True)
        await self.wish(slot="rule", look="stairs_area", address="stairs", source="stairs_motion")
        self.press(DIMMER, "short_release")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "off", {})
        await self.settle()
        self.assertIn("wall_dimmer", [wish.source for wish in self.desk.wishes.values()])

    async def test_what_the_lamps_report_beside_it(self) -> None:
        self.hass.states.async_set(STAIRS[0], "on", {"brightness": 90})
        await self.settle()
        entries = (await self.call("record", room="stairs"))["record"]
        self.assertEqual(
            [(entry["kind"], entry["lamps"], entry["state"], entry["brightness"]) for entry in entries],
            [("report", [STAIRS[0]], "on", 90)],
        )

    async def test_a_command_in_shadow(self) -> None:
        await self.call("command", action="toggle", address="stairs", source="wall_dimmer")
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        entry = (await self.call("record", room="stairs"))["record"][-1]
        self.assertEqual(
            (entry["kind"], entry["calls"]), ("shadow", ["light.turn_on light.stairs_upper light.stairs_lower"])
        )

    async def test_a_scene_for_a_room_in_shadow(self) -> None:
        await self.rooms(LIBRARY_ROW, LIBRARY_ROW + "    shadow: true\n")
        await self.wish(slot="rule", look="library_dusk", address="library", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])
        entry = (await self.call("record", room="library"))["record"][-1]
        self.assertEqual(entry["calls"], ["hue.activate_scene scene.library_dusk"])

    async def test_a_set_across_a_room_in_shadow_and_one_that_is_not(self) -> None:
        """A call to the library's reading lamp and the atelier's bench, both on the library's bridge: the bench gets
        it, the reading lamp's share is recorded."""
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "sets:\n  workbench: [light.library_reading, light.atelier_bench]\n", encoding="utf-8"
        )
        await self.rooms(LIBRARY_ROW, LIBRARY_ROW + "    shadow: true\n")
        await self.call("command", action="toggle", address="workbench", source="wall_dimmer")
        await self.settle()
        self.assertEqual(self.calls.take(), [("light", "turn_on", {"entity_id": ["light.atelier_bench"]})])
        entry = (await self.call("record", room="library"))["record"][-1]
        self.assertEqual((entry["kind"], entry["calls"]), ("shadow", ["light.turn_on light.library_reading"]))
        self.assertEqual(self.entity("library", "sent").state, "unknown")
        bridge = self.entity("atelier", "sent").attributes["Library bridge"]
        self.assertEqual(bridge["calls"], ["light.turn_on light.atelier_bench"])

    async def test_a_call_that_names_no_lamp_in_shadow_is_not_recorded_there(self) -> None:
        """The toggle switches off the lit bench of the workbench; the reading lamp in shadow is off and named by no
        call."""
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "sets:\n  workbench: [light.library_reading, light.atelier_bench]\n", encoding="utf-8"
        )
        await self.rooms(LIBRARY_ROW, LIBRARY_ROW + "    shadow: true\n")
        self.hass.states.async_set("light.atelier_bench", "on", {"brightness": 150})
        await self.call("command", action="toggle", address="workbench", source="wall_dimmer")
        await self.settle()
        self.assertEqual(self.calls.take(), [("light", "turn_off", {"entity_id": ["light.atelier_bench"]})])
        self.assertEqual((await self.call("record", room="library"))["record"], [])

    async def test_a_look_that_goes_out_whole_across_a_room_in_shadow(self) -> None:
        """An action call for the show area, whose shelf is in shadow: it goes to neither lamp and is recorded in both
        rooms. Once the library leaves shadow, it goes out, though its look may not go out again."""
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "looks:\n  show_wave:\n    lamps: show_area\n    again: false\n    actions:\n"
            "      - action: rest_command.atelier_board\n        data: {body: 'on'}\n",
            encoding="utf-8",
        )
        await self.rooms(LIBRARY_ROW, LIBRARY_ROW + "    shadow: true\n")
        await self.wish(slot="rule", look="show_wave", address="show_area", source="dusk_rule")
        self.assertEqual(self.calls.take(), [])
        entry = (await self.call("record", room="atelier"))["record"][-1]
        self.assertEqual((entry["kind"], entry["rooms"]), ("shadow", ["atelier", "library"]))
        await self.rooms(LIBRARY_ROW + "    shadow: true\n", LIBRARY_ROW)
        self.assertEqual(self.calls.take(), [("rest_command", "atelier_board", {"body": "on"})])

    async def test_a_call_in_shadow_counts_no_more_once_the_room_is_out(self) -> None:
        """The stairs leave shadow right after an off in shadow; a rule lights them, and the dimmer's off is a
        hand's."""
        await self.wish(slot="rule", look="off", address="stairs", source="stairs_motion")
        await self.rooms(STAIRS_ROW + "    shadow: true\n", STAIRS_ROW)
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.press(DIMMER, "short_release")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "off", {})
        await self.settle()
        self.assertIn("wall_dimmer", [wish.source for wish in self.desk.wishes.values()])

    async def test_a_room_moves_and_moves_back(self) -> None:
        """Out of shadow by a reload: what was decided in shadow counts as shown, nothing goes out; the next wish
        does. Back into shadow: nothing goes out again."""
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        await self.rooms(STAIRS_ROW + "    shadow: true\n", STAIRS_ROW)
        self.assertEqual(self.calls.take(), [])
        self.assertFalse(self.entity("stairs", "holder").attributes["shadow"])
        await self.wish(slot="rule", look="off", address="stairs", source="stairs_motion")
        self.assertEqual(len(self.calls.take()), 2)
        await self.rooms(STAIRS_ROW, STAIRS_ROW + "    shadow: true\n")
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.assertEqual(self.calls.take(), [])

    async def test_a_report_that_matches_a_call_in_shadow_takes_no_hold(self) -> None:
        """The engine would have switched the stairs off when the dimmer's press comes: the lamps' off is no hand."""
        await self.wish(slot="rule", look="off", address="stairs", source="stairs_motion")
        with self.assertLogs("custom_components.tyc_lightdesk", "INFO") as logs:
            self.press(DIMMER, "short_release")
            for lamp in STAIRS:
                self.hass.states.async_set(lamp, "off", {})
            await self.settle()
        self.assertNotIn("wall_dimmer", [wish.source for wish in self.desk.wishes.values()])
        self.assertIn("its lamps report what the engine would have sent in shadow; no hold", logs.output[-1])

    async def test_a_press_in_shadow_takes_its_hold(self) -> None:
        """A press whose report no call in shadow explains takes its hold, also where the engine's own recall of the
        press went only into the record."""
        self.hass.states.async_set(LIBRARY[0], "on", {"brightness": 100})
        await self.rooms(LIBRARY_ROW, LIBRARY_ROW + "    shadow: true\n")
        self.press(REMOTE, "off")
        await self.settle()
        self.assertEqual(self.calls.take(), [])
        for lamp in LIBRARY:
            self.hass.states.async_set(lamp, "off", {})
        await self.settle()
        self.assertIn("library_remote", [wish.source for wish in self.desk.wishes.values()])

    async def test_a_call_in_shadow_for_another_state_does_not_count(self) -> None:
        await self.wish(slot="rule", look="warm_low", address="stairs", source="stairs_motion")
        self.press(DIMMER, "short_release")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "off", {})
        await self.settle()
        self.assertIn("wall_dimmer", [wish.source for wish in self.desk.wishes.values()])

    async def test_a_call_in_shadow_long_ago_does_not_count(self) -> None:
        original = engine_module.RECENT
        engine_module.RECENT = 0.1
        self.addCleanup(setattr, engine_module, "RECENT", original)
        await self.wish(slot="rule", look="off", address="stairs", source="stairs_motion")
        await asyncio.sleep(0.2)
        self.press(DIMMER, "short_release")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "off", {})
        await self.settle()
        self.assertIn("wall_dimmer", [wish.source for wish in self.desk.wishes.values()])


class ReloadTests(RecordCase):
    async def test_a_room_comes_and_goes(self) -> None:
        self.hass.states.async_set("light.cellar_ceiling", "off")
        await self.rooms(STAIRS_ROW, STAIRS_ROW + "  cellar:\n    lamps: [light.cellar_ceiling]\n")
        self.assertEqual(self.entity("cellar", "holder").state, "none")
        await self.rooms("  cellar:\n    lamps: [light.cellar_ceiling]\n", "")
        for kind in ("state", "holder", "sent"):
            self.assertIsNone(self.entity("cellar", kind))
        self.assertEqual(self.entity("stairs", "holder").state, "none")

    async def test_a_room_that_comes_back_has_sent_nothing(self) -> None:
        self.hass.states.async_set("light.cellar_ceiling", "off")
        cellar = "  cellar:\n    lamps: [light.cellar_ceiling]\n"
        await self.rooms(STAIRS_ROW, STAIRS_ROW + cellar)
        await self.wish(slot="rule", look="warm_low", address="cellar", source="dusk_rule")
        self.assertNotEqual(self.entity("cellar", "sent").state, "unknown")
        await self.rooms(cellar, "")
        await self.rooms(STAIRS_ROW, STAIRS_ROW + cellar)
        self.assertEqual(self.entity("cellar", "sent").state, "unknown")

    async def test_a_reload_changes_the_light_states(self) -> None:
        self.hass.states.async_set("input_boolean.quiet_hours", "on")
        await self.rooms(
            "      - {state: free}\n",
            "      - {state: hushed, while: \"{{ is_state('input_boolean.quiet_hours', 'on') }}\"}\n"
            "      - {state: free}\n",
        )
        self.assertEqual(self.entity("library", "state").state, "hushed")

    async def test_holder_exposes_hold_until_and_unreachable_look_entity_and_unique_ids(self) -> None:
        # 1. Room sensors have unique_id, and removing a room removes its registry entries too.
        registry = er.async_get(self.hass)
        for kind in ("state", "holder", "sent"):
            self.assertEqual(
                registry.async_get_entity_id("sensor", "tyc_lightdesk", f"tyc_lightdesk_stairs_{kind}"),
                f"sensor.stairs_light_{kind}",
            )
        self.hass.states.async_set("light.cellar_ceiling", "off")
        await self.rooms(STAIRS_ROW, STAIRS_ROW + "  cellar:\n    lamps: [light.cellar_ceiling]\n")
        self.assertIsNotNone(registry.async_get_entity_id("sensor", "tyc_lightdesk", "tyc_lightdesk_cellar_holder"))
        await self.rooms("  cellar:\n    lamps: [light.cellar_ceiling]\n", "")
        self.assertIsNone(registry.async_get_entity_id("sensor", "tyc_lightdesk", "tyc_lightdesk_cellar_holder"))

        # 2. Hold expiry (until), look, presence and clear are exposed in holder and record for rollback.
        self.press(DIMMER, "short_release")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "off", {})
        await self.settle()
        self.hass.states.async_set("binary_sensor.stairs_presence", "off")
        await self.settle()
        winner = self.entity("stairs", "holder").attributes["lamps"][STAIRS[0]]
        self.assertEqual((winner["source"], winner["look"], winner["clear"]), ("wall_dimmer", "off", 600.0))
        self.assertEqual(winner["presence"], "binary_sensor.stairs_presence")
        remaining = (dt_util.parse_datetime(winner["until"]) - dt_util.utcnow()).total_seconds()
        self.assertGreater(remaining, 590.0)
        rec = await self.call("record", room="stairs")
        self.assertEqual(rec["wishes"][0]["until"], winner["until"])

        # 3. B7: an unavailable scene entity appears in holder.waits with its reason.
        self.hass.states.async_set("scene.library_bright", STATE_UNAVAILABLE)
        bright = await self.wish(slot="rule", look="library_bright", address="library", source="dusk_rule")
        waits = self.entity("library", "holder").attributes["waits"]
        self.assertEqual(waits[bright]["lamps"][LIBRARY[0]], "Home Assistant cannot reach scene.library_bright")
        self.hass.states.async_set("scene.library_bright", "unknown")
        await self.settle()
        self.assertEqual(self.entity("library", "holder").attributes["waits"], {})

    async def test_shadow_observed_calls_deduplicated_reports_eviction_and_clear(self) -> None:
        from homeassistant.core import Context

        await self.rooms(STAIRS_ROW, STAIRS_ROW + "    shadow: true\n")
        await self.call("record", clear=True)

        # Outside service call targeting a shadow lamp is captured with context metadata.
        ctx = Context(user_id="u1", parent_id="p1")
        await self.hass.services.async_call(
            "light", "turn_on", {"entity_id": STAIRS[0], "brightness": 77}, blocking=True, context=ctx
        )
        await self.settle()
        # Repeated identical state reports are deduplicated to one report entry.
        for extra in ({"brightness": 77, "a": 1}, {"brightness": 77, "a": 2}, {"brightness": 77, "a": 3}):
            self.hass.states.async_set(STAIRS[0], "on", extra, force_update=True)
        await self.settle()

        rec = await self.call("record", room="stairs", clear=True)
        observed = [e for e in rec["record"] if e["kind"] == "observed_call"]
        reports = [e for e in rec["record"] if e["kind"] == "report" and e["lamps"] == [STAIRS[0]]]
        self.assertEqual(len(observed), 1)
        self.assertEqual(
            (observed[0]["domain"], observed[0]["action"], observed[0]["context_id"], observed[0]["parent_id"]),
            ("light", "turn_on", ctx.id, "p1"),
        )
        self.assertEqual(len(reports), 1)
        self.assertEqual((await self.call("record", room="stairs"))["record"], [])

        # Action look turning off via JSON {"on": false} in shadow records STATE_OFF in would.
        (self.config_dir / "lightdesk" / "more.yaml").write_text(
            "looks:\n  stairs_json_off:\n    lamps: stairs\n    actions:\n"
            "      - action: rest_command.atelier_board\n        data: {body: '{\"on\": false}'}\n",
            encoding="utf-8",
        )
        await self.hass.services.async_call("tyc_lightdesk", "reload", blocking=True)
        await self.wish(slot="rule", look="stairs_json_off", address="stairs", source="stairs_motion")
        self.press(DIMMER, "short_release")
        for lamp in STAIRS:
            self.hass.states.async_set(lamp, "off", {})
        await self.settle()
        self.assertNotIn("wall_dimmer", [w.source for w in self.desk.wishes.values()])

        # Ring buffer cap is 2000 and tracks evicted count past 2000.
        self.assertEqual(engine_module.RECORD, 2000)
        for i in range(2005):
            self.desk._append_record({"kind": "probe", "rooms": ["stairs"], "n": i})
        over = await self.call("record")
        self.assertEqual(len(over["record"]), 2000)
        self.assertGreaterEqual(over["evicted"], 5)

    async def test_shadow_observed_calls_resolve_light_groups_devices_and_registry_areas(self) -> None:
        """F11: outside service calls targeting an HA light group, a device_id or a registry area_id in shadow are
        recorded in observed_call with the resolved room lamps."""
        from homeassistant.helpers import area_registry as ar
        from homeassistant.helpers import device_registry as dr

        await self.rooms(STAIRS_ROW, STAIRS_ROW + "    shadow: true\n")
        await self.call("record", clear=True)

        # 1. Light group entity expanding to STAIRS.
        self.hass.states.async_set("light.stairs_zone", "off", {"entity_id": list(STAIRS)})
        await self.hass.services.async_call("light", "turn_on", {"entity_id": "light.stairs_zone"}, blocking=True)

        # 2. Device target and registry area target (with an area id distinct from the room key "stairs").
        area_reg = ar.async_get(self.hass)
        stairwell_area = area_reg.async_create("Upper Stairwell")
        dev_reg = dr.async_get(self.hass)
        entry_id = er.async_get(self.hass).async_get(STAIRS[0]).config_entry_id
        device = dev_reg.async_get_or_create(config_entry_id=entry_id, identifiers={("zha", "stairs-upper-dev")})
        dev_reg.async_update_device(device.id, area_id=stairwell_area.id)
        er.async_get(self.hass).async_update_entity(STAIRS[0], device_id=device.id)

        await self.hass.services.async_call("light", "turn_off", {"device_id": device.id}, blocking=True)
        await self.hass.services.async_call("light", "turn_on", {"area_id": stairwell_area.id}, blocking=True)
        await self.settle()

        rec = await self.call("record", room="stairs", clear=True)
        observed = [e for e in rec["record"] if e["kind"] == "observed_call"]
        self.assertEqual(len(observed), 3)
        self.assertEqual(observed[0]["lamps"], list(STAIRS))
        self.assertEqual(observed[1]["lamps"], [STAIRS[0]])
        self.assertEqual(observed[1]["target"], {"device_id": [device.id]})
        self.assertEqual(observed[2]["lamps"], [STAIRS[0]])
        self.assertEqual(observed[2]["target"], {"area_id": [stairwell_area.id]})
