"""A home's tables: read from one folder and checked whole.

Every `*.yaml` file directly in the folder is read, in name order. Each holds sections (rooms, sets, slots, sources,
looks, steps, uptimes, controls); a section may be split over files, a name may stand in one file only, and `slots`
in one file. The tables are refused whole, with every reason, if any check fails. Whether a scene, a select or an
action exists in Home Assistant is not checked here: that changes at run time.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

import voluptuous as vol
import yaml
from homeassistant.helpers import config_validation as cv

SECTIONS = ("rooms", "sets", "slots", "sources", "looks", "steps", "uptimes", "controls")
KINDS = ("scene", "preset", "values", "actions")
COLOURS = ("color_temp_kelvin", "hs_color", "rgb_color", "rgbw_color", "rgbww_color", "xy_color")
NAME = re.compile(r"^[a-z][a-z0-9_]*$")


class TablesError(Exception):
    """The tables were refused; `reasons` holds every reason."""

    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


@dataclass(frozen=True)
class Look:
    name: str
    kind: str
    """One of KINDS."""
    body: Any
    """The scene's entity id; the preset's select and option; the values; or the action calls, templates kept."""
    lamps: str | None
    """The address the look changes; None for values that set the lamps their wish names."""
    split: bool
    """Whether the look may be sent lamp by lamp."""
    again: bool
    """Whether the look may be sent again."""
    dynamic: bool | None = None
    transition: float | None = None


@dataclass(frozen=True)
class Step:
    name: str
    amount: dict[str, int]
    """Per technology (the integration that provides the lamp), the brightness a step adds or takes; `default` for
    every other technology."""
    up: str
    """Which lamps a step up reaches: `lit`, or `all` the lamps of its address. A step down reaches the lit ones."""
    floor: int
    """The lowest brightness a step down leaves; 0 lets it go off."""


@dataclass(frozen=True)
class Control:
    """A row of the control table: a press of a control, what it causes on which lamps, and whether it holds them."""

    name: str
    event: str
    """The control's event entity."""
    press: str
    """The kind of press: the event's type."""
    look: str
    lamps: str
    source: str
    slot: str
    by: str
    """Who carries a press of the control out: its own `bridge`, or the `engine`."""
    held: str
    """The lamps the hold covers: `lamps`, or a part of them."""
    card: bool
    """Whether a card, or any other control, asks the same press through the engine."""
    presence: str | None
    """The hold's sensor of someone in the room; None for a press that takes no hold."""
    clear: float | None
    """Seconds after the presence read nobody at which the hold ends."""


@dataclass(frozen=True)
class LightState:
    """A row of a room's light states: the state holds where its slot holds a lamp of the room and its condition
    renders true; a row without either always holds."""

    name: str
    slot: str | None
    condition: str | None


@dataclass(frozen=True)
class HandOff:
    """A room's fallback hold when its lit lamps report turning off from outside the engine."""

    room: str
    lamps: str
    """The lamps whose off starts the hold once all of them are off: the room, or a part of it."""
    held: str
    """The lamps the hold covers: `lamps`, or a part of them."""
    slot: str
    source: str
    look: str
    presence: str
    clear: float
    until_lit: bool = False
    """Whether a lamp of `lamps` that goes from off to on ends every hold on them. No signal's blink does, nor a lamp
    that comes back lit."""


@dataclass(frozen=True)
class Follow:
    """A room's rule row: the room is lit while someone is read in it, and goes dark its time after."""

    room: str
    slot: str
    source: str
    starts: tuple[str, ...]
    """The sensors whose turning on lights the dark room."""
    presence: str
    """The sensor of someone in the room: while it reads on at the room's end, or has no reading, the time counts
    again."""
    look: str
    """A look's name, or a template that gives one; a name that is no look for the room lets the row rest."""
    clear: str
    """A template of the seconds from a start or an edge of the row's sensors to the room's end, read each time the
    end is set."""
    off: str
    """The look the engine recalls at the room's end."""
    hands: tuple[str, ...] = ()
    """Controls whose press hands the room back: the row's wish ends."""
    unless: str | None = None
    """A sensor that, while on, keeps a start from lighting the room."""
    arrive: bool = False
    """Whether the look's coming is a start where the room reads someone."""


@dataclass(frozen=True)
class Tables:
    rooms: dict[str, tuple[str, ...]]
    sets: dict[str, tuple[str, ...]]
    slots: tuple[str, ...]
    """Highest first."""
    sources: dict[str, tuple[str, ...]]
    """The slots each source may wish in."""
    regardless: dict[str, tuple[str, ...]]
    """Per source, the commands that act on a lamp whatever slot holds it, a stream's included."""
    looks: dict[str, Look]
    steps: dict[str, Step] = field(default_factory=dict)
    uptimes: dict[str, str] = field(default_factory=dict)
    """Per address, a sensor of its lamps' uptime in seconds: when it falls, the lamps rebooted."""
    controls: dict[str, Control] = field(default_factory=dict)
    over_stream: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """Per source, the looks whose wishes win on a lamp a stream holds."""
    beside: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """Per source, the technologies whose lamps, while the source's stream runs on them, let a look that goes out
    whole pass beside them: the device ignores the look's call there."""
    states: dict[str, tuple[LightState, ...]] = field(default_factory=dict)
    """Per room, its light states, the first that holds first."""
    shadow: frozenset[str] = frozenset()
    """The rooms in shadow: decided and recorded, never sent to."""
    hand_offs: dict[str, HandOff] = field(default_factory=dict)
    """Per room that names one, the hold started when its lit lamps report off from outside."""
    groups: dict[str, str] = field(default_factory=dict)
    """Per room that names one, the light entity that holds its lamps (a bridge's room or zone, a light group): a toggle
    or a relative step that reaches the whole room goes to it in one call."""
    follows: dict[str, Follow] = field(default_factory=dict)
    """Per room that names one, its rule row."""

    def room_of(self, lamp: str) -> str | None:
        return next((room for room, lamps in self.rooms.items() if lamp in lamps), None)

    def lamps(self, address: str) -> tuple[str, ...] | None:
        """The lamps of a room or a set; None for anything else."""
        if address in self.rooms:
            return self.rooms[address]
        return self.sets.get(address)

    def no_address(self, address: str) -> str | None:
        """Why this is no address, or None. A single lamp is addressed by a set that holds it."""
        if self.lamps(address) is not None:
            return None
        if "." in address:
            return f"{address!r} is a lamp's entity, no address: name a set that holds it"
        return f"no room or set is named {address!r}"


def _name(value: Any) -> str:
    if isinstance(value, bool):
        raise vol.Invalid(f"{value!r} is no name: YAML reads on, off, yes and no as true or false; quote the name")
    if not isinstance(value, str) or not NAME.match(value):
        raise vol.Invalid(f"{value!r} is no name: lower-case letters, digits and underscores, starting with a letter")
    return value


def _entity(domain: str) -> Callable[[Any], str]:
    return vol.All(cv.entity_id, cv.entity_domain(domain))


def _numbers(*ranges: tuple[float, float]) -> Callable[[Any], tuple]:
    return vol.All(
        vol.ExactSequence([vol.All(vol.Coerce(float), vol.Range(min=low, max=high)) for low, high in ranges]),
        vol.Coerce(tuple),
    )


def _bytes(count: int) -> Callable[[Any], tuple]:
    return vol.All(vol.ExactSequence([cv.byte] * count), vol.Coerce(tuple))


def _whole(values: dict) -> dict:
    """On sets a brightness and exactly one colour, so that nothing of an earlier look stays; off sets neither."""
    colours = [key for key in COLOURS if key in values]
    if values["state"]:
        if "brightness" not in values:
            raise vol.Invalid("values that are on need a brightness")
        if len(colours) != 1:
            raise vol.Invalid(f"values that are on need exactly one colour of {', '.join(COLOURS)}")
    elif colours or "brightness" in values:
        raise vol.Invalid("values that are off take no brightness and no colour")
    return values


def _amount(value: Any) -> int:
    """A brightness of 1 to 255, or a percent of full brightness such as `25%`."""
    if isinstance(value, str) and value.endswith("%"):
        try:
            percent = float(value[:-1])
        except ValueError:
            percent = 0
        if 1 <= percent <= 100:
            return round(255 * percent / 100)
    elif isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 255:
        return value
    raise vol.Invalid(f"{value!r} is no amount: a brightness of 1 to 255, or a percent of 1% to 100%")


def _amounts(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {"default": _amount(value)}
    if not value:
        raise vol.Invalid("names no amount")
    return {_name(technology): _amount(amount) for technology, amount in value.items()}


def _named_action(config: dict) -> dict:
    """An action call names its action, so that each send can tell whether Home Assistant has it."""
    if not isinstance(config.get("action"), str):
        raise vol.Invalid("an action call names its action under action, not by a template")
    return config


def _above_zero(value: timedelta) -> timedelta:
    if value <= timedelta(0):
        raise vol.Invalid("a room's clear time is above zero")
    return value


def is_template(text: str) -> bool:
    return "{{" in text or "{%" in text


def _text_or_template(value: Any) -> str:
    """A name, or a template that gives one: kept as its text."""
    text = cv.string(value)
    if is_template(text):
        cv.template(text)
    return text


def _seconds_or_template(value: Any) -> str:
    """A time above zero, kept as its seconds, or a template that gives the seconds: kept as its text."""
    if isinstance(value, str) and is_template(value):
        cv.template(value)
        return value
    return str(_above_zero(cv.positive_time_period(value)).total_seconds())


_LAMPS = vol.All(cv.ensure_list, vol.Length(min=1), [_entity("light")])
LIGHT_STATE = vol.Schema(
    {vol.Required("state"): _name, vol.Optional("slot"): _name, vol.Optional("while"): cv.template}
)
HAND_OFF = vol.Schema(
    {
        vol.Optional("lamps"): cv.string,
        vol.Optional("held"): cv.string,
        vol.Required("slot"): cv.string,
        vol.Required("source"): cv.string,
        vol.Required("look"): cv.string,
        vol.Required("presence"): _entity("binary_sensor"),
        vol.Required("clear"): vol.All(cv.positive_time_period, _above_zero),
        vol.Optional("until_lit", default=False): cv.boolean,
    }
)
FOLLOW = vol.Schema(
    {
        vol.Required("slot"): cv.string,
        vol.Required("source"): cv.string,
        vol.Required("starts"): vol.All(cv.ensure_list, vol.Length(min=1), [_entity("binary_sensor")]),
        vol.Required("presence"): _entity("binary_sensor"),
        vol.Required("look"): _text_or_template,
        vol.Required("clear"): _seconds_or_template,
        vol.Required("off"): cv.string,
        vol.Optional("hands", default=[]): vol.All(cv.ensure_list, [_entity("event")]),
        vol.Optional("unless"): _entity("binary_sensor"),
        vol.Optional("arrive", default=False): cv.boolean,
    }
)
ROOM = vol.Schema(
    {
        vol.Required("lamps"): _LAMPS,
        vol.Optional("shadow", default=False): cv.boolean,
        vol.Optional("states", default=[]): vol.All(cv.ensure_list, [LIGHT_STATE]),
        vol.Optional("hand_off"): HAND_OFF,
        vol.Optional("follow"): FOLLOW,
        vol.Optional("group"): _entity("light"),
    }
)
SET = _LAMPS
SLOTS = vol.All(cv.ensure_list, vol.Length(min=1), [_name])
ACTIONS = ("step", "toggle", "recall", "signal")
"""The commands."""
SOURCE = vol.Schema(
    {
        vol.Required("slots"): vol.All(cv.ensure_list, vol.Length(min=1), [_name]),
        vol.Optional("regardless", default=[]): vol.All(cv.ensure_list, [vol.In(ACTIONS)]),
        vol.Optional("over_stream", default=[]): vol.All(cv.ensure_list, [_name]),
        vol.Optional("beside", default=[]): vol.All(cv.ensure_list, [_name]),
    }
)
VALUES = vol.All(
    vol.Schema(
        {
            vol.Required("state"): cv.boolean,
            vol.Optional("brightness"): vol.All(vol.Coerce(int), vol.Range(min=1, max=255)),
            vol.Optional("color_temp_kelvin"): vol.All(vol.Coerce(int), vol.Range(min=1)),
            vol.Optional("hs_color"): _numbers((0, 360), (0, 100)),
            vol.Optional("rgb_color"): _bytes(3),
            vol.Optional("rgbw_color"): _bytes(4),
            vol.Optional("rgbww_color"): _bytes(5),
            vol.Optional("xy_color"): _numbers((0, 1), (0, 1)),
        }
    ),
    _whole,
)
LOOK = vol.Schema(
    {
        vol.Optional("lamps"): cv.string,
        vol.Exclusive("scene", "kind", msg="a look is one of scene, preset, values and actions"): _entity("scene"),
        vol.Exclusive("preset", "kind", msg="a look is one of scene, preset, values and actions"): vol.Schema(
            {vol.Required("select"): _entity("select"), vol.Required("option"): cv.string}
        ),
        vol.Exclusive("values", "kind", msg="a look is one of scene, preset, values and actions"): VALUES,
        vol.Exclusive("actions", "kind", msg="a look is one of scene, preset, values and actions"): vol.All(
            cv.ensure_list, vol.Length(min=1), [vol.All(cv.SERVICE_SCHEMA, _named_action)]
        ),
        vol.Optional("dynamic"): cv.boolean,
        vol.Optional("transition"): vol.All(vol.Coerce(float), vol.Range(min=0, max=6553)),
        vol.Optional("split"): cv.boolean,
        vol.Optional("again", default=True): cv.boolean,
    }
)

UPTIME = _entity("sensor")


def _control_entity(value: Any) -> str:
    entity_id = cv.entity_id(value)
    if not entity_id.startswith("event."):
        raise vol.Invalid(f"{entity_id} is no event entity: a control is an event entity, and a sensor is never a hand")
    return entity_id


def _text(value: Any) -> str:
    if isinstance(value, bool):
        raise vol.Invalid(f"{value!r} is no text: YAML reads on, off, yes and no as true or false; quote it")
    return cv.string(value)


CONTROL = vol.Schema(
    {
        vol.Required("event"): _control_entity,
        vol.Required("press"): _text,
        vol.Required("look"): cv.string,
        vol.Required("lamps"): cv.string,
        vol.Optional("held"): cv.string,
        vol.Required("source"): cv.string,
        vol.Required("slot"): cv.string,
        vol.Required("by"): vol.In(["bridge", "engine"]),
        vol.Optional("card", default=False): cv.boolean,
        vol.Optional("hold"): vol.Schema(
            {
                vol.Required("presence"): _entity("binary_sensor"),
                vol.Required("clear"): vol.All(cv.positive_time_period, _above_zero),
            }
        ),
    }
)
STEP = vol.Schema(
    {
        vol.Required("amount"): _amounts,
        vol.Optional("up", default="lit"): vol.In(["lit", "all"]),
        vol.Optional("floor", default=1): vol.All(vol.Coerce(int), vol.Range(min=0, max=255)),
    }
)


class _Twice(Exception):
    def __init__(self, key: str, line: int) -> None:
        super().__init__(f"line {line}: {key} stands twice")


class _Loader(yaml.SafeLoader):
    """YAML's safe loader, except that a key written twice in one mapping is refused, not overwritten."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        seen = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                continue
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, Hashable):
                break  # YAML's constructor refuses it below, with its reason
            if key in seen:
                raise _Twice(key_node.value, key_node.start_mark.line + 1)
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def read_folder(folder: Path) -> list[tuple[str, Any]]:
    """Each table file's name and content, in name order. Runs in the executor."""
    if not folder.is_dir():
        raise TablesError([f"{folder}: no such folder"])
    paths = sorted(path for path in folder.glob("*.yaml") if path.is_file())
    if not paths:
        raise TablesError([f"{folder}: no *.yaml file"])
    docs, reasons = [], []
    for path in paths:
        try:
            with path.open(encoding="utf-8") as stream:
                docs.append((path.name, yaml.load(stream, Loader=_Loader)))
        except (OSError, UnicodeDecodeError, yaml.YAMLError, _Twice) as err:
            reasons.append(f"{path.name}: {err}")
    if reasons:
        raise TablesError(reasons)
    return docs


def _invalid(where: str, err: vol.Invalid) -> list[str]:
    errors = err.errors if isinstance(err, vol.MultipleInvalid) else [err]
    # An exclusive group shows in the path as `<kind>`; the message names the kinds.
    return [
        f"{'.'.join([where, *(str(key) for key in error.path if not str(key).startswith('<'))])}: {error.msg}"
        for error in errors
    ]


def check(docs: list[tuple[str, Any]]) -> Tables:
    """Check the files' sections whole. Runs in the event loop: action calls compile their templates there."""
    reasons: list[str] = []
    found: dict[str, dict[str, tuple[str, Any]]] = {section: {} for section in SECTIONS if section != "slots"}
    slots: tuple[str, Any] | None = None
    slots_twice = False
    for file, doc in docs:
        if doc is None:
            continue
        if not isinstance(doc, dict):
            reasons.append(f"{file}: a table file is a mapping of sections")
            continue
        for section, body in doc.items():
            if section not in SECTIONS:
                reasons.append(f"{file}: {section!r} is no section; the sections are {', '.join(SECTIONS)}")
            elif section == "slots":
                if slots is not None:
                    reasons.append(f"{file}: slots stand in {slots[0]} already")
                    slots_twice = True
                else:
                    slots = (file, body)
            elif not isinstance(body, dict):
                reasons.append(f"{file}: {section}: a mapping of names")
            else:
                for name, value in body.items():
                    if name in found[section]:
                        reasons.append(f"{file}: {section}.{name} stands in {found[section][name][0]} already")
                    else:
                        found[section][name] = (file, value)

    def entries(section: str, schema: Callable[[Any], Any]) -> dict[str, Any]:
        good = {}
        for name, (file, value) in found[section].items():
            try:
                good[_name(name)] = schema(value)
            except vol.Invalid as err:
                reasons.extend(_invalid(f"{file}: {section}.{name}", err))
        return good

    room_rows = entries("rooms", ROOM)
    rooms = {name: tuple(room["lamps"]) for name, room in room_rows.items()}
    states = {
        name: tuple(
            LightState(row["state"], row.get("slot"), row["while"].template if "while" in row else None)
            for row in room["states"]
        )
        for name, room in room_rows.items()
        if room["states"]
    }
    sets = {name: tuple(lamps) for name, lamps in entries("sets", SET).items()}
    source_rows = entries("sources", SOURCE)
    sources = {name: tuple(row["slots"]) for name, row in source_rows.items()}
    regardless = {name: tuple(row["regardless"]) for name, row in source_rows.items() if row["regardless"]}
    over_stream = {name: tuple(row["over_stream"]) for name, row in source_rows.items() if row["over_stream"]}
    beside = {name: tuple(row["beside"]) for name, row in source_rows.items() if row["beside"]}
    looks = entries("looks", LOOK)
    steps = {name: Step(name=name, **step) for name, step in entries("steps", STEP).items()}
    uptimes = entries("uptimes", UPTIME)
    controls = entries("controls", CONTROL)
    order: tuple[str, ...] = ()
    if slots is None:
        reasons.append("slots: none given")
    else:
        try:
            order = tuple(SLOTS(slots[1]))
        except vol.Invalid as err:
            reasons.extend(_invalid(f"{slots[0]}: slots", err))
        for slot in {slot for slot in order if order.count(slot) > 1}:
            reasons.append(f"{slots[0]}: slots: {slot} stands twice")
    if not found["rooms"]:
        reasons.append("rooms: none given")

    for section, groups in (("rooms", rooms), ("sets", sets)):
        for name, lamps in groups.items():
            for lamp in sorted({lamp for lamp in lamps if lamps.count(lamp) > 1}):
                reasons.append(f"{found[section][name][0]}: {section}.{name}: {lamp} stands twice")
    room_of: dict[str, str] = {}
    for room, lamps in rooms.items():
        for lamp in lamps:
            if lamp in room_of and room_of[lamp] != room:
                first = room_of[lamp]
                reasons.append(
                    f"{found['rooms'][first][0]}: rooms.{first} and {found['rooms'][room][0]}: rooms.{room}: "
                    f"{lamp} stands in both"
                )
            room_of.setdefault(lamp, room)
    room_groups: dict[str, str] = {}
    for room, row in room_rows.items():
        if (group := row.get("group")) is None:
            continue
        where = f"{found['rooms'][room][0]}: rooms.{room}.group"
        if group in room_of:
            reasons.append(f"{where}: {group} is a lamp of rooms.{room_of[group]}; a group holds a room's lamps")
        elif first := next((other for other, named in room_groups.items() if named == group), None):
            reasons.append(f"{where}: {group} is the group of rooms.{first} already")
        else:
            room_groups[room] = group
    for name, lamps in sets.items():
        file = found["sets"][name][0]
        if name in rooms:
            reasons.append(f"{file}: sets.{name}: a room has this name")
        for lamp in lamps:
            if lamp not in room_of:
                reasons.append(f"{file}: sets.{name}: {lamp} stands in no room")
    # With slots in two files the order is unknown: no source and no control is checked against it.
    for name, allowed in sources.items() if not slots_twice else ():
        for slot in allowed:
            if slot not in order:
                reasons.append(f"{found['sources'][name][0]}: sources.{name}: {slot} is no slot")

    tables = Tables(
        rooms=rooms,
        sets=sets,
        slots=order,
        sources=sources,
        regardless=regardless,
        looks={},
        steps=steps,
        uptimes=uptimes,
        over_stream=over_stream,
        beside=beside,
        states=states,
        shadow=frozenset(name for name, room in room_rows.items() if room["shadow"]),
        groups=room_groups,
    )
    for room, rows in states.items():
        where = f"{found['rooms'][room][0]}: rooms.{room}.states"
        names = [row.name for row in rows]
        for name in sorted({name for name in names if names.count(name) > 1}):
            reasons.append(f"{where}: {name} stands twice")
        for row in rows if not slots_twice else ():
            if row.slot is not None and row.slot not in order:
                reasons.append(f"{where}.{row.name}: {row.slot} is no slot")
    for address in uptimes:
        if reason := tables.no_address(address):
            reasons.append(f"{found['uptimes'][address][0]}: uptimes.{address}: {reason}")
    for name, look in looks.items():
        file = found["looks"][name][0]
        kind = next((kind for kind in KINDS if kind in look), None)
        if kind is None:
            reasons.append(f"{file}: looks.{name}: a look is one of scene, preset, values and actions")
            continue
        lamps = look.get("lamps")
        if lamps is None and kind != "values":
            reasons.append(f"{file}: looks.{name}: a look of {kind} names its lamps")
        elif lamps is not None and (reason := tables.no_address(lamps)):
            reasons.append(f"{file}: looks.{name}.lamps: {reason}")
        if "dynamic" in look and kind != "scene":
            reasons.append(f"{file}: looks.{name}.dynamic: only a scene is dynamic")
        if "transition" in look and kind not in ("scene", "values"):
            reasons.append(f"{file}: looks.{name}.transition: only a scene or values take a transition")
        split = look.get("split", kind == "values")
        if split and kind == "actions":
            reasons.append(f"{file}: looks.{name}.split: action calls cannot be sent lamp by lamp")
        tables.looks[name] = Look(
            name=name,
            kind=kind,
            body=look[kind],
            lamps=lamps,
            split=split,
            again=look["again"],
            dynamic=look.get("dynamic"),
            transition=look.get("transition"),
        )
    for name, names in over_stream.items():
        for look in names:
            if look not in looks:
                reasons.append(f"{found['sources'][name][0]}: sources.{name}.over_stream: {look} is no look")
    for room_name, room in room_rows.items():
        if (hand_off := room.get("hand_off")) is None:
            continue
        where = f"{found['rooms'][room_name][0]}: rooms.{room_name}.hand_off"
        lamps = hand_off.get("lamps", room_name)
        held = hand_off.get("held", lamps)
        parts = [
            f"{where}.{key}: {reason}"
            for key, address, whole in (("lamps", lamps, room_name), ("held", held, lamps))
            if (reason := _no_part(tables, address, whole))
        ]
        if parts:
            reasons.extend(parts)
        elif not slots_twice and (reason := _row_misfits(tables, {**hand_off, "lamps": held})):
            reasons.append(f"{where}: {reason}")
        if (look_obj := tables.looks.get(hand_off["look"])) is not None and not (
            look_obj.kind == "values" and not look_obj.body["state"]
        ):
            reasons.append(f"{where}.look: {hand_off['look']} is no off look of values")
        tables.hand_offs[room_name] = HandOff(
            room=room_name,
            lamps=lamps,
            held=held,
            slot=hand_off["slot"],
            source=hand_off["source"],
            look=hand_off["look"],
            presence=hand_off["presence"],
            clear=hand_off["clear"].total_seconds(),
            until_lit=hand_off["until_lit"],
        )
    from .wishes import look_misfits  # wishes imports this module

    rule_rows: dict[tuple[str, str], str] = {}
    for room_name, room in room_rows.items():
        if (follow := room.get("follow")) is None:
            continue
        where = f"{found['rooms'][room_name][0]}: rooms.{room_name}.follow"
        row = (follow["slot"], follow["source"])
        if row in rule_rows:
            reasons.append(f"{where}: source {row[1]} follows rooms.{rule_rows[row]} in slot {row[0]} already")
        rule_rows.setdefault(row, room_name)
        if not slots_twice:
            if follow["source"] not in tables.sources:
                reasons.append(f"{where}.source: {follow['source']!r} is no source")
            elif follow["slot"] not in tables.sources[follow["source"]]:
                reasons.append(f"{where}: source {follow['source']} may not wish in slot {follow['slot']}")
        if not is_template(follow["look"]) and (reason := look_misfits(tables, follow["look"], room_name)):
            reasons.append(f"{where}.look: {reason}")
        if is_template(follow["off"]):
            reasons.append(f"{where}.off: the off is a look's name, not a template")
        elif reason := look_misfits(tables, follow["off"], room_name):
            reasons.append(f"{where}.off: {reason}")
        tables.follows[room_name] = Follow(
            room=room_name,
            slot=follow["slot"],
            source=follow["source"],
            starts=tuple(follow["starts"]),
            presence=follow["presence"],
            look=follow["look"],
            clear=follow["clear"],
            off=follow["off"],
            hands=tuple(follow["hands"]),
            unless=follow.get("unless"),
            arrive=follow["arrive"],
        )
    presses: dict[tuple[str, str], str] = {}
    for name, row in controls.items():
        where = f"{found['controls'][name][0]}: controls.{name}"
        press = (row["event"], row["press"])
        if press in presses:
            reasons.append(f"{where}: press {press[1]} of {press[0]} stands in controls.{presses[press]} already")
        presses.setdefault(press, name)
        misfit = None if slots_twice else _row_misfits(tables, row)
        if misfit:
            reasons.append(f"{where}: {misfit}")
        hold = row.get("hold")
        if (held := row.get("held")) is not None:
            if hold is None:
                reasons.append(f"{where}.held: the row takes no hold")
            elif reason := _no_part(tables, held, row["lamps"]):
                reasons.append(f"{where}.held: {reason}")
            elif not (slots_twice or misfit) and (reason := _row_misfits(tables, {**row, "lamps": held})):
                reasons.append(f"{where}.held: {reason}")
        tables.controls[name] = Control(
            name=name,
            event=row["event"],
            press=row["press"],
            look=row["look"],
            lamps=row["lamps"],
            source=row["source"],
            slot=row["slot"],
            by=row["by"],
            held=held or row["lamps"],
            card=row["card"],
            presence=hold["presence"] if hold else None,
            clear=hold["clear"].total_seconds() if hold else None,
        )
    if reasons:
        raise TablesError(reasons)
    return tables


def _no_part(tables: Tables, address: str, whole: str) -> str | None:
    """Why this address names no part of the lamps of `whole`, or None. A `whole` that is no address has its own
    reason."""
    if reason := tables.no_address(address):
        return reason
    lamps = tables.lamps(whole)
    beyond = [lamp for lamp in tables.lamps(address) if lamps is not None and lamp not in lamps]
    return f"{beyond[0]} is no lamp of {whole}" if beyond else None


def _row_misfits(tables: Tables, row: dict) -> str | None:
    """Why a row's press cannot be the wish its hold is, or None."""
    from .wishes import Wish, why_not  # wishes imports this module

    wish = Wish(id="", seq=0, slot=row["slot"], look=row["look"], address=row["lamps"], source=row["source"])
    return why_not(tables, wish)
