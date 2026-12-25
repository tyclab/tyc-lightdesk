"""The engine: the tables, the wishes, the store, and the queues through which every send goes out.

The store is written at every change, so that a kill of Home Assistant keeps what was handed in. Nothing is sent
before Home Assistant has started: then each wish's condition is read, and every lamp whose winner differs from the
wish last sent to it gets the winner's look.

Each target (a bridge, a board; see `send.py`) has its own queue and takes one send at a time, so that a target that
does not answer costs no other its call; a send to several targets together starts once all of them are free, and
holds none of them while it waits. A queued send is checked when it leaves its queue: it goes only to the lamps on
which its wish still wins and that Home Assistant can reach. Its answer is read and recorded per target; a lamp counts
as shown only when the send was answered as sent, or got no answer and its look may not go again. A look that did not
go out is tried again a few times, and not over a change from outside. A lamp Home Assistant cannot reach is not due;
when it comes back from unavailable, or its uptime falls, it gets the look that wins on it then. A scene or a select
that comes back lets the looks that waited for it go out.

A command (a step, a toggle, a recall or a signal) is split by target and waits in the same queues, ahead of the sends
there; two commands for the same lamp run in the order they were handed in. It is checked when it leaves a queue, sent
once if it still applies, and otherwise dropped; it is not stored, so a restart never sends it again. A toggle, or a
step that carries the caller's amount, to a room that names its group goes to the group in one call where it reaches
the whole room.

A hand is a row of the control table, or a room's `hand_off` fallback for lit lamps turned off from outside. A press
is a new event of the row's control and kind; when the row's lamps report what the row causes, the press takes a hold:
a wish of the row's source with an end that is stored, none while the row's room reads someone and the row's time
after it read nobody. Where the control's bridge carries the press out, only a report after the press counts; where
the engine does, its recall must have been sent to every target on which Home Assistant can reach a lamp of it. A
hold may cover a part of the lamps that confirm it.
An off the engine sent is no hand's, nor is one that a script it called sends later: such a call has no user.

A room in shadow is decided as usual, and nothing is sent to its lamps: each call that would go to them is recorded
instead, beside outside service calls targeting the room and deduplicated reports of its lamps, and counts as shown.
Each room has three entities: its light state, its holder and its sent record; the engine keeps a longer record of its
own.

A stream reserves its lamps before its first frame and holds them, stored, until its player reports for the same
session and arm that it stopped; an answer without an armed state releases nothing. The lamps it darkens get an off;
the picture they showed before is kept in the store where the reservation asks for it, and given back at the release.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
from collections import deque
from collections.abc import Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from homeassistant.const import (
    ATTR_RESTORED,
    EVENT_CALL_SERVICE,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError, TemplateError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    TrackTemplate,
    TrackTemplateResult,
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_state_report_event,
    async_track_template_result,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.template import Template, result_as_boolean
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_at_time, ulid_now

from .send import (
    NO_ANSWER,
    OWN_CONTEXTS,
    REFUSED,
    SENT,
    SHADOW,
    Answer,
    Call,
    async_send,
    calls_for,
    describe,
    entity_of,
    gone,
    look_entities,
    reachable,
    target_of,
    wled_coordinator,
)
from .tables import ACTIONS, Control, Follow, HandOff, Look, Tables, check, is_template, read_folder
from .wishes import (
    ARMED,
    BACKGROUND,
    STANDING,
    UNKNOWN,
    Decision,
    Reservation,
    Wish,
    decide,
    lamps_of,
    look_misfits,
    reservation_misfits,
    why_not,
)

LOGGER = logging.getLogger(__package__)
STORE_VERSION = 1
STORE_KEY = "tyc_lightdesk.wishes"
CONFIRM = 5.0
"""Seconds in which the lamps' report must confirm a press for the press to take a hold."""
RECENT = CONFIRM
"""Seconds in which a lamp's report that matches an engine send or shadow would-send starts no outside hold."""
HAND_OFF_GRACE = 10.0
"""Seconds after an engine, shadow or rule off of a lamp, or after the end of a stream over it, within which that lamp's
off report starts no hand_off hold."""
UPTIME_WAIT = 60.0
"""Seconds an outside level on a lamp an uptime sensor watches waits at most for that sensor's next reading."""
RECORD = 2000
"""Entries the engine's own record keeps: sends, shadow would-sends, observed shadow calls and lamp reports."""
ATTRIBUTES = 8192
"""Bytes a sent record's attributes may take."""
RECORDED = 16000
"""Bytes a holder's attributes may take; the recorder drops an entity's attributes past 16384."""
RETRY_BASE = 5.0
RETRY_CAP = 60.0
"""Exponential backoff bounds after a repeated send refusal or timeout on the same target."""
RETRIES = 5
"""Times a look or a kept picture that did not go out is tried again: over about 80 seconds, then no more by itself."""
RETURN = 60.0
"""Seconds within which the lamps of a room that get their reading back count as one return of the room."""
UNREAD_CLEAR = 60.0
"""Seconds a room with a rule row is timed where its row's time cannot be read and none was read before."""
COMMAND_LIMIT = 30.0
"""Seconds a command waits at most unless it says otherwise: longer than two calls that get no answer ahead of it."""
OBSERVED_DOMAINS = ("light", "scene", "hue", "select", "wled", "rest_command")
SIGNAL = "tyc_lightdesk_changed"
"""Sent when a winner, a wait or a send changed: the entities write their state."""
SIGNAL_ROOMS = "tyc_lightdesk_rooms"
"""Sent when the tables were reloaded: rooms may have come or gone."""


class Refused(Exception):
    """A wish or a command the engine cannot take; the message says why."""


@dataclass(frozen=True)
class LookSend:
    wish: str
    lamps: tuple[str, ...]


@dataclass(frozen=True)
class DarkSend:
    """The off a reservation gives the lamps it darkens."""

    reservation: str
    lamps: tuple[str, ...]


@dataclass(frozen=True)
class PictureSend:
    """What a darkened lamp showed before its reservation, given back at the release."""

    lamp: str
    picture: dict[str, Any]
    after: str | None
    """The wish that wins on the lamp, as it did at the reserve; the picture goes out only while it still wins."""


@dataclass
class PendingLevel:
    """A lamp's or board's pre-override level waiting to be given back."""

    level: int
    live: bool = True
    shadow_done: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {"level": self.level, "live": self.live, "shadow_done": self.shadow_done}

    @classmethod
    def from_dict(cls, data: Any) -> PendingLevel | None:
        if isinstance(data, int) and not isinstance(data, bool) and 1 <= data <= 255:
            return cls(level=data)
        if isinstance(data, dict) and isinstance(data.get("level"), int) and not isinstance(data["level"], bool):
            level = int(data["level"])
            if 1 <= level <= 255:
                return cls(
                    level=level,
                    live=bool(data.get("live", True)),
                    shadow_done=bool(data.get("shadow_done", False)),
                )
        return None


@dataclass(frozen=True)
class LevelSend:
    lamp: str


@dataclass(frozen=True)
class Command:
    id: str
    """Named in the log with what became of the command: sent, dropped or expired."""
    action: str
    address: str
    source: str
    check: str
    """`lit`: at least one of its lamps must be lit when it leaves the queue; `none`."""
    deadline: float
    """The loop time by which it must leave the queue."""
    step: str | None = None
    direction: str | None = None
    amount: int | None = None
    """For a step, the caller's percent of full brightness, sent relative; None for its row's amount."""
    look: str | None = None
    blinks: int = 3
    period: float = 1.0


@dataclass(frozen=True)
class Part:
    """The share of a command that goes to one target."""

    command: Command
    lamps: tuple[str, ...]
    toggle: dict[str, bool]
    """Shared by a command's parts: whether its lamps were lit when its first part left its queue."""


@dataclass
class Press:
    """A press whose row the engine carries out: its hold waits until every part of its recall ran."""

    row: Control
    left: int
    sent: bool = True
    """Whether no part of its recall failed so far."""
    reached: bool = False
    """Whether a part of its recall went out at all."""


Item = LookSend | LevelSend | DarkSend | PictureSend | Part


@dataclass
class Queue:
    """One target's queue, each item with its number in the order they were handed in: commands go ahead of sends."""

    commands: deque[tuple[int, Part]] = field(default_factory=deque)
    sends: deque[tuple[int, LookSend | LevelSend | DarkSend | PictureSend]] = field(default_factory=deque)


@dataclass(frozen=True)
class Failure:
    """A look, a kept level, a kept picture or a reservation's off that did not go out, and when it may be tried
    again."""

    count: int
    until: float
    """The loop time before which no decision tries it again; infinite once its tries are used up."""
    lamps: tuple[str, ...]
    at: float
    late: bool
    """Whether its calls may still change the lamps: one got no answer, or an action's own steps are not seen."""


@dataclass(frozen=True)
class Record:
    """A target's last send: when, what, and its answer."""

    time: datetime
    calls: tuple[str, ...]
    answer: str
    why: str | None
    by: str | None = None
    """What the send is for: a wish, a command, a stream's off, a kept level or picture."""


def _json_dicts(data: dict[str, Any]) -> list[dict[str, Any]]:
    dicts = [data]
    for value in data.values():
        if isinstance(value, dict):
            dicts.append(value)
        elif isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("{"):
                try:
                    parsed = json.loads(stripped)
                except ValueError:
                    parsed = None
                if isinstance(parsed, dict):
                    dicts.append(parsed)
    return dicts


def _explicit_brightnesses(calls: list[Call]) -> list[int]:
    values: list[int] = []
    for _domain, _action, data, _target in calls:
        for mapping in _json_dicts(data):
            for key in ("brightness", "bri"):
                raw = mapping.get(key)
                if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                    values.append(int(raw))
            pct = mapping.get("brightness_pct")
            if isinstance(pct, (int, float)) and not isinstance(pct, bool):
                values.append(round(255 * float(pct) / 100))
    return values


def _calls_set_level(look: Look, calls: list[Call]) -> bool:
    """Whether a look's calls set an explicit master or lamp brightness (ignoring segment-only trim)."""
    if look.kind == "values":
        return bool(look.body["state"])
    if look.kind in ("scene", "preset"):
        return False
    for domain, action, data, _ in calls:
        if (domain, action) == ("light", "turn_off"):
            continue
        for mapping in _json_dicts(data):
            if any(key in mapping for key in ("brightness", "brightness_pct", "bri")):
                return True
    return False


def _calls_turn_off(look: Look | None, calls: list[Call]) -> bool:
    """Whether calls explicitly turn their target off."""
    if look is not None and look.kind == "values":
        return not look.body["state"]
    if not calls:
        return False
    for domain, action, data, _ in calls:
        if (domain, action) == ("light", "turn_off"):
            continue
        mappings = _json_dicts(data)
        if any(m.get("on") is False or m.get("state") in (False, "off", "OFF") for m in mappings):
            continue
        return False
    return True


def _fade(data: dict[str, Any]) -> float:
    """The seconds of a light call's transition: its lamps may report what it sets only at its end."""
    try:
        return max(0.0, float(data["transition"]))
    except KeyError, TypeError, ValueError:
        return 0.0


def _brighter(old: State, new: State) -> bool:
    return (new.attributes.get("brightness") or 0) > (old.attributes.get("brightness") or 0)


def _steps_to_off(state: State | None, pct: int) -> bool:
    """Whether Home Assistant switches a light off for a step of `pct` percent: it works the new level out from the
    light's own in whole percent and switches the light off where none is left (`process_turn_on_params` in
    homeassistant/components/light/helper.py)."""
    brightness = state.attributes.get("brightness") if state is not None and state.state == STATE_ON else None
    level = brightness if isinstance(brightness, (int, float)) and not isinstance(brightness, bool) else 0
    return round((round(level / 255 * 100) + pct) / 100 * 255) <= 0


class Lightdesk:
    def __init__(self, hass: HomeAssistant, folder: Path) -> None:
        self.hass = hass
        self.folder = folder
        self.tables: Tables | None = None
        self.wishes: dict[str, Wish] = {}
        self.seq = 0
        self.shown: dict[str, str] = {}
        """Per lamp, the id of the wish whose look the engine sent to it last."""
        self.last_wish_sent: dict[str, str] = {}
        """Per lamp, the last wish whose look went out to it; preserved across stream reservations and returns."""
        self.decision = Decision({}, {}, {})
        self.started = False
        self.store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, STORE_KEY)
        self.queues: dict[str, Queue] = {}
        self.handed = 0
        """The number of the last item put in a queue."""
        self.commands: dict[int, Part] = {}
        """By their number, the commands' parts that wait or run."""
        self.busy: set[str] = set()
        """The targets a send runs on."""
        self.turn_waits: list[tuple[str, asyncio.Future[None]]] = []
        """Sends that run and wait for one more target."""
        self.kicked = False
        self.queued: set[tuple[str, str]] = set()
        self.level_queued: set[str] = set()
        self.sent: dict[str, Record] = {}
        """Per target, its last send."""
        self.gone: dict[str, str] = {}
        """Per wish, what of its look Home Assistant no longer has."""
        self.ends: dict[str, list[CALLBACK_TYPE]] = {}
        self.timers: dict[str, CALLBACK_TYPE] = {}
        """Per wish, the timer of its end."""
        self.watching: list[CALLBACK_TYPE] = []
        self.since: dict[str, datetime] = {}
        """Per control, when the engine began to watch it: an event older than that is no press."""
        self.events: dict[str, str] = {}
        """Per control, the time of its last event."""
        self.waiting: dict[str, list[CALLBACK_TYPE]] = {}
        """Per row, a press that waits for its lamps' report."""
        self.presses: dict[str, Press] = {}
        """Per command id, the press whose recall it is."""
        self.uptime: dict[str, float] = {}
        """Per uptime sensor, its last number."""
        self.away: set[str] = set()
        """Lamps that went unavailable, not by a start of their integration: they get their look again when back."""
        self.levels: dict[str, PendingLevel] = {}
        """Per lamp, a pending pre-override level waiting to be restored."""
        self.pictures: dict[str, PictureSend] = {}
        """Per lamp, the picture a released stream gives back, stored until it has gone out: no look of its wish goes
        to the lamp before it, and where that look goes out whole and is on its way, the picture follows it."""
        self.picture_queued: set[str] = set()
        self.dropped: list[Wish] = []
        """Wishes dropped at the setup, whose kept levels go back once Home Assistant has started."""
        self.reservations: dict[str, Reservation] = {}
        """Per source, its stream's reservation."""
        self.room_sent: dict[str, dict[str, Record]] = {}
        """Per room, per target, the last send to the room's lamps."""
        self.record: deque[dict[str, Any]] = deque(maxlen=RECORD)
        self.evicted = 0
        self.shadow_reported: dict[str, tuple[str, Any]] = {}
        self.would: dict[str, tuple[float, str]] = {}
        """Per lamp in shadow, when the engine last would have sent a wish's look to it, and the state it would show."""
        self.sent_off: dict[str, float] = {}
        """Per lamp, the loop time at which the engine last sent an off call to it."""
        self.rule_off: dict[str, float] = {}
        """Per lamp, the loop time at which a service call without a user turned it off, a rule's or one of a script
        the engine called."""
        self.let_go: dict[str, float] = {}
        """Per lamp, the loop time at which a stream over it ended: its bridge may switch it off itself right after."""
        self.fades: dict[str, float] = {}
        """Per lamp, the loop time at which the transition of the last off of the engine, or of a script it called,
        ends: its lamps may report off only then."""
        self.expected_brightness: dict[str, set[int]] = {}
        """Per lamp, brightness readings already explained by pre-override state or accepted sends."""
        self.sending: dict[str, int] = {}
        """Per lamp, the engine's calls to it that are on their way: what the lamp reports meanwhile is theirs."""
        self.pending_outside: dict[str, tuple[int, Callable[[], object]]] = {}
        """Per lamp, a level an outside report changed it to, waiting to be read as a hand's, and the cancel of that
        wait. No level restore goes to the lamp while it waits."""
        self.booting: dict[str, float] = {}
        """Per lamp whose uptime fell before the lamp reported, the loop time until which an unexpected level it reports
        is its boot level."""
        self.signaling: set[str] = set()
        self.failures: dict[tuple[str, str], Failure] = {}
        self.retry_timers: dict[tuple[str, str], CALLBACK_TYPE] = {}
        self.send_gen = 0
        self.shown_gen: dict[str, int] = {}
        self.quiet: dict[str, datetime] = {}
        """Per room with a rule row, its end: when it goes dark unless a sensor of the row changes first."""
        self.quiet_timers: dict[str, CALLBACK_TYPE] = {}
        self.row_looks: dict[str, str | None] = {}
        """Per room with a rule row that was read, the look it gave when it was last read: None where it named none."""
        self.returned: dict[str, datetime] = {}
        """Per lamp of a room with a rule row, when it last got its reading back: a room comes back where its lamps
        do so within `RETURN` seconds of each other. Older than that, a time here counts for nothing."""
        self.row_clears: dict[str, float] = {}
        """Per room with a rule row, the time its row gave when it was last read."""

    # The tables

    async def async_load(self) -> Tables:
        """Read and check the folder; keep the tables only if every check passes."""
        docs = await self.hass.async_add_executor_job(read_folder, self.folder)
        tables = check(docs)
        self.tables = tables
        LOGGER.info(
            "Tables of %s loaded: %d rooms, %d sets, %d slots, %d sources, %d looks",
            self.folder,
            len(tables.rooms),
            len(tables.sets),
            len(tables.slots),
            len(tables.sources),
            len(tables.looks),
        )
        return tables

    async def async_reload(self) -> None:
        """Take good tables; drop the wishes they no longer take and work every winner out again."""
        rows = dict(self.tables.follows) if self.tables is not None else {}
        tables = await self.async_load()
        lamps = {lamp for room in tables.rooms.values() for lamp in room}
        self.shown = {lamp: wish for lamp, wish in self.shown.items() if lamp in lamps}
        self.shown_gen = {lamp: gen for lamp, gen in self.shown_gen.items() if lamp in lamps}
        self.last_wish_sent = {lamp: wish for lamp, wish in self.last_wish_sent.items() if lamp in lamps}
        self.levels = {lamp: pending for lamp, pending in self.levels.items() if lamp in lamps}
        self.expected_brightness = {
            lamp: vals for lamp, vals in self.expected_brightness.items() if lamp in lamps and vals
        }
        self.pictures = {lamp: item for lamp, item in self.pictures.items() if lamp in lamps}
        for lamp in list(self.pending_outside):
            if lamp not in lamps:
                self._cancel_outside(lamp)
        for lamp in list(self.levels):
            if tables.room_of(lamp) not in tables.shadow:
                if not self.levels[lamp].live:
                    del self.levels[lamp]
                else:
                    self.levels[lamp].shadow_done = False
        self.room_sent = {room: sent for room, sent in self.room_sent.items() if room in tables.rooms}
        # What the engine would have sent counts against a press only while its room stays in shadow.
        self.would = {lamp: would for lamp, would in self.would.items() if tables.room_of(lamp) in tables.shadow}
        self.shadow_reported = {
            lamp: report for lamp, report in self.shadow_reported.items() if tables.room_of(lamp) in tables.shadow
        }
        self._clear_all_failures()
        for room in [room for room in self.quiet if room not in tables.follows]:
            self._quiet_set(room, None)
        dropped = []
        # A row that went, or that has another source now, takes its wish with it: nothing would end it any more.
        for room, row in rows.items():
            now = tables.follows.get(room)
            if (now is None or (now.slot, now.source) != (row.slot, row.source)) and (wish := self._row_wish(row)):
                LOGGER.info("Wish %s of %s dropped by the reload: its row is gone", wish.id, wish.source)
                dropped.append(self._remove(wish.id))
        for wish in list(self.wishes.values()):
            if reason := why_not(tables, wish):
                LOGGER.info("Wish %s of %s dropped by the reload: %s", wish.id, wish.source, reason)
                dropped.append(self._remove(wish.id))
        for reservation in list(self.reservations.values()):
            if reason := reservation_misfits(tables, reservation):
                LOGGER.info("Reservation of %s dropped by the reload: %s", reservation.source, reason)
                self._let_go(self.reservations.pop(reservation.source), restore=False)
        self.row_clears = {room: seconds for room, seconds in self.row_clears.items() if room in tables.follows}
        if self.started:
            self._watch()
            self._rows_read(dropped)
            for room, row in tables.follows.items():
                if room not in self.quiet and self._row_wish(row) is not None:
                    self._time(room)
            # Also the room of a row whose source or slot changed: its wish went with the row it was handed for.
            self._rows_untimed(tables.follows)
        self._decide(dropped)
        async_dispatcher_send(self.hass, SIGNAL_ROOMS)
        await self._save()

    # Start and store

    async def async_setup(self) -> None:
        await self.async_load()
        try:
            data = await self.store.async_load() or {}
        except (HomeAssistantError, ValueError, OSError, TypeError) as err:
            LOGGER.error("Stored state of %s could not be read, starting empty: %s", STORE_KEY, err)
            data = {}
        if not isinstance(data, dict):
            LOGGER.error("Stored state of %s is not a mapping, starting empty", STORE_KEY)
            data = {}
        self.seq = data.get("seq", 0)
        self.shown = dict(data.get("shown", {}))
        self.last_wish_sent = dict(data.get("last_wish_sent", self.shown))
        raw_levels = data.get("levels")
        if isinstance(raw_levels, dict):
            for lamp, raw in raw_levels.items():
                if self.tables.room_of(lamp) is not None and (pending := PendingLevel.from_dict(raw)) is not None:
                    self.levels[lamp] = pending
        raw_pictures = data.get("pictures")
        for lamp, raw in raw_pictures.items() if isinstance(raw_pictures, dict) else ():
            if self.tables.room_of(lamp) is None:
                continue
            picture = raw.get("picture") if isinstance(raw, dict) else None
            # A picture without its state cannot be sent, and a send that fails is queued again at once.
            if not isinstance(picture, dict) or picture.get("state") not in (STATE_ON, STATE_OFF):
                LOGGER.error("Stored picture of %s in %s could not be read, skipping", lamp, STORE_KEY)
                continue
            self.pictures[lamp] = PictureSend(lamp, picture, raw.get("after"))
        raw_expected = data.get("expected_brightness")
        if isinstance(raw_expected, dict):
            for lamp, raw_vals in raw_expected.items():
                if self.tables.room_of(lamp) is None or not isinstance(raw_vals, list):
                    continue
                vals = {
                    int(v)
                    for v in raw_vals
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and 1 <= int(v) <= 255
                }
                if vals:
                    self.expected_brightness[lamp] = vals
        now = dt_util.utcnow()
        raw_wishes = data.get("wishes", [])
        for item in raw_wishes if isinstance(raw_wishes, list) else ():
            try:
                wish = Wish.from_dict(item)
            except (KeyError, TypeError, ValueError) as err:
                LOGGER.error("Stored wish in %s could not be read, skipping: %s", STORE_KEY, err)
                continue
            reason = why_not(self.tables, wish) or ("its end passed" if wish.until and wish.until <= now else None)
            if reason:
                LOGGER.info("Wish %s of %s dropped at the start: %s", wish.id, wish.source, reason)
                self.dropped.append(wish)
                continue
            self.wishes[wish.id] = wish
        raw_reservations = data.get("reservations", [])
        for item in raw_reservations if isinstance(raw_reservations, list) else ():
            try:
                reservation = Reservation.from_dict(item)
            except (KeyError, TypeError, ValueError) as err:
                LOGGER.error("Stored reservation in %s could not be read, skipping: %s", STORE_KEY, err)
                continue
            if reason := reservation_misfits(self.tables, reservation):
                LOGGER.info("Reservation of %s dropped at the start: %s", reservation.source, reason)
                self._let_go(reservation, restore=False)
                continue
            self.reservations[reservation.source] = reservation
        raw_quiet = data.get("quiet")
        for room, raw in raw_quiet.items() if isinstance(raw_quiet, dict) else ():
            until = dt_util.parse_datetime(raw) if isinstance(raw, str) else None
            # An end that passed while Home Assistant was down is none: a lit room counts its time anew at the start.
            if room in self.tables.follows and until is not None and until > now:
                self.quiet[room] = until
        self.decision = self._decision()
        async_at_started(self.hass, self._async_started)

    async def _async_started(self, hass: HomeAssistant) -> None:
        self.started = True
        # The wishes that ended while Home Assistant was down end together, before any decision: a kept level goes
        # back after the look that wins once they are all gone.
        now = dt_util.utcnow()
        for wish in list(self.wishes.values()):
            if wish.until is not None and wish.until <= now:
                why = "its end passed"
            elif wish.condition is not None and not self._holds(wish.condition):
                why = "its condition does not hold"
            else:
                continue
            LOGGER.info("Wish %s of %s dropped at the start: %s", wish.id, wish.source, why)
            self.dropped.append(self._remove(wish.id))
        for wish in list(self.wishes.values()):
            if wish.id in self.wishes:
                self._watch_end(wish)
        self._watch()
        self._rows_started()
        self._decide(self.dropped)
        self.dropped = []
        self._kick()
        await self._save()

    def _data(self) -> dict[str, Any]:
        data = {
            "seq": self.seq,
            "wishes": [wish.as_dict() for wish in self.wishes.values()],
            "shown": self.shown,
            "last_wish_sent": self.last_wish_sent,
            "levels": {lamp: pending.as_dict() for lamp, pending in self.levels.items()},
            "expected_brightness": {
                lamp: sorted(vals)
                for lamp, vals in self.expected_brightness.items()
                if vals and self.tables.room_of(lamp) is not None
            },
            "reservations": [reservation.as_dict() for reservation in self.reservations.values()],
            "pictures": {lamp: {"picture": item.picture, "after": item.after} for lamp, item in self.pictures.items()},
        }
        # Written only where a room has an end: a home without a rule row keeps the store's earlier form.
        if self.quiet:
            data["quiet"] = {room: until.isoformat() for room, until in self.quiet.items()}
        return data

    async def _save(self) -> None:
        await self.store.async_save(self._data())

    # Retry backoff

    def _in_backoff(self, key: tuple[str, str]) -> bool:
        entry = self.failures.get(key)
        return entry is not None and entry.until > self.hass.loop.time()

    @callback
    def _note_failure(
        self,
        key: tuple[str, str],
        lamps: tuple[str, ...],
        *,
        immediate: bool = False,
        late: bool = False,
        owed: bool = False,
    ) -> None:
        """Back off, and try again by itself; RETRIES times, or without end what stays `owed`."""
        count = self.failures[key].count + 1 if key in self.failures else 1
        now = self.hass.loop.time()
        if not owed and count > RETRIES:
            LOGGER.warning("%s is not tried again by itself: %d sends did not go out", " ".join(key), count)
            self._clear_failure(key)
            self.failures[key] = Failure(count, math.inf, lamps, now, late)
            return
        if not immediate and count < 2:
            # A first refusal backs nothing off: the next decision may try again at once, and without one a retry
            # comes after RETRY_BASE.
            delay = RETRY_BASE
            until = 0.0
        else:
            exponent = count - 1 if immediate else count - 2
            delay = min(RETRY_CAP, RETRY_BASE * (2**exponent))
            until = now + delay
        self.failures[key] = Failure(count, until, lamps, now, late)
        if cancel := self.retry_timers.pop(key, None):
            cancel()

        @callback
        def retry(_now: datetime) -> None:
            self.retry_timers.pop(key, None)
            if self.started:
                self._decide()

        self.retry_timers[key] = async_call_later(self.hass, delay, retry)

    @callback
    def _clear_failure(self, key: tuple[str, str]) -> None:
        self.failures.pop(key, None)
        if cancel := self.retry_timers.pop(key, None):
            cancel()

    @callback
    def _clear_failures_for(self, entity_id: str) -> bool:
        target = target_of(self.hass, entity_id)
        cleared = False
        for key in list(self.failures):
            if key[1] == entity_id or target in key[1].split(" "):
                self._clear_failure(key)
                cleared = True
        return cleared

    @callback
    def _clear_failures_naming(self, entity_id: str) -> bool:
        """A scene or a select changed: the looks that name it may go again. Not a look that is on its way, whose own
        call may have changed it; nor another look on its target, which a recall in another room says nothing about."""
        cleared = False
        for key, failure in list(self.failures.items()):
            if (wish := self.wishes.get(key[0])) is None or any(
                (wish.id, lamp) in self.queued for lamp in failure.lamps
            ):
                continue
            if entity_id in look_entities(self.tables.looks[wish.look]):
                self._clear_failure(key)
                cleared = True
        return cleared

    @callback
    def _changed_outside(self, lamps: tuple[str, ...], state: State | None = None) -> None:
        """The lamps changed after a look or a picture for them did not go out: it is not sent over that change. Its
        lamps count as showing it, as when the change had come after it went out. `state`: what a lamp reported; None
        for a command the engine carried out."""
        if state is None:
            self._outdate(lamps)
        dropped = False
        for key, failure in list(self.failures.items()):
            holder, _ = key
            changed = [lamp for lamp in lamps if lamp in failure.lamps]
            if holder == "level" or not changed:
                continue
            if (
                state is not None
                and failure.late
                and state.context.user_id is None
                and self.hass.loop.time() - failure.at < RECENT
            ):
                continue  # what the calls themselves may have brought about
            if holder == "picture":
                self.pictures.pop(changed[0], None)
            elif holder in self.wishes and any(self.decision.winners.get(lamp) == holder for lamp in changed):
                for lamp in failure.lamps:
                    if self.decision.winners.get(lamp) == holder:
                        self.shown[lamp] = holder
                        self.last_wish_sent[lamp] = holder
                self._count_sent(self.wishes[holder], failure.lamps)
            else:
                continue
            LOGGER.info("%s changed from outside: %s is not tried again", ", ".join(changed), " ".join(key))
            self._clear_failure(key)
            dropped = True
        if dropped:
            self._decide()
            self.hass.async_create_task(self._save(), "tyc_lightdesk save", eager_start=False)

    def _count_sent(self, wish: Wish, lamps: tuple[str, ...], shadow: bool = False) -> tuple[str, ...]:
        """A look that goes out whole went out once for all its lamps: also for those Home Assistant could not reach and
        those a stream it passed beside holds. In `shadow` it was recorded for the lamps there only. Answers the lamps
        it counts for."""
        if self.tables.looks[wish.look].kind != "values":
            lamps = lamps_of(self.tables, wish)
            if shadow:
                lamps = tuple(lamp for lamp in lamps if self.tables.room_of(lamp) in self.tables.shadow)
        wish.sent_to.update(lamps)
        return lamps

    @callback
    def _clear_failures_beneath(self, holder: str, lamps: tuple[str, ...]) -> None:
        """Another look went out to the lamps: a look that did not go out before it may be tried anew after it."""
        for key, failure in list(self.failures.items()):
            if key[0] not in ("level", "picture", holder) and set(failure.lamps) & set(lamps):
                self._clear_failure(key)

    @callback
    def _clear_all_failures(self) -> None:
        for key in list(self.failures):
            self._clear_failure(key)
        for cancel in self.retry_timers.values():
            cancel()
        self.retry_timers.clear()

    # Wishes

    async def async_wish(
        self,
        *,
        slot: str,
        look: str,
        address: str,
        source: str,
        kind: str = STANDING,
        until: datetime | None = None,
        condition: str | None = None,
        keep_level: bool = False,
        presence: str | None = None,
        clear: float | None = None,
        shown: tuple[str, ...] = (),
    ) -> str:
        """Take a wish and answer with its id, or refuse it with the reason.

        A hold gives its room's `presence` and `clear` time; `shown` are the lamps that show its look already. The id
        carries the wish's start, by Home Assistant's clock.
        """
        wish = Wish(
            id=ulid_at_time(dt_util.utcnow().timestamp()),
            seq=self.seq + 1,
            slot=slot,
            look=look,
            address=address,
            source=source,
            kind=kind,
            until=until,
            condition=condition,
            keep_level=keep_level,
            presence=presence,
            clear=clear,
        )
        if reason := why_not(self.tables, wish):
            raise Refused(reason)
        if until is not None and until <= dt_util.utcnow():
            raise Refused("its end has passed")
        if condition is not None and self.started and not self._holds(condition):
            raise Refused("its condition does not hold")
        row = next((row for row in self.tables.follows.values() if (row.slot, row.source) == (slot, source)), None)
        if row is not None and self.started and self._row_rests(row):
            raise Refused(f"the row of {row.room} names no look now")
        self.seq = wish.seq
        ended = []
        old = next((w for w in self.wishes.values() if (w.slot, w.source) == (slot, source)), None)
        if old is not None:
            # A renewal: one wish per source in a slot. A kept level stays kept where the renewal keeps levels too.
            self._remove(old.id)
            if keep_level and old.keep_level:
                lamps = set(self.tables.lamps(address) or ())
                wish.kept = {lamp: level for lamp, level in old.kept.items() if lamp in lamps}
                wish.live_kept = {lamp for lamp in old.live_kept if lamp in lamps}
                for lamp in wish.kept:
                    if self.last_wish_sent.get(lamp) == old.id:
                        self.last_wish_sent[lamp] = wish.id
                old.kept = {lamp: level for lamp, level in old.kept.items() if lamp not in lamps}
                old.live_kept = {lamp for lamp in old.live_kept if lamp not in lamps}
            ended.append(old)
        self.wishes[wish.id] = wish
        self._outdate(self.tables.lamps(address) or ())
        for lamp in self.tables.lamps(address) or ():
            self._clear_failure(("level", lamp))
        # Lamps that show its look already count as shown, where it wins on them.
        winning = self._decision().shows.get(wish.id, ())
        for lamp in shown:
            if lamp in winning:
                self.send_gen += 1
                self.shown_gen[lamp] = self.send_gen
                self.shown[lamp] = wish.id
                self.last_wish_sent[lamp] = wish.id
                wish.sent_to.add(lamp)
        if self.started:
            self._watch_end(wish)
        # The row's wish always has an end: a room that was not timed is timed from now.
        if row is not None and self.started and row.room not in self.quiet:
            self._time(row.room)
        self._decide(ended)
        await self._save()
        return wish.id

    async def async_release(self, wish_id: str) -> bool:
        """End a wish by its id; False for an id the engine does not hold (ended, renewed or never given)."""
        if wish_id not in self.wishes:
            return False
        self._decide([self._remove(wish_id)])
        await self._save()
        return True

    def _remove(self, wish_id: str) -> Wish:
        for cancel in [*self.ends.pop(wish_id, []), self.timers.pop(wish_id, lambda: None)]:
            cancel()
        for key in [k for k in self.failures if k[0] == wish_id]:
            self._clear_failure(key)
        self.queued = {(wish, lamp) for wish, lamp in self.queued if wish != wish_id}
        self.gone.pop(wish_id, None)
        return self.wishes.pop(wish_id)

    def _holds(self, condition: str) -> bool:
        try:
            return result_as_boolean(Template(condition, self.hass).async_render())
        except TemplateError as err:
            LOGGER.warning("Condition %s cannot be read: %s", condition, err)
            return False

    def _watch_end(self, wish: Wish) -> None:
        """Track a wish's end: its time, its condition, and a hold's room."""
        cancels = self.ends.setdefault(wish.id, [])
        if wish.presence is not None:

            @callback
            def presence_changed(event: Event[EventStateChangedData]) -> None:
                if wish.id in self.wishes and self._presence(wish, event.data["new_state"]):
                    self._arm(wish)
                    async_dispatcher_send(self.hass, SIGNAL)
                    self.hass.async_create_task(self._save(), "tyc_lightdesk save", eager_start=False)

            cancels.append(async_track_state_change_event(self.hass, [wish.presence], presence_changed))
            # Also over a start: a room that reads someone takes the end away, one clear the time to come keeps it,
            # and a hold without an end lasts until its room was clear for its time.
            self._presence(wish, self.hass.states.get(wish.presence))
        self._arm(wish)
        if wish.condition is not None:
            if not self._holds(wish.condition):
                self._end(wish.id, "its condition does not hold")
                return

            @callback
            def condition_changed(_event: Any, updates: list[TrackTemplateResult]) -> None:
                result = updates[-1].result
                if isinstance(result, TemplateError) or not result_as_boolean(result):
                    self._end(wish.id, "its condition does not hold")

            info = async_track_template_result(
                self.hass, [TrackTemplate(Template(wish.condition, self.hass), None)], condition_changed
            )
            # Its first reading may end the wish at once; the tracker is then removed with its end.
            cancels.append(info.async_remove)
            info.async_refresh()

    @callback
    def _arm(self, wish: Wish) -> None:
        """Set the timer of a wish's end, in place of an earlier one."""
        if cancel := self.timers.pop(wish.id, None):
            cancel()
        if wish.until is not None:

            @callback
            def time_ended(_now: datetime) -> None:
                self._end(wish.id, "its time ended")

            self.timers[wish.id] = async_track_point_in_utc_time(self.hass, time_ended, wish.until)

    def _presence(self, wish: Wish, state: State | None) -> bool:
        """A hold's room reads someone: no end. It reads nobody: the end is its time from now, unless one is to come.
        No reading: no change. Answers whether the end changed."""
        if state is None:
            return False
        if state.state == STATE_ON and wish.until is not None:
            wish.until = None
        elif state.state == STATE_OFF and wish.until is None:
            wish.until = dt_util.utcnow() + timedelta(seconds=wish.clear)
        else:
            return False
        return True

    @callback
    def _end(self, wish_id: str, why: str) -> None:
        if wish_id not in self.wishes:
            return
        wish = self._remove(wish_id)
        LOGGER.debug("Wish %s of %s ended: %s", wish.id, wish.source, why)
        self._decide([wish])
        self.hass.async_create_task(self._save(), "tyc_lightdesk save", eager_start=False)

    # Deciding and sending

    @callback
    def _decide(self, ended: list[Wish] | None = None) -> None:
        """Work every winner out; queue a send to each lamp whose winner is not the wish last sent to it.

        A wish that ended and kept levels moves its owed levels to `self.levels`, persisted across streams, restarts,
        offline returns and winner changes until restored or superseded by an explicit brightness.
        """
        self.decision = self._decision()
        async_dispatcher_send(self.hass, SIGNAL)
        if not self.started:
            self.dropped.extend(ended or ())
            return
        if ended:
            gone = {(wish.slot, wish.source) for wish in ended}
            self._rows_untimed(room for room, row in self.tables.follows.items() if (row.slot, row.source) in gone)
        for wish in ended or ():
            for lamp, level in list(wish.kept.items()):
                is_wled = wled_coordinator(self.hass, lamp) is not None
                if not is_wled and self.last_wish_sent.get(lamp) != wish.id:
                    continue
                del wish.kept[lamp]
                live = lamp in wish.live_kept
                wish.live_kept.discard(lamp)
                if self.tables.room_of(lamp) is not None:
                    self.levels.setdefault(lamp, PendingLevel(level=level, live=live))
        # A kept picture goes only while the wish it was kept beside wins on its lamp.
        self.pictures = {
            lamp: item for lamp, item in self.pictures.items() if self.decision.winners.get(lamp) == item.after
        }
        painting = {(item.after, lamp) for lamp, item in self.pictures.items()}
        shadow = {lamp for room in self.tables.shadow for lamp in self.tables.rooms[room]}
        for wish_id, lamps in self.decision.shows.items():
            if (reservation := self._reservation(wish_id)) is not None:
                self._darken(reservation, lamps)
                continue
            wish = self.wishes[wish_id]
            look = self.tables.looks[wish.look]
            # A lamp Home Assistant cannot reach is not due: it gets the look when it comes back. Nor is a lamp whose
            # kept picture this wish's look would only overwrite.
            due = tuple(
                lamp
                for lamp in lamps
                if self.shown.get(lamp) != wish_id and (wish_id, lamp) not in painting and reachable(self.hass, lamp)
            )
            if not look.again:
                due = tuple(lamp for lamp in due if lamp not in wish.sent_to)
            if look.kind != "values":
                # Goes out whole, once: a queued send of it is checked again when it leaves the queue. While a lamp of
                # it is in shadow, only those lamps make it due: it is held back for the others.
                if shaded := shadow.intersection(lamps):
                    due = tuple(lamp for lamp in due if lamp in shaded)
                due = lamps if due and not any((wish_id, lamp) in self.queued for lamp in lamps) else ()
                if due and self._in_backoff((wish_id, self._target(look, due))):
                    due = ()
            else:
                due = tuple(
                    lamp for lamp in due if (wish_id, lamp) not in self.queued and not self._in_backoff((wish_id, lamp))
                )
            if not due:
                continue
            self.queued.update((wish_id, lamp) for lamp in due)
            if look.kind == "values":
                for lamp in due:
                    self._put(target_of(self.hass, lamp), LookSend(wish_id, (lamp,)))
            else:
                self._put(self._target(look, due), LookSend(wish_id, due))
        for lamp in list(self.levels):
            self._schedule_level(lamp)
        for item in list(self.pictures.values()):
            self._schedule_picture(item)

    @callback
    def _schedule_picture(self, item: PictureSend) -> None:
        """Queue a kept picture, after its winner's look where that is on its way."""
        if item.lamp in self.picture_queued or (item.after, item.lamp) in self.queued:
            return
        if not reachable(self.hass, item.lamp):
            if self._gives_way(item):
                del self.pictures[item.lamp]
            return
        if self._in_backoff(("picture", item.lamp)):
            return
        self.picture_queued.add(item.lamp)
        self._put(target_of(self.hass, item.lamp), item)

    def _gives_way(self, item: PictureSend) -> bool:
        """Whether the lamp gets its winner's look where its picture does not go out."""
        wish = self.wishes.get(item.after) if item.after else None
        return wish is not None and self.tables.looks[wish.look].again

    def _got_look(self, lamp: str, wish: Wish) -> bool:
        """Whether the lamp got the wish's look: it shows it, or the look went out once and is not sent again."""
        return self.shown.get(lamp) == wish.id or (not self.tables.looks[wish.look].again and lamp in wish.sent_to)

    @callback
    def _schedule_level(self, lamp: str) -> None:
        """Queue a pending level restore when due and not already accompanying a queued LookSend."""
        pending = self.levels.get(lamp)
        if pending is None or lamp in self.level_queued or lamp in self.pending_outside:
            return
        if not reachable(self.hass, lamp):
            return
        if self._in_backoff(("level", lamp)):
            return
        in_shadow = self.tables.room_of(lamp) in self.tables.shadow
        if in_shadow and pending.shadow_done:
            return
        is_wled = wled_coordinator(self.hass, lamp) is not None
        winner = self.winner(lamp)
        if winner is None or isinstance(winner, Reservation):
            return
        if winner.id not in self.decision.shows or lamp not in self.decision.shows[winner.id]:
            return
        if (winner.id, lamp) in self.queued:
            return
        if not self._got_look(lamp, winner):
            return
        look = self.tables.looks[winner.look]
        if not is_wled:
            if look.kind == "values" and not look.body["state"]:
                return
            state = self.hass.states.get(lamp)
            if state is None or state.state != STATE_ON:
                # Beneath a look that is not sent again a dark lamp is owed nothing, unless a kept picture lights it.
                dark = state is not None and state.state == STATE_OFF and self.shown.get(lamp) != winner.id
                if dark and lamp not in self.pictures and self._consume_level(lamp, shadow=in_shadow):
                    self.hass.async_create_task(self._save(), "tyc_lightdesk save", eager_start=False)
                return
        self.level_queued.add(lamp)
        self._put(target_of(self.hass, lamp), LevelSend(lamp))

    def _capture_level(self, lamp: str) -> int | None:
        """Read a lamp's pre-override level: pending debt first, active kept wish, WLED master bri, else lit level."""
        if lamp in self.levels:
            return self.levels[lamp].level
        for active in sorted(self.wishes.values(), key=lambda w: w.seq):
            if active.keep_level and lamp in active.kept:
                return active.kept[lamp]
        if (coord := wled_coordinator(self.hass, lamp)) is not None:
            bri = getattr(coord.data.state, "brightness", None)
            if isinstance(bri, (int, float)) and not isinstance(bri, bool) and 1 <= int(bri) <= 255:
                return int(bri)
        state = self.hass.states.get(lamp)
        if state and state.state == STATE_ON and state.attributes.get("brightness"):
            return int(state.attributes["brightness"])
        return None

    def _has_live_debt(self, lamp: str) -> bool:
        if lamp in self.levels and self.levels[lamp].live:
            return True
        return any(w.keep_level and lamp in w.live_kept for w in self.wishes.values())

    @callback
    def _consume_level(self, lamp: str, *, shadow: bool) -> bool:
        pending = self.levels.get(lamp)
        self._clear_failure(("level", lamp))
        if pending is None:
            return False
        if shadow and pending.live:
            if pending.shadow_done:
                return False
            pending.shadow_done = True
            return True
        self.levels.pop(lamp, None)
        return True

    def _current_device_brightness(self, lamp: str) -> int | None:
        if (coord := wled_coordinator(self.hass, lamp)) is not None:
            bri = getattr(coord.data.state, "brightness", None)
            if isinstance(bri, (int, float)) and not isinstance(bri, bool) and 1 <= int(bri) <= 255:
                return int(bri)
            return None
        state = self.hass.states.get(lamp)
        if state is not None and state.state == STATE_ON:
            bri = state.attributes.get("brightness")
            if isinstance(bri, (int, float)) and not isinstance(bri, bool) and 1 <= int(bri) <= 255:
                return int(bri)
        return None

    def _decision(self) -> Decision:
        return decide(self.tables, self.wishes.values(), self.reservations.values(), self._beside())

    def _beside(self) -> frozenset[tuple[str, str]]:
        """(reservation, lamp) where the stream runs and its source's row lets a look that goes out whole pass."""
        registry = er.async_get(self.hass)
        pairs = set()
        for reservation in self.reservations.values():
            allowed = self.tables.beside.get(reservation.source, ())
            if reservation.answer != ARMED or not allowed:
                continue
            for lamp in reservation.streamed(self.tables):
                if (entry := registry.async_get(lamp)) is not None and entry.platform in allowed:
                    pairs.add((reservation.id, lamp))
        return frozenset(pairs)

    def _reservation(self, holder: str) -> Reservation | None:
        return next((reservation for reservation in self.reservations.values() if reservation.id == holder), None)

    def _streams(self, lamp: str) -> bool:
        """Whether a stream that runs drives the lamp: its reservation wins on the lamp, its player answered that it
        runs, and the lamp is the stream's own, not one the reservation only darkens."""
        reservation = self._reservation(self.decision.winners.get(lamp, ""))
        return reservation is not None and reservation.answer == ARMED and lamp in reservation.streamed(self.tables)

    @callback
    def _darken(self, reservation: Reservation, lamps: tuple[str, ...]) -> None:
        """A stream's own lamps show the stream, nothing the engine sent; the lamps it darkens get an off. As for a
        look: a lamp Home Assistant cannot reach is not due and gets the off when it comes back, and an off that did
        not go out waits for its retry."""
        streamed = set(reservation.streamed(self.tables))
        due: dict[str, list[str]] = {}
        for lamp in lamps:
            if lamp in streamed:
                self.shown.pop(lamp, None)
                self.send_gen += 1
                self.shown_gen[lamp] = self.send_gen
            elif (
                self.shown.get(lamp) != reservation.id
                and (reservation.id, lamp) not in self.queued
                and reachable(self.hass, lamp)
            ):
                due.setdefault(target_of(self.hass, lamp), []).append(lamp)
        for target, group in due.items():
            if self._in_backoff((reservation.id, target)):
                continue
            self.queued.update((reservation.id, lamp) for lamp in group)
            self._put(target, DarkSend(reservation.id, tuple(group)))

    def _target(self, look: Look, lamps: tuple[str, ...]) -> str:
        """The queue of a look that goes out whole: its scene's or preset's target, or its lamps' targets together."""
        if entity := entity_of(look):
            return target_of(self.hass, entity)
        return " ".join(sorted({target_of(self.hass, lamp) for lamp in lamps}))

    @callback
    def _put(self, target: str, item: Item) -> None:
        queue = self.queues.setdefault(target, Queue())
        self.handed += 1
        if isinstance(item, Part):
            self.commands[self.handed] = item
            queue.commands.append((self.handed, item))
        else:
            queue.sends.append((self.handed, item))
        self._kick()

    @callback
    def _kick(self) -> None:
        if self.started and not self.kicked:
            self.kicked = True
            self.hass.async_create_task(self._start_soon(), "tyc_lightdesk queues", eager_start=False)

    async def _start_soon(self) -> None:
        self.kicked = False
        self._start_free()

    @callback
    def _start_free(self) -> None:
        """Start what may run now: per queue whose targets are all free its next item, commands first and then the
        older first. A send to several targets takes them all at once or none, so that it holds no free target up."""
        for wait in list(self.turn_waits):
            target, turn = wait
            if turn.cancelled():
                self.turn_waits.remove(wait)
            elif target not in self.busy:
                self.busy.add(target)
                self.turn_waits.remove(wait)
                turn.set_result(None)
        ready = []
        for target, queue in self.queues.items():
            if queue.commands and not self._behind(*queue.commands[0]):
                ready.append((False, queue.commands[0][0], target, queue.commands))
            elif queue.sends:
                ready.append((True, queue.sends[0][0], target, queue.sends))
        for _, number, target, items in sorted(ready, key=lambda entry: entry[:2]):
            if self.busy.isdisjoint(targets := target.split(" ")):
                self.busy.update(targets)
                _, item = items.popleft()
                self.hass.async_create_task(
                    self._work(target, number, item), f"tyc_lightdesk send {target}", eager_start=False
                )

    def _behind(self, number: int, part: Part) -> bool:
        """Whether an older command for a lamp of this one still waits or runs, on whichever targets."""
        lamps = set(part.lamps)
        return any(
            older < number and other.command is not part.command and not lamps.isdisjoint(other.lamps)
            for older, other in self.commands.items()
        )

    async def _work(self, target: str, number: int, item: Item) -> None:
        try:
            if isinstance(item, LookSend):
                await self._send_look(target, item)
            elif isinstance(item, LevelSend):
                await self._send_level(target, item)
            elif isinstance(item, DarkSend):
                await self._send_dark(target, item)
            elif isinstance(item, PictureSend):
                await self._send_picture(target, item)
            else:
                await self._run(target, item)
        except Exception:
            LOGGER.exception("Send %s to %s failed", item, target)
        finally:
            self.busy.difference_update(target.split(" "))
            self.commands.pop(number, None)
        self._start_free()

    @asynccontextmanager
    async def _turn(self, target: str):
        """Hold one more target during a send that runs."""
        if target in self.busy:
            turn: asyncio.Future[None] = self.hass.loop.create_future()
            self.turn_waits.append((target, turn))
            await turn
        else:
            self.busy.add(target)
        try:
            yield
        finally:
            self.busy.discard(target)
            self._start_free()

    @callback
    def _stamp_before_send(
        self, calls: list[Call], lamps: tuple[str, ...], look: Look | None, off: tuple[str, ...] = ()
    ) -> list[int]:
        """Stamp engine off timestamps and count the calls on their way to each lamp before calling services. `off`:
        the lamps the calls switch off where the calls do not say so themselves (a group's toggle, a step)."""
        now = self.hass.loop.time()
        explicit = [b for b in _explicit_brightnesses(calls) if 1 <= b <= 255]
        turns_off = _calls_turn_off(look, calls)
        for lamp in lamps:
            self.sending[lamp] = self.sending.get(lamp, 0) + 1
            if turns_off or lamp in off:
                self.sent_off[lamp] = now
            elif self.fades.get(lamp, now) > now:
                self.fades[lamp] = now  # this call ends a fade to off that is under way
        for domain, action, _data, called in calls:
            if (domain, action) == ("light", "turn_off") and called:
                ids = called.get("entity_id", [])
                for lamp in [ids] if isinstance(ids, str) else ids:
                    self.sent_off[lamp] = now
        return explicit

    @callback
    def _commit_expected_brightness(self, explicit: list[int], turns_off: bool, lamps: tuple[str, ...]) -> None:
        """Commit the brightnesses a live send may have brought about, or a recorded shadow send would have."""
        for lamp in lamps:
            cur = self._current_device_brightness(lamp)
            if explicit:
                vals = set(explicit)
                if cur is not None:
                    vals.add(cur)
                self.expected_brightness[lamp] = vals
            elif turns_off:
                if wled_coordinator(self.hass, lamp) is None:
                    self.expected_brightness.pop(lamp, None)
                elif cur is not None:
                    self.expected_brightness.setdefault(lamp, set()).add(cur)
            elif cur is not None:
                self.expected_brightness.setdefault(lamp, set()).add(cur)

    async def _send(
        self,
        target: str,
        calls: list[Call],
        lamps: tuple[str, ...],
        by: str,
        automatic: bool = True,
        each: bool = False,
        whole: bool = False,
        look: str | None = None,
        sent_calls: list[Call] | None = None,
        off: tuple[str, ...] = (),
    ) -> Answer:
        """Send, and record the answer as the target's last send and as the last send to each room of the lamps.

        What would reach a lamp of a room in shadow is recorded and not sent: a call to lamps by name loses those
        lamps; a look that goes out `whole` and reaches such a lamp goes nowhere, to none of its lamps. A call to a
        room's group goes out whole. `off`: the lamps the calls switch off where the calls do not say so themselves.
        """
        look_obj = self.tables.looks.get(look) if look else None
        shadow = tuple(lamp for lamp in lamps if self.tables.room_of(lamp) in self.tables.shadow)
        if shadow:
            calls = self._shadow(target, calls, lamps, shadow, by, automatic, whole, look, look_obj, off)
            if not calls:
                return Answer(SHADOW)
            lamps = tuple(lamp for lamp in lamps if lamp not in shadow)
        explicit = self._stamp_before_send(calls, lamps, look_obj, off)
        turns_off = _calls_turn_off(look_obj, calls) or (bool(lamps) and set(lamps) <= set(off))
        sent_calls = [] if sent_calls is None else sent_calls
        try:
            answer = await async_send(self.hass, calls, each, sent_calls)
        finally:
            for lamp in lamps:
                if (count := self.sending.get(lamp, 0) - 1) > 0:
                    self.sending[lamp] = count
                else:
                    self.sending.pop(lamp, None)
        if answer.answer == REFUSED:
            for domain, action, _, called in (call for call in calls if call not in sent_calls):
                ids = (called or {}).get("entity_id", [])
                ids = [ids] if isinstance(ids, str) else list(ids)
                if (domain, action) == ("light", "turn_off") and set(called or ()) != {"entity_id"}:
                    ids += lamps  # it names them by their area or device
                for lamp in self._expand_entities(ids):
                    self.fades.pop(lamp, None)
        # A call that was refused or got no answer may have changed the lamps all the same.
        if explicit or answer.answer != REFUSED:
            self._commit_expected_brightness(explicit, turns_off, lamps)
        if explicit and answer.answer == SENT:
            for lamp in lamps:
                self.booting.pop(lamp, None)  # its boot level is overwritten
        return self._record(target, calls, lamps, by, answer, look)

    async def _send_look_to(
        self,
        target: str,
        look: Look,
        lamps: tuple[str, ...],
        by: str,
        automatic: bool = True,
        each: bool = False,
        prepared: list[Call] | None = None,
        sent_calls: list[Call] | None = None,
    ) -> Answer:
        """Send a look: a template in its action calls that cannot be rendered now refuses the send."""
        if prepared is None:
            try:
                calls = calls_for(self.hass, look, lamps)
            except HomeAssistantError as err:
                # Home Assistant names the template's own error as the cause.
                why = f"look {look.name}: {err.__cause__ or err}"
                return self._record(target, [], lamps, by, Answer(REFUSED, why), look.name)
        else:
            calls = prepared
        return await self._send(target, calls, lamps, by, automatic, each, look.kind != "values", look.name, sent_calls)

    def _record(
        self, target: str, calls: list[Call], lamps: tuple[str, ...], by: str, answer: Answer, look: str | None
    ) -> Answer:
        record = Record(dt_util.utcnow(), describe(calls), answer.answer, answer.why, by)
        self.sent[target] = record
        for room in {self.tables.room_of(lamp) for lamp in lamps} - {None}:
            self.room_sent.setdefault(room, {})[target] = record
        self._note(answer.answer, target, calls, lamps, by, answer.why, look)
        if answer.answer != SENT:
            LOGGER.warning("Send to %s %s: %s", target, answer.answer, answer.why)
        async_dispatcher_send(self.hass, SIGNAL)
        return answer

    def _shadow(
        self,
        target: str,
        calls: list[Call],
        lamps: tuple[str, ...],
        shadow: tuple[str, ...],
        by: str,
        automatic: bool,
        whole: bool,
        look: str | None,
        look_obj: Look | None = None,
        off_lamps: tuple[str, ...] = (),
    ) -> list[Call]:
        """Record what would reach the lamps in shadow; give back what may still go to the others. A look that goes
        out whole (a scene, a preset, action calls) cannot leave a lamp out: it is held back for all its lamps, and
        recorded for all of them. Any other send is of calls to lamps by name."""
        would: list[Call] = list(calls) if whole else []
        rest: list[Call] = []
        for domain, action, data, called in calls if not whole else ():
            ids = called["entity_id"]
            if mine := [lamp for lamp in ids if lamp in shadow]:
                would.append((domain, action, data, {**called, "entity_id": mine}))
            if others := [lamp for lamp in ids if lamp not in shadow]:
                rest.append((domain, action, data, {**called, "entity_id": others}))
        if not would:
            return rest
        self._note(SHADOW, target, would, lamps if whole else shadow, by, None, look)
        explicit = [b for b in _explicit_brightnesses(would) if 1 <= b <= 255]
        off = _calls_turn_off(look_obj, would) or set(shadow) <= set(off_lamps)
        self._commit_expected_brightness(explicit, off, shadow)
        if automatic:
            for lamp in shadow:
                self.would[lamp] = (self.hass.loop.time(), STATE_OFF if off else STATE_ON)
        return rest

    def _append_record(self, entry: dict[str, Any]) -> None:
        if len(self.record) == self.record.maxlen:
            self.evicted += 1
        self.record.append(entry)

    def _note(
        self,
        kind: str,
        target: str,
        calls: list[Call],
        lamps: tuple[str, ...],
        by: str | None,
        why: str | None,
        look: str | None,
    ) -> None:
        """An entry of the engine's own record: beside each call as the sent record names it, its data."""
        rooms = sorted({self.tables.room_of(lamp) for lamp in lamps} - {None})
        entry = {"time": dt_util.utcnow().isoformat(), "kind": kind, "target": target, "calls": list(describe(calls))}
        entry.update({"data": [data for _, _, data, _ in calls], "lamps": list(lamps), "rooms": rooms, "by": by})
        if look:
            entry["look"] = look
        if why:
            entry["why"] = why
        self._append_record(entry)

    async def _deliver_wled_level(self, lamp: str, *, off_target: bool) -> bool:
        """Send or shadow-record a pending WLED master brightness restore on `lamp`."""
        pending = self.levels.get(lamp)
        if pending is None or lamp in self.pending_outside or not reachable(self.hass, lamp):
            return False
        if self._in_backoff(("level", lamp)):
            return False
        in_shadow = self.tables.room_of(lamp) in self.tables.shadow
        if in_shadow and pending.shadow_done:
            return False
        # The write keeps a dark board dark: WLED lights a board on a positive bri without an explicit off. A look that
        # lights the board lights it at this master.
        coord = wled_coordinator(self.hass, lamp)
        dark = off_target or (coord is not None and getattr(coord.data.state, "on", None) is False)
        payload: dict[str, Any] = {"on": False, "bri": pending.level} if dark else {"bri": pending.level}
        calls: list[Call] = [("wled", "master", payload, {"entity_id": [lamp]})]
        answer = await self._send(target_of(self.hass, lamp), calls, (lamp,), "a kept level", automatic=False)
        if answer.answer == SENT:
            self.levels.pop(lamp, None)
            self._clear_failure(("level", lamp))
            return True
        if answer.answer == SHADOW:
            pending.shadow_done = True
            if not pending.live:
                self.levels.pop(lamp, None)
            self._clear_failure(("level", lamp))
            return True
        self._note_failure(("level", lamp), (lamp,), immediate=True, owed=True)
        return False

    async def _send_look(self, target: str, item: LookSend) -> None:
        """A send counts as queued until it is done, so that no decision meanwhile queues it again. Then the engine
        decides again: the wish may have ended or lost while its look was on the way, or a lamp came back; an end
        gives back the levels it kept."""
        try:
            wish = await self._send_look_now(target, item)
        finally:
            self.queued -= {(item.wish, lamp) for lamp in item.lamps}
        if wish is not None:
            self._decide(None if wish.id in self.wishes else [wish])
            await self._save()

    async def _send_look_now(self, target: str, item: LookSend) -> Wish | None:
        """Answers the wish whose look was sent, or that ended or lost while its send was under way."""
        wish = self.wishes.get(item.wish)
        showing = self.decision.shows.get(item.wish, ())
        lamps = tuple(lamp for lamp in item.lamps if lamp in showing)
        if wish is None or not lamps:
            return None
        if all(self.shown.get(lamp) == wish.id for lamp in lamps):
            return None  # a change from outside took the place of its retry while it waited
        look = self.tables.looks[wish.look]
        if reason := gone(self.hass, look):
            if self.gone.get(wish.id) != reason:
                LOGGER.warning("Look %s of %s is gone, nothing is sent: %s", look.name, wish.source, reason)
                self.gone[wish.id] = reason
                async_dispatcher_send(self.hass, SIGNAL)
            return None
        if self.gone.pop(wish.id, None) is not None:
            async_dispatcher_send(self.hass, SIGNAL)
        if look.kind != "values":
            lamps = showing
            if any(not reachable(self.hass, entity) for entity in look_entities(look)):
                async_dispatcher_send(self.hass, SIGNAL)
                return None
        # A lamp Home Assistant cannot reach gets the look when it comes back.
        lamps = tuple(lamp for lamp in lamps if reachable(self.hass, lamp))
        if not lamps:
            return None
        fail_key = (wish.id, lamps[0] if look.kind == "values" else target)
        try:
            calls = calls_for(self.hass, look, lamps)
        except HomeAssistantError as err:
            why = f"look {look.name}: {err.__cause__ or err}"
            self._record(target, [], lamps, f"wish {wish.id} of {wish.source}", Answer(REFUSED, why), look.name)
            self._note_failure(fail_key, lamps)
            return None
        sets_level = _calls_set_level(look, calls)
        turns_off = _calls_turn_off(look, calls)
        if wish.keep_level:
            await self._keep_levels(wish, lamps)
        held_targets = set(target.split(" "))
        if not wish.keep_level and not sets_level and not turns_off:
            for lamp in lamps:
                if lamp in self.levels and wled_coordinator(self.hass, lamp) is not None:
                    lamp_target = target_of(self.hass, lamp)
                    if lamp_target in held_targets:
                        await self._deliver_wled_level(lamp, off_target=False)
                    else:
                        async with self._turn(lamp_target):
                            await self._deliver_wled_level(lamp, off_target=False)
        if not set(lamps) <= set(self.decision.shows.get(wish.id, ())):
            return wish  # it ended or lost while its levels were stored or a restore was on its way
        self.send_gen += 1
        gen = self.send_gen
        made: list[Call] = []
        by = f"wish {wish.id} of {wish.source}"
        answer = await self._send_look_to(target, look, lamps, by, prepared=calls, sent_calls=made)
        # A look that may not go again counts as sent once its last call was made, answered or not.
        whole = not look.again and len(made) == len(calls) - 1
        if answer.answer == REFUSED or (answer.answer == NO_ANSWER and not whole):
            # Nobody knows what the lamps show now: no look counts as shown on them.
            for lamp in lamps:
                if gen >= self.shown_gen.get(lamp, 0):
                    self.shown_gen[lamp] = gen
                    self.shown.pop(lamp, None)
            await self._save()
            if wish.id not in self.wishes:
                return wish
            self._note_failure(fail_key, lamps, late=answer.answer == NO_ANSWER or look.kind == "actions")
            return None
        self._clear_failure(fail_key)
        self._clear_failures_beneath(wish.id, lamps)
        if answer.answer == SHADOW:
            # Held back by a room in shadow: shown there only, and it goes to its other lamps once none is in shadow.
            lamps = tuple(lamp for lamp in lamps if self.tables.room_of(lamp) in self.tables.shadow)
        counted = self._count_sent(wish, lamps, shadow=answer.answer == SHADOW)
        if sets_level and not wish.keep_level:
            for lamp in lamps if look.again else counted:  # it is newer than what a lamp was owed
                self._consume_level(lamp, shadow=(answer.answer == SHADOW))
        for lamp in lamps:
            current_winner = self.decision.winners.get(lamp)
            self.last_wish_sent[lamp] = wish.id
            if gen >= self.shown_gen.get(lamp, 0):
                self.shown_gen[lamp] = gen
                self.shown[lamp] = wish.id
            if current_winner == wish.id and lamp in self.levels:
                if wled_coordinator(self.hass, lamp) is not None:
                    if turns_off:
                        lamp_target = target_of(self.hass, lamp)
                        if lamp_target in held_targets:
                            await self._deliver_wled_level(lamp, off_target=True)
                        else:
                            async with self._turn(lamp_target):
                                await self._deliver_wled_level(lamp, off_target=True)
                    else:
                        self._schedule_level(lamp)
                elif turns_off or (st := self.hass.states.get(lamp)) is None or st.state != STATE_ON:
                    self._consume_level(lamp, shadow=(answer.answer == SHADOW))
                else:
                    self._schedule_level(lamp)
        return wish

    async def _keep_levels(self, wish: Wish, lamps: tuple[str, ...]) -> None:
        """Take over and store the lamps' own levels before the wish's first call: a call that is refused, late or cut
        by a kill may have changed them. With a lamp in shadow the look is held back and only those lamps count."""
        shaded = tuple(lamp for lamp in lamps if self.tables.room_of(lamp) in self.tables.shadow)
        before = (dict(wish.kept), set(wish.live_kept))
        for lamp in shaded or lamps:
            live = not shaded or self._has_live_debt(lamp)
            if lamp not in wish.kept and (level := self._capture_level(lamp)) is not None:
                wish.kept[lamp] = level
            if live and lamp in wish.kept:
                wish.live_kept.add(lamp)
            self.levels.pop(lamp, None)
            self.last_wish_sent[lamp] = wish.id
        if (wish.kept, wish.live_kept) != before:
            await self._save()

    async def _send_level(self, target: str, item: LevelSend) -> None:
        """Deliver a pending level restore if still owed to the lamp's current winner."""
        try:
            await self._send_level_now(target, item.lamp)
        finally:
            self.level_queued.discard(item.lamp)

    async def _send_level_now(self, target: str, lamp: str) -> None:
        pending = self.levels.get(lamp)
        if (
            pending is None
            or lamp in self.pending_outside
            or self.tables.room_of(lamp) is None
            or not reachable(self.hass, lamp)
        ):
            return
        if self._in_backoff(("level", lamp)):
            return
        in_shadow = self.tables.room_of(lamp) in self.tables.shadow
        if in_shadow and pending.shadow_done:
            return
        coord = wled_coordinator(self.hass, lamp)
        winner = self.winner(lamp)
        if winner is None or isinstance(winner, Reservation):
            return
        if not self._got_look(lamp, winner):
            return
        look = self.tables.looks[winner.look]
        try:
            look_calls = calls_for(self.hass, look, (lamp,))
        except HomeAssistantError:
            return
        if _calls_set_level(look, look_calls):
            # A lamp that does not show such a look, which is not sent again, is owed its level until the next one.
            if self.shown.get(lamp) == winner.id and self._consume_level(lamp, shadow=in_shadow):
                await self._save()
            return
        off_target = _calls_turn_off(look, look_calls)
        if coord is not None:
            if await self._deliver_wled_level(lamp, off_target=off_target):
                await self._save()
            return
        state = self.hass.states.get(lamp)
        if off_target or state is None or state.state != STATE_ON:
            if self._consume_level(lamp, shadow=in_shadow):
                await self._save()
            return
        calls = [("light", "turn_on", {"brightness": pending.level}, {"entity_id": [lamp]})]
        answer = await self._send(target, calls, (lamp,), "a kept level", automatic=False)
        if answer.answer == SENT:
            self.levels.pop(lamp, None)
            self._clear_failure(("level", lamp))
            await self._save()
        elif answer.answer == SHADOW:
            if self._consume_level(lamp, shadow=True):
                await self._save()
        else:
            self._note_failure(("level", lamp), (lamp,), immediate=True, owed=True)

    async def _send_dark(self, target: str, item: DarkSend) -> None:
        """As for a look, the engine decides again once the off went out: the reservation may have ended while it was
        on the way. An off that was refused or got no answer is tried again as a look is."""
        answer = None
        gen = 0
        try:
            showing = self.decision.shows.get(item.reservation, ())
            lamps = tuple(lamp for lamp in item.lamps if lamp in showing and reachable(self.hass, lamp))
            if lamps:
                self.send_gen += 1
                gen = self.send_gen
                calls: list[Call] = [("light", "turn_off", {}, {"entity_id": list(lamps)})]
                answer = await self._send(target, calls, lamps, f"reservation {item.reservation}")
        finally:
            self.queued -= {(item.reservation, lamp) for lamp in item.lamps}
        if answer is None:
            return
        key = (item.reservation, target)
        if answer.answer not in (SENT, SHADOW):
            if self._reservation(item.reservation) is not None:
                self._note_failure(key, lamps, late=answer.answer == NO_ANSWER)
            return
        self._clear_failure(key)
        for lamp in lamps:
            if gen >= self.shown_gen.get(lamp, 0):
                self.shown_gen[lamp] = gen
                self.shown[lamp] = item.reservation
        self._clear_failures_beneath(item.reservation, lamps)
        self._decide()
        await self._save()

    async def _send_picture(self, target: str, item: PictureSend) -> None:
        """A kept picture goes out while its lamp is in the tables and the wish it was kept beside still wins. Then the
        engine decides again: a picture that did not go out gives way to its winner's look, or, where that may not go
        again or nothing wins, is tried again as a look is."""
        lamp, key = item.lamp, ("picture", item.lamp)
        try:
            if self.pictures.get(lamp) is not item or not reachable(self.hass, lamp):
                return
            values = {key: value for key, value in item.picture.items() if key != "state"}
            action = "turn_on" if item.picture["state"] == STATE_ON else "turn_off"
            calls: list[Call] = [("light", action, values, {"entity_id": [lamp]})]
            self.send_gen += 1
            gen = self.send_gen
            answer = await self._send(target, calls, (lamp,), "a kept picture")
            if answer.answer in (SENT, SHADOW):
                self._clear_failure(key)
                if item.after is not None and gen >= self.shown_gen.get(lamp, 0):
                    self.shown_gen[lamp] = gen
                    self.shown[lamp] = item.after
            elif self.pictures.get(lamp) is item and not self._gives_way(item):
                self._note_failure(key, (lamp,), immediate=True, late=answer.answer == NO_ANSWER)
                if self.failures[key].until < math.inf:
                    return
                self._clear_failure(key)
            if self.pictures.get(lamp) is item:
                del self.pictures[lamp]
        finally:
            self.picture_queued.discard(lamp)
            self._decide()
        await self._save()

    # Streams

    async def async_reserve(
        self,
        *,
        source: str,
        session: str,
        arm: str,
        address: str,
        darken: str | None = None,
        keep: bool = False,
    ) -> dict[str, Any]:
        """Reserve a stream's lamps for one session and arm, before its first frame; refuse it with the reason.

        The reservation takes its source's highest slot. A new arm of the source replaces the reservation of the arm
        before, whose lamps stay reserved until an answer settles the new arm. Answers which lamps a higher slot holds.
        """
        if source not in self.tables.sources:
            raise Refused(f"{source!r} is no source")
        rank = {slot: index for index, slot in enumerate(self.tables.slots)}
        old = self.reservations.get(source)
        reservation = Reservation(
            id=ulid_now(),
            seq=self.seq + 1,
            source=source,
            slot=min(self.tables.sources[source], key=rank.__getitem__),
            session=session,
            arm=arm,
            address=address,
            darken=darken,
            keep=keep,
        )
        if reason := reservation_misfits(self.tables, reservation):
            raise Refused(reason)
        if old is not None and (old.session, old.arm, old.address, old.darken, old.keep) == (
            session,
            arm,
            address,
            darken,
            keep,
        ):
            return self._reserved(old)  # asked again
        self.seq = reservation.seq
        if old is not None:
            del self.reservations[source]
            reservation.previous = tuple(dict.fromkeys((old.address, *old.previous)))
            darkened = set(reservation.darkened(self.tables))
            if keep:
                reservation.picture = {lamp: kept for lamp, kept in old.picture.items() if lamp in darkened}
            old.picture = {lamp: kept for lamp, kept in old.picture.items() if lamp not in reservation.picture}
            for lamp, holder in self.shown.items():
                if holder == old.id and lamp in darkened:
                    self.shown[lamp] = reservation.id
        if keep:
            before = self._decision()
            for lamp in reservation.darkened(self.tables):
                # Do not capture an earlier unkept arm's own darkness as the pre-stream picture.
                if lamp in reservation.picture or self.shown.get(lamp) == reservation.id:
                    continue
                # Another stream's reservation that held the lamp is no wish to come back to.
                winner = before.winners.get(lamp)
                if winner not in self.wishes:
                    winner = None
                once = winner is None or not self.tables.looks[self.wishes[winner].look].again
                if (owed := self.pictures.get(lamp)) is not None:
                    # Still dark by the stream before: what it showed before that one.
                    reservation.picture[lamp] = {"winner": winner, "once": once, "state": owed.picture}
                elif (state := self.hass.states.get(lamp)) is not None and state.state in (STATE_ON, STATE_OFF):
                    reservation.picture[lamp] = {"winner": winner, "once": once, "state": picture_of(state)}
        self.reservations[source] = reservation
        LOGGER.info(
            "Stream of %s reserved for session %s, arm %s: %s%s",
            source,
            session,
            arm,
            address,
            f", darkening {darken}" if darken else "",
        )
        if old is not None:
            self._let_go(old, restore=True, kept=self.tables.lamps(address) or ())
        else:
            self._decide()
        await self._save()
        return self._reserved(reservation)

    def _reserved(self, reservation: Reservation) -> dict[str, Any]:
        answer: dict[str, Any] = {"result": "reserved", "id": reservation.id}
        lost = {
            lamp: f"held by {holder.source} in slot {holder.slot}"
            for lamp in reservation.lamps(self.tables)
            if (holder := self.winner(lamp)) is not None and holder.id != reservation.id
        }
        if lost:
            answer["waits"] = lost
        return answer

    async def async_released(
        self, *, source: str, session: str, arm: str, armed: Any = None, restore: bool = True
    ) -> dict[str, Any]:
        """What a stream's player answered for a session and an arm.

        `armed` false: the stream stopped, its lamps come back. True: it runs. Anything else, or none: unknown, and the
        lamps stay reserved. An answer for another session or arm than the source's reservation changes nothing.
        """
        reservation = self.reservations.get(source)
        if reservation is None or (reservation.session, reservation.arm) != (session, arm):
            why = (
                f"the reservation of {source} is for session {reservation.session}, arm {reservation.arm}"
                if reservation
                else f"{source} holds no reservation"
            )
            LOGGER.info("Answer for session %s, arm %s of %s changes nothing: %s", session, arm, source, why)
            return {"result": "nothing", "why": why}
        if not isinstance(armed, bool):
            reservation.answer = UNKNOWN
            LOGGER.warning(
                "Stream of %s, session %s, arm %s: its player's answer has no armed state; its lamps stay reserved",
                source,
                session,
                arm,
            )
            self._decide()
            await self._save()
            return {"result": UNKNOWN}
        if armed:
            reservation.answer = ARMED
            driven = self.tables.lamps(reservation.address) or ()
            self._stream_ended(lamp for lamp in reservation.streamed(self.tables) if lamp not in driven)
            reservation.previous = ()
            self._decide()
            await self._save()
            return {"result": ARMED}
        del self.reservations[source]
        LOGGER.info("Stream of %s, session %s, arm %s stopped: its lamps come back", source, session, arm)
        self._let_go(reservation, restore=restore)
        await self._save()
        return {"result": "released"}

    @callback
    def _outdate(self, lamps: tuple[str, ...]) -> None:
        """A wish, a command or an off by hand came for these lamps after a stream kept their picture: the picture
        no longer outlives the wish it was made under."""
        kept = [
            reservation.picture[lamp]
            for reservation in self.reservations.values()
            for lamp in lamps
            if reservation.picture.get(lamp, {}).get("once", False)
        ]
        for picture in kept:
            picture["once"] = False
        if kept:
            self.hass.async_create_task(self._save(), "tyc_lightdesk save", eager_start=False)

    @callback
    def _stream_ended(self, lamps: Iterable[str]) -> None:
        now = self.hass.loop.time()
        for lamp in lamps:
            self.let_go[lamp] = now

    @callback
    def _let_go(self, reservation: Reservation, restore: bool, kept: tuple[str, ...] = ()) -> None:
        """A reservation that ended: each of its lamps gets the look that wins on it now, once. Where it kept the
        picture of a lamp it darkened and the release asks for it, that lamp gets its picture back instead, while the
        lamp is still dark by it and the wish that won on it at the reserve wins again. It gets it too where nothing
        wins and nothing came for the lamp since, if no wish won at the reserve or that wish ended and its look was not
        to be sent again. Where that wish's look goes out whole to other lamps of it, the picture follows that look."""
        self.queued = {(holder, lamp) for holder, lamp in self.queued if holder != reservation.id}
        for key in [key for key in self.failures if key[0] == reservation.id]:
            self._clear_failure(key)
        # A bridge ends its stream by switching the lamps off itself, with no sender: not those a new arm drives on.
        self._stream_ended(lamp for lamp in reservation.streamed(self.tables) if lamp not in kept)
        self.decision = self._decision()
        darkened = set(reservation.darkened(self.tables))
        reservation.picture = {lamp: kept for lamp, kept in reservation.picture.items() if lamp in darkened}
        for lamp, kept in reservation.picture.items() if restore else ():
            after = self.decision.winners.get(lamp)
            if after is not None:
                back = after == kept["winner"] and after in self.wishes
            else:
                lit = (state := self.hass.states.get(lamp)) is not None and state.state == STATE_ON
                once = kept.get("once", kept["winner"] is None)  # a store of v0.2 has no such key
                back = once and kept["winner"] not in self.wishes and not lit
            if self.shown.get(lamp) != reservation.id or not back:
                continue
            self._clear_failure(("picture", lamp))
            self.pictures[lamp] = PictureSend(lamp, kept["state"], after)
        self._decide()

    def why_waiting(self) -> dict[str, dict[str, str]]:
        """Per wish, the lamps of its address it does not show, and why."""
        why: dict[str, dict[str, str]] = {}
        for wish in self.wishes.values():
            showing = set(self.decision.shows.get(wish.id, ()))
            look = self.tables.looks[wish.look]
            unreachable = (
                next(
                    (
                        entity
                        for entity in look_entities(look)
                        if self.hass.states.get(entity) is not None and not reachable(self.hass, entity)
                    ),
                    None,
                )
                if wish.id not in self.gone
                else None
            )
            for lamp in lamps_of(self.tables, wish):
                if lamp in showing:
                    if unreachable is not None and self.shown.get(lamp) != wish.id:
                        why.setdefault(wish.id, {})[lamp] = f"Home Assistant cannot reach {unreachable}"
                    continue
                holder = self.winner(lamp)
                if isinstance(holder, Reservation):
                    state = {ARMED: "it runs", UNKNOWN: "its player's state is unknown"}.get(
                        holder.answer, "no answer yet"
                    )
                    reason = (
                        f"reserved by the stream of {holder.source} (session {holder.session}, arm {holder.arm}; "
                        f"{state})"
                    )
                elif holder is not None and holder.id != wish.id:
                    reason = f"held by {holder.source} in slot {holder.slot}"
                else:
                    reason = "its look goes out whole and waits for the others"
                why.setdefault(wish.id, {})[lamp] = reason
        return why

    # What the engine says: per room its light state, its holder and its sent record

    def light_state(self, room: str) -> str | None:
        """The first of the room's light states that holds; None where none holds."""
        slots = {holder.slot for lamp in self.tables.rooms.get(room, ()) if (holder := self.winner(lamp))}
        for row in self.tables.states.get(room, ()):
            if row.slot is not None and row.slot not in slots:
                continue
            if row.condition is not None and not self._holds(row.condition):
                continue
            return row.name
        return None

    def holder(self, room: str) -> dict[str, Any]:
        """Per lamp its winner; per wish of the room's lamps that waits, its lamps and why; the looks that are gone; per
        source that wins a lamp, the number of its lamps and its looks; every hold on a lamp of the room, also one that
        waits under a higher slot."""
        lamps = self.tables.rooms.get(room, ())
        winners = {}
        sources: dict[str, dict[str, Any]] = {}
        for lamp in lamps:
            holder = self.winner(lamp)
            if holder is None:
                winners[lamp] = None
            elif isinstance(holder, Wish):
                info: dict[str, Any] = {
                    "id": holder.id,
                    "slot": holder.slot,
                    "source": holder.source,
                    "look": holder.look,
                    "until": holder.until.isoformat() if holder.until is not None else None,
                }
                if holder.presence is not None:
                    info["presence"] = holder.presence
                if holder.clear is not None:
                    info["clear"] = holder.clear
                winners[lamp] = info
            else:
                winners[lamp] = {"id": holder.id, "slot": holder.slot, "source": holder.source}
            if holder is not None:
                source = sources.setdefault(holder.source, {"lamps": 0, "looks": []})
                source["lamps"] += 1
                if isinstance(holder, Wish) and holder.look not in source["looks"]:
                    source["looks"].append(holder.look)
        waits = {}
        for wish_id, why in self.why_waiting().items():
            mine = {lamp: reason for lamp, reason in why.items() if lamp in lamps}
            if mine:
                wish = self.wishes[wish_id]
                waits[wish_id] = {"source": wish.source, "look": wish.look, "lamps": mine}
        gone = {
            wish_id: {"source": wish.source, "look": wish.look, "why": self.gone[wish_id]}
            for wish_id, wish in self.wishes.items()
            if wish_id in self.gone and set(lamps_of(self.tables, wish)) & set(lamps)
        }
        holds = [
            {
                "source": wish.source,
                "start": wish.started.isoformat() if wish.started is not None else None,
                "end": wish.until.isoformat() if wish.until is not None else None,
            }
            for wish in sorted(self.wishes.values(), key=lambda wish: wish.seq)
            if wish.presence is not None and set(lamps_of(self.tables, wish)) & set(lamps)
        ]
        holder = {
            "lamps": winners,
            "waits": waits,
            "gone": gone,
            "shadow": room in self.tables.shadow,
            "sources": sources,
            "holds": holds,
        }
        if (row := self.tables.follows.get(room)) is not None:
            until = self.quiet.get(room)
            holder["follow"] = {
                "source": row.source,
                "look": self._row_look(row),
                "end": until.isoformat() if until is not None else None,
            }
        return holder

    def holder_attributes(self, room: str) -> dict[str, Any]:
        """The holder, small enough for the recorder: its sources and holds always, and the rest where it fits beside
        them. Where it does not, its waits give their number of lamps only; then its lamps are left out; then its waits
        and gone looks are counted. The whole holder is in the action `record`."""
        holder = self.holder(room)
        named = {key: holder.pop(key) for key in ("sources", "holds", "follow") if key in holder}
        limit = RECORDED - len(json.dumps(named))
        if len(json.dumps(holder)) > limit:
            for wait in holder["waits"].values():
                wait["lamps"] = len(wait["lamps"])
        if len(json.dumps(holder)) > limit:
            del holder["lamps"]
        if len(json.dumps(holder)) > limit:
            holder["waits"], holder["gone"] = len(holder["waits"]), len(holder["gone"])
        return {**holder, **named}

    def active_wishes(self, room: str | None = None) -> list[dict[str, Any]]:
        """Active wishes, optionally filtered to those touching `room`, with start, expiry and hold metadata."""
        room_lamps = set(self.tables.rooms.get(room, ())) if room is not None else None
        items: list[dict[str, Any]] = []
        for wish in sorted(self.wishes.values(), key=lambda w: w.seq):
            if room_lamps is not None and not (set(lamps_of(self.tables, wish)) & room_lamps):
                continue
            entry: dict[str, Any] = {
                "id": wish.id,
                "slot": wish.slot,
                "source": wish.source,
                "look": wish.look,
                "address": wish.address,
                "kind": wish.kind,
                "started": wish.started.isoformat() if wish.started is not None else None,
                "until": wish.until.isoformat() if wish.until is not None else None,
            }
            if wish.presence is not None:
                entry["presence"] = wish.presence
            if wish.clear is not None:
                entry["clear"] = wish.clear
            items.append(entry)
        return items

    def sent_record(self, room: str) -> dict[str, dict[str, Any]]:
        """Per target, the last send to the room's lamps: its time, its calls, its answer, why, and what it was for.
        A target goes by its name; where two share one, each by its name and its id."""
        sent = self.room_sent.get(room, {})
        names = {target: target_name(self.hass, target) for target in sent}
        shared = {name for name in names.values() if list(names.values()).count(name) > 1}
        return {
            (f"{names[target]} ({target})" if names[target] in shared else names[target]): {
                "time": record.time.isoformat(),
                "calls": list(record.calls),
                "answer": record.answer,
                "why": record.why,
                "by": record.by,
            }
            for target, record in sent.items()
        }

    def sent_attributes(self, room: str) -> dict[str, dict[str, Any]]:
        """The sent record, small enough for the recorder: where it is too long, the latest sends that fit. The whole
        record is in the action `record`."""
        sent = self.sent_record(room)
        if len(json.dumps(sent)) <= ATTRIBUTES:
            return sent
        kept: dict[str, dict[str, Any]] = {}
        size = 0
        for name, record in sorted(sent.items(), key=lambda item: item[1]["time"], reverse=True):
            size += len(json.dumps({name: record}))
            if size > ATTRIBUTES:
                break
            kept[name] = record
        return kept

    def records(self, room: str | None = None) -> list[dict[str, Any]]:
        """The engine's own record, oldest first, of one room or of all."""
        return [entry for entry in self.record if room is None or room in entry["rooms"]]

    def clear_records(self, room: str | None = None) -> None:
        if room is None:
            self.record.clear()
            self.evicted = 0
            return
        kept: list[dict[str, Any]] = []
        for entry in self.record:
            if room not in entry["rooms"]:
                kept.append(entry)
            elif len(entry["rooms"]) > 1:
                kept.append({**entry, "rooms": [r for r in entry["rooms"] if r != room]})
        self.record.clear()
        self.record.extend(kept)

    # Lamps that come back and shadow observation

    @callback
    def _watch(self) -> None:
        """Watch the tables' lamps for a return from unavailable, their uptime sensors for a fall, the scenes and
        selects of the looks for a return, shadow service calls, and the controls."""
        for cancel in self.watching:
            cancel()
        for name in list(self.waiting):
            self._stop_waiting(name)
        lamps = sorted({lamp for room in self.tables.rooms.values() for lamp in room})
        for lamp in lamps:
            if lamp not in self.expected_brightness and (cur := self._current_device_brightness(lamp)) is not None:
                self.expected_brightness[lamp] = {cur}
        self.watching = [async_track_state_change_event(self.hass, lamps, self._lamp_changed)]
        if self.tables.shadow or self.tables.hand_offs:
            self.watching.append(self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._service_called))
        self.away = {
            lamp
            for lamp in lamps
            if lamp in self.away
            or (state := self.hass.states.get(lamp))
            and state.state == STATE_UNAVAILABLE
            and not state.attributes.get(ATTR_RESTORED)
        }
        sensors = sorted(set(self.tables.uptimes.values()))
        # A sensor that reads no number now keeps its last: a reboot while it was unavailable shows in its next.
        last = self.uptime
        self.uptime = {}
        for sensor in sensors:
            value = self._number(sensor)
            if value is None:
                value = last.get(sensor)
            if value is not None:
                self.uptime[sensor] = value
        if sensors:
            self.watching.append(async_track_state_change_event(self.hass, sensors, self._uptime_changed))
        entities = sorted({entity for look in self.tables.looks.values() for entity in look_entities(look)})
        if entities:
            self.watching.append(async_track_state_change_event(self.hass, entities, self._entity_changed))
        rows = self.tables.follows
        if sensors := sorted({sensor for row in rows.values() for sensor in (*row.starts, row.presence)}):
            self.watching.append(async_track_state_change_event(self.hass, sensors, self._row_sensor_changed))
        # A row that cannot be read now keeps the look it gave last; one that never was read has none yet.
        looks = self.row_looks
        self.row_looks = {}
        for room, row in rows.items():
            read, look = self._read_look(row)
            if read:
                self.row_looks[room] = look
            elif room in looks:
                self.row_looks[room] = looks[room]
        for room, row in rows.items():
            if not is_template(row.look):
                continue

            @callback
            def look_changed(_event: Any, _updates: Any, room: str = room) -> None:
                self._row_look_changed(room)

            track = async_track_template_result(
                self.hass, [TrackTemplate(Template(row.look, self.hass), None)], look_changed
            )
            self.watching.append(track.async_remove)
        hands = {hand for row in rows.values() for hand in row.hands}
        controls = sorted({row.event for row in self.tables.controls.values()} | hands)
        # A control the tables keep keeps its watch's start and, where it shows no event now, its last event.
        now = dt_util.utcnow()
        self.since = {control: self.since.get(control, now) for control in controls}
        events = self.events
        self.events = {}
        for control in controls:
            state = self.hass.states.get(control)
            if state is not None and dt_util.parse_datetime(state.state):
                self.events[control] = state.state
            elif control in events:
                self.events[control] = events[control]
        if controls:
            self.watching.append(async_track_state_change_event(self.hass, controls, self._event_changed))
        conditions = sorted({row.condition for rows in self.tables.states.values() for row in rows if row.condition})
        if conditions:
            tracks = [TrackTemplate(Template(condition, self.hass), None) for condition in conditions]

            @callback
            def changed(*_: Any) -> None:
                async_dispatcher_send(self.hass, SIGNAL)

            self.watching.append(async_track_template_result(self.hass, tracks, changed).async_remove)

    def _expand_entities(self, initial: list[str]) -> list[str]:
        expanded: list[str] = []
        seen: set[str] = set()
        stack = [item for item in initial if isinstance(item, str)]
        while stack:
            entity_id = stack.pop(0)
            if entity_id in seen:
                continue
            seen.add(entity_id)
            expanded.append(entity_id)
            if (state := self.hass.states.get(entity_id)) is not None:
                members = state.attributes.get("entity_id")
                if isinstance(members, (list, tuple, set, frozenset)):  # a bridge's room gives a set
                    for member in members:
                        if isinstance(member, str) and member not in seen:
                            stack.append(member)
        return expanded

    def _entity_area(self, entity_id: str, ent_reg: er.EntityRegistry, dev_reg: dr.DeviceRegistry) -> str | None:
        entry = ent_reg.async_get(entity_id)
        if entry is None:
            return None
        if entry.area_id:
            return entry.area_id
        if entry.device_id and (device := dev_reg.async_get(entry.device_id)) is not None:
            return device.area_id
        return None

    @callback
    def _service_called(self, event: Event) -> None:
        """Record outside service calls targeting a room in shadow, and stamp non-user off calls for hand_off: a light's
        also where the engine made it or a script the engine called, which carries the engine's context on."""
        if not self.tables.shadow and not self.tables.hand_offs:
            return
        domain = event.data.get("domain")
        service = event.data.get("service")
        own = event.context.id in OWN_CONTEXTS
        if domain not in OBSERVED_DOMAINS or not isinstance(service, str) or (own and domain != "light"):
            return
        raw_data = event.data.get("service_data")
        service_data = dict(raw_data) if isinstance(raw_data, dict) else {}
        raw_ids = service_data.get("entity_id")
        entity_ids = [raw_ids] if isinstance(raw_ids, str) else list(raw_ids) if isinstance(raw_ids, list) else []
        raw_areas = service_data.get("area_id")
        area_ids = [raw_areas] if isinstance(raw_areas, str) else list(raw_areas) if isinstance(raw_areas, list) else []
        raw_devices = service_data.get("device_id")
        device_ids = (
            [raw_devices]
            if isinstance(raw_devices, str)
            else list(raw_devices)
            if isinstance(raw_devices, list)
            else []
        )

        ent_reg = er.async_get(self.hass)
        dev_reg = dr.async_get(self.hass)
        seed_ids = list(entity_ids)
        for dev_id in device_ids:
            if isinstance(dev_id, str):
                for entry in er.async_entries_for_device(ent_reg, dev_id, include_disabled_entities=False):
                    if entry.entity_id not in seed_ids:
                        seed_ids.append(entry.entity_id)
        expanded_ids = self._expand_entities(seed_ids)
        area_set = {a for a in area_ids if isinstance(a, str)}

        matched_lamps: list[str] = []
        matched_off_look = False
        for entity_id in expanded_ids:
            if self.tables.room_of(entity_id) is not None and entity_id not in matched_lamps:
                matched_lamps.append(entity_id)
        if area_set:
            for room_name, room_lamps in self.tables.rooms.items():
                if room_name in area_set:
                    for lamp in room_lamps:
                        if lamp not in matched_lamps:
                            matched_lamps.append(lamp)
                else:
                    for lamp in room_lamps:
                        if lamp not in matched_lamps and self._entity_area(lamp, ent_reg, dev_reg) in area_set:
                            matched_lamps.append(lamp)
        # An outside call may reach lamps by a look's scene, or name none; an own call switches the lights it names.
        for look in () if own else self.tables.looks.values():
            look_lamps = self.tables.lamps(look.lamps) or () if look.lamps else ()
            if not look_lamps:
                continue
            look_ents = look_entities(look)
            matched = bool(set(expanded_ids) & set(look_ents))
            if not matched and area_set and look_ents:
                matched = any(self._entity_area(le, ent_reg, dev_reg) in area_set for le in look_ents)
            if not matched and not expanded_ids and not area_set and look.kind == "actions":
                matched = any(str(cfg.get("action")) == f"{domain}.{service}" for cfg in look.body)
            if matched:
                if _calls_turn_off(look, [(domain, service, service_data, None)]):
                    matched_off_look = True
                for lamp in look_lamps:
                    if lamp not in matched_lamps:
                        matched_lamps.append(lamp)

        if event.context.user_id is None and matched_lamps:
            if matched_off_look or _calls_turn_off(None, [(domain, service, service_data, None)]):
                now = self.hass.loop.time()
                for lamp in matched_lamps:
                    if self.tables.room_of(lamp) in self.tables.hand_offs:
                        self.rule_off[lamp] = now
                        if own:
                            self.fades[lamp] = now + _fade(service_data)

        if own or not self.tables.shadow:
            return
        lamps = [lamp for lamp in matched_lamps if self.tables.room_of(lamp) in self.tables.shadow]
        rooms = {self.tables.room_of(lamp) for lamp in lamps} - {None}
        if not rooms:
            return
        target_dict: dict[str, Any] = {}
        if entity_ids:
            target_dict["entity_id"] = entity_ids
        if device_ids:
            target_dict["device_id"] = device_ids
        if area_ids:
            target_dict["area_id"] = area_ids
        target_ids = entity_ids or lamps
        call_label = " ".join([f"{domain}.{service}", *(e for e in target_ids if isinstance(e, str))])
        self._append_record(
            {
                "time": dt_util.utcnow().isoformat(),
                "kind": "observed_call",
                "domain": domain,
                "action": service,
                "calls": [call_label],
                "data": service_data,
                "target": target_dict or None,
                "lamps": lamps,
                "rooms": sorted(rooms),
                "context_id": event.context.id,
                "parent_id": event.context.parent_id,
                "user_id": event.context.user_id,
            }
        )

    def _number(self, entity_id: str) -> float | None:
        state = self.hass.states.get(entity_id)
        try:
            value = float(state.state) if state else None
        except ValueError:
            return None
        return value if value is not None and math.isfinite(value) else None

    @callback
    def _lamp_changed(self, event: Event[EventStateChangedData]) -> None:
        """A lamp that was unavailable reports again: it gets the look that wins on it. Not again where its
        integration only started (its state was restored): it still shows its look, and a wish that came meanwhile
        goes out.

        What a lamp in shadow reports is deduplicated by (state, brightness) and recorded beside shadow calls."""
        lamp, old, new = event.data["entity_id"], event.data["old_state"], event.data["new_state"]
        room = self.tables.room_of(lamp)
        if new is not None and room in self.tables.shadow:
            brightness = new.attributes.get("brightness")
            current = (new.state, brightness)
            if self.shadow_reported.get(lamp) != current:
                self.shadow_reported[lamp] = current
                report: dict[str, Any] = {
                    "time": dt_util.utcnow().isoformat(),
                    "kind": "report",
                    "lamps": [lamp],
                    "rooms": [room],
                    "state": new.state,
                }
                if brightness is not None:
                    report["brightness"] = brightness
                self._append_record(report)
        if new is not None and self.started and room in self.tables.follows:
            self._row_lamp_changed(room, lamp, old, new)
        if new is None or new.state == STATE_UNKNOWN:
            return
        if new.state == STATE_UNAVAILABLE:
            self._cancel_outside(lamp)
            if not new.attributes.get(ATTR_RESTORED):
                self.away.add(lamp)
            return
        if (
            (lamp in self.away or old is None or old.state in (STATE_UNAVAILABLE, STATE_UNKNOWN))
            and lamp not in self.sending
            and (cur := self._current_device_brightness(lamp)) is not None
        ):
            # The level it comes back with is its own, not a hand's.
            self.booting.pop(lamp, None)
            self.expected_brightness[lamp] = {cur}
        if lamp in self.away:
            self.away.discard(lamp)
            self._clear_failures_for(lamp)
            self._back((lamp,), "came back")
            return
        if old is None or old.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self._clear_failures_for(lamp)
            self._decide()
            return
        if (
            self.started
            and lamp not in self.signaling
            and not old.attributes.get(ATTR_RESTORED)
            and not new.attributes.get(ATTR_RESTORED)
        ):
            booting = self.booting.get(lamp, -math.inf) >= self.hass.loop.time()
            hand_off = self.tables.hand_offs.get(room)
            off_starts = (self.tables.lamps(hand_off.lamps) or ()) if hand_off is not None else ()
            if new.state == STATE_ON:
                if lamp in off_starts and (old.state == STATE_OFF or _brighter(old, new)):
                    for other in off_starts:  # lit during their fade to off: their off after that is not the fade's
                        self.fades.pop(other, None)
                self._lit_again(room, lamp, old, new)
                self._check_outside_brightness(lamp, old, new)
            elif new.state == STATE_OFF and old.state == STATE_ON and lamp in off_starts:
                self._check_hand_off(hand_off, new)
            if (
                lamp not in self.sending
                and not booting
                and (new.state, new.attributes.get("brightness")) != (old.state, old.attributes.get("brightness"))
            ):
                self._changed_outside((lamp,), new)

    def _uptime_sensors(self, lamp: str) -> set[str]:
        """The uptime sensors that watch a lamp."""
        return {sensor for address, sensor in self.tables.uptimes.items() if lamp in (self.tables.lamps(address) or ())}

    def _uptime_dropped(self, lamp: str) -> bool:
        for sensor in self._uptime_sensors(lamp):
            cur = self._number(sensor)
            last = self.uptime.get(sensor)
            if cur is not None and last is not None and cur < last:
                return True
        return False

    @callback
    def _check_outside_brightness(self, lamp: str, old: State, new: State) -> None:
        """An explicit brightness change from outside supersedes a kept or pending level on `lamp`."""
        coord = wled_coordinator(self.hass, lamp)
        if coord is not None:
            raw = getattr(coord.data.state, "brightness", None)
            val = (
                int(raw)
                if isinstance(raw, (int, float)) and not isinstance(raw, bool) and 1 <= int(raw) <= 255
                else None
            )
        else:
            raw = new.attributes.get("brightness")
            val = (
                int(raw)
                if isinstance(raw, (int, float)) and not isinstance(raw, bool) and 1 <= int(raw) <= 255
                else None
            )
            if val is not None and old.state == STATE_ON and old.attributes.get("brightness") == raw:
                self.expected_brightness[lamp] = {val}
                return
        if val is None:
            return
        if self._uptime_dropped(lamp) or (new.context.parent_id is not None and new.context.user_id is None):
            self.expected_brightness[lamp] = {val}
            return
        # What a lamp reports while an engine call to it is on its way is that call's. A send that waits in the queue
        # has sent nothing yet: what the lamp reports meanwhile is read as any report.
        if lamp in self.sending:
            return
        has_kept = lamp in self.levels or any(w.keep_level and lamp in w.kept for w in self.wishes.values())
        expected = self.expected_brightness.get(lamp)
        if not has_kept or expected is None:
            self.expected_brightness[lamp] = {val}
            return
        if val in expected:
            if len(expected) > 1:
                self.expected_brightness[lamp] = {val}
            return
        if self.booting.pop(lamp, -math.inf) >= self.hass.loop.time():
            self.expected_brightness[lamp] = {val}
            return
        self._await_outside(lamp, val)

    @callback
    def _await_outside(self, lamp: str, val: int) -> None:
        """Read an outside level as a hand's on the next turn of the loop, or, where an uptime sensor that has read a
        number watches the lamp, at that sensor's next reading that does not fall, or after UPTIME_WAIT without one:
        a board that reboots lit reports its boot level before such a sensor, polled on its own, reads the fall."""
        self._cancel_outside(lamp)
        if any(sensor in self.uptime for sensor in self._uptime_sensors(lamp)):

            @callback
            def waited(_now: datetime) -> None:
                self._confirm_soon(lamp, val)

            self.pending_outside[lamp] = (val, async_call_later(self.hass, UPTIME_WAIT, waited))
            return
        self._confirm_soon(lamp, val)

    @callback
    def _confirm_soon(self, lamp: str, val: int) -> None:
        self._cancel_outside(lamp)
        task = self.hass.async_create_task(
            self._confirm_outside_brightness(lamp, val), f"tyc_lightdesk outside_bri {lamp}", eager_start=False
        )
        self.pending_outside[lamp] = (val, task.cancel)

    @callback
    def _cancel_outside(self, lamp: str) -> None:
        if (waiting := self.pending_outside.pop(lamp, None)) is not None:
            waiting[1]()

    async def _confirm_outside_brightness(self, lamp: str, val: int) -> None:
        self.pending_outside.pop(lamp, None)
        self.expected_brightness[lamp] = {val}
        changed = self.levels.pop(lamp, None) is not None
        self._clear_failure(("level", lamp))
        for wish in self.wishes.values():
            if wish.keep_level and lamp in wish.kept:
                del wish.kept[lamp]
                wish.live_kept.discard(lamp)
                changed = True
        if changed:
            await self._save()

    @callback
    def _check_hand_off(self, hand_off: HandOff, new: State) -> None:
        """Start a room's configured hand_off hold when all reachable lamps of the row report off from outside the
        engine."""
        if new.context.parent_id is not None and new.context.user_id is None:
            return
        lamps = self.tables.lamps(hand_off.lamps) or ()
        for row_name in self.waiting:
            row = self.tables.controls.get(row_name)
            if row and set(self.tables.lamps(row.lamps) or ()) & set(lamps):
                return
        states = [
            state for lamp in lamps if reachable(self.hass, lamp) and (state := self.hass.states.get(lamp)) is not None
        ]
        if not states or any(state.state != STATE_OFF for state in states):
            return
        seen = tuple(state.entity_id for state in states)
        # A lamp a stream's reservation darkened is dark for the stream and is owed its picture: no hand switched the
        # row off while one of its lamps is dark that way.
        for lamp in seen:
            reservation = self._reservation(self.decision.winners.get(lamp, ""))
            if reservation is not None and lamp in reservation.darkened(self.tables):
                return
        if new.context.user_id is None:
            # An off of the engine or of a rule, and a stream's end, count for their own lamp: the one whose report left
            # the lamps dark.
            now, lamp = self.hass.loop.time(), new.entity_id
            if any(
                now - stamps.get(lamp, -math.inf) <= HAND_OFF_GRACE
                for stamps in (self.sent_off, self.rule_off, self.fades, self.let_go)
            ):
                return
            if (
                (win_id := self.decision.winners.get(lamp)) in self.wishes
                and (win_id, lamp) in self.queued
                and self.tables.looks[self.wishes[win_id].look].kind == "values"
                and not self.tables.looks[self.wishes[win_id].look].body["state"]
            ):
                return
            if (would := self.would.get(lamp)) and now - would[0] <= HAND_OFF_GRACE and would[1] == STATE_OFF:
                LOGGER.info(
                    "Room %s reports off matching what the engine would have sent in shadow; no hand_off hold",
                    hand_off.room,
                )
                return
        existing = next(
            (
                w
                for w in self.wishes.values()
                if (w.slot, w.source, w.look, w.address)
                == (hand_off.slot, hand_off.source, hand_off.look, hand_off.held)
            ),
            None,
        )
        held = self.tables.lamps(hand_off.held) or ()
        if existing is not None and all(
            self.decision.winners.get(lamp) == existing.id for lamp in seen if lamp in held
        ):
            return
        self.hass.async_create_task(self._hold_hand_off(hand_off, seen), "tyc_lightdesk hand_off", eager_start=False)

    async def _hold_hand_off(self, hand_off: HandOff, lamps: tuple[str, ...]) -> None:
        if self.tables.hand_offs.get(hand_off.room) != hand_off:
            return
        # Read again now that the reports of the turn are in: a look that lights other lamps than the look before
        # it leaves every lamp off for a moment, and that moment is no off.
        if self._lit(self.tables.lamps(hand_off.lamps) or ()):
            return
        lamps = tuple(lamp for lamp in lamps if lamp in (self.tables.lamps(hand_off.held) or ()))
        try:
            wish_id = await self.async_wish(
                slot=hand_off.slot,
                look=hand_off.look,
                address=hand_off.held,
                source=hand_off.source,
                presence=hand_off.presence,
                clear=hand_off.clear,
                shown=lamps,
            )
        except Refused as err:
            LOGGER.warning("Outside off of %s takes no hold: %s", hand_off.room, err)
            return
        LOGGER.info("Outside off of %s confirmed by its lamps: hold %s", hand_off.room, wish_id)

    # A room that follows presence

    def _row_wish(self, row: Follow) -> Wish | None:
        return next((wish for wish in self.wishes.values() if (wish.slot, wish.source) == (row.slot, row.source)), None)

    def _read_look(self, row: Follow) -> tuple[bool, str | None]:
        """Whether the row's look can be read now, and the look: None where it names no look for the room. A template
        cannot be read while it fails or while an entity it reads has no reading, as when a home reloads its
        templates: what it gives then says nothing."""
        name = row.look
        if is_template(name):
            info = Template(name, self.hass).async_render_to_info(parse_result=False)
            if info.exception is not None:
                LOGGER.warning("The look of rooms.%s.follow cannot be read: %s", row.room, info.exception)
                return False, None
            for entity_id in info.entities:
                state = self.hass.states.get(entity_id)
                if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                    return False, None
            name = str(info.result()).strip()
        return True, None if look_misfits(self.tables, name, row.room) else name

    def _row_look(self, row: Follow) -> str | None:
        """The look the row gave when it was last read; None while it rests or was never read."""
        return self.row_looks.get(row.room)

    def _row_rests(self, row: Follow) -> bool:
        """The row was read and named no look. One that was never read does not rest."""
        return row.room in self.row_looks and self.row_looks[row.room] is None

    def _row_clear(self, row: Follow) -> float | None:
        """The row's time in seconds as it reads now; None where it gives no time above zero."""
        try:
            seconds = float(Template(row.clear, self.hass).async_render(parse_result=False))
        except (TemplateError, TypeError, ValueError) as err:
            LOGGER.warning("The clear time of rooms.%s.follow cannot be read: %s", row.room, err)
            return None
        if not math.isfinite(seconds) or seconds <= 0:
            LOGGER.warning("The clear time of rooms.%s.follow is no time above zero: %s", row.room, seconds)
            return None
        return seconds

    @callback
    def _quiet_arm(self, room: str) -> None:
        if cancel := self.quiet_timers.pop(room, None):
            cancel()
        if (until := self.quiet.get(room)) is None:
            return

        @callback
        def ended(_now: datetime) -> None:
            self._quiet_ended(room)

        self.quiet_timers[room] = async_track_point_in_utc_time(self.hass, ended, until)

    @callback
    def _quiet_set(self, room: str, until: datetime | None) -> None:
        """Set, move or take away a room's end; it is stored."""
        if self.quiet.get(room) == until:
            return
        if until is None:
            del self.quiet[room]
        else:
            self.quiet[room] = until
        self._quiet_arm(room)
        async_dispatcher_send(self.hass, SIGNAL)
        self.hass.async_create_task(self._save(), "tyc_lightdesk save", eager_start=False)

    @callback
    def _time(self, room: str) -> None:
        """The room's time counts from now: its end is the row's time away. A time that cannot be read is the one
        read last, and where none was read since Home Assistant started, `UNREAD_CLEAR`: a timed room always has
        an end."""
        seconds = self._row_clear(self.tables.follows[room])
        if seconds is None:
            seconds = self.row_clears.get(room, UNREAD_CLEAR)
        else:
            self.row_clears[room] = seconds
        self._quiet_set(room, dt_util.utcnow() + timedelta(seconds=seconds))

    @callback
    def _quiet_ended(self, room: str) -> None:
        """The room's end. Someone read, or a presence without a reading: the time counts again. Nobody: the row's
        off where a lamp is lit, the end of the row's wish, and the room is timed no longer."""
        self.quiet_timers.pop(room, None)
        row = self.tables.follows.get(room)
        if row is None:
            self._quiet_set(room, None)
            return
        self.quiet.pop(room, None)
        state = self.hass.states.get(row.presence)
        if state is None or state.state != STATE_OFF:
            self._time(room)
            return
        if self._lit(self.tables.rooms[room]) and not self._command_misfits(
            "recall", room, row.source, None, None, row.off
        ):
            self._queue_command(action="recall", address=room, source=row.source, look=row.off)
        if (wish := self._row_wish(row)) is not None:
            self._end(wish.id, "its room's time ended")
        async_dispatcher_send(self.hass, SIGNAL)
        self.hass.async_create_task(self._save(), "tyc_lightdesk save", eager_start=False)

    @callback
    def _row_start(self, row: Follow) -> None:
        """A start: the room is timed, and a dark room gets the row's wish. Not while the row rests, `unless` reads
        on or a higher slot holds a lamp of the room: then nothing is timed and no wish waits. A lit room keeps what
        it shows."""
        if (look := self._row_look(row)) is None:
            return
        if row.unless is not None and self.hass.states.is_state(row.unless, STATE_ON):
            return
        lamps = self.tables.rooms[row.room]
        rank = {slot: index for index, slot in enumerate(self.tables.slots)}
        if any((holder := self.winner(lamp)) is not None and rank[holder.slot] < rank[row.slot] for lamp in lamps):
            return
        self._time(row.room)
        if self._lit(lamps) or not any(reachable(self.hass, lamp) for lamp in lamps):
            return
        self.hass.async_create_task(self._row_wishes(row, look), "tyc_lightdesk follow", eager_start=True)

    async def _row_wishes(self, row: Follow, look: str) -> None:
        try:
            await self.async_wish(slot=row.slot, look=look, address=row.room, source=row.source)
        except Refused as err:
            LOGGER.warning("A start of %s lights nothing: %s", row.room, err)

    @callback
    def _row_sensor_changed(self, event: Event[EventStateChangedData]) -> None:
        """A sensor of a row turned on or off. One of its `starts` turning on is a start; any other edge of its
        sensors counts a timed room's time anew. A sensor that loses its reading, or gets one back, is no edge."""
        sensor, old, new = event.data["entity_id"], event.data["old_state"], event.data["new_state"]
        if old is None or new is None or {old.state, new.state} != {STATE_ON, STATE_OFF}:
            return
        for room, row in self.tables.follows.items():
            if sensor in row.starts and new.state == STATE_ON:
                self._row_start(row)
            elif (sensor in row.starts or sensor == row.presence) and room in self.quiet:
                self._time(room)

    @callback
    def _row_look_changed(self, room: str) -> None:
        """The row's look reads anew. One that is none ends the row's wish and sends nothing; one that comes after
        none is a start where the row says `arrive` and the room reads someone. A look that cannot be read changes
        nothing."""
        if (row := self.tables.follows.get(room)) is None:
            return
        read, look = self._read_look(row)
        if not read:
            return
        rested = self._row_rests(row)
        self.row_looks[room] = look
        if look is None:
            if (wish := self._row_wish(row)) is not None:
                self._end(wish.id, "its row names no look")
        elif rested and row.arrive and self.hass.states.is_state(row.presence, STATE_ON):
            self._row_start(row)
        async_dispatcher_send(self.hass, SIGNAL)

    def _readings(self, lamps: tuple[str, ...]) -> list[str]:
        """What the lamps that have a reading read: on or off. A lamp that is unavailable or unknown has none."""
        states = (self.hass.states.get(lamp) for lamp in lamps)
        return [state.state for state in states if state is not None and state.state in (STATE_ON, STATE_OFF)]

    def _dark(self, lamps: tuple[str, ...]) -> bool:
        """Every lamp that has a reading is off, and one has."""
        readings = self._readings(lamps)
        return bool(readings) and STATE_ON not in readings

    def _room_returns(self, lamps: tuple[str, ...], lamp: str) -> bool:
        """Whether a lamp that got its reading back brings its room back: every other lamp of the room that has a
        reading got it back within the last `RETURN` seconds too. One lamp that drops out and comes back beside
        lamps that kept their reading is no return of the room, whatever those show and whenever a hand changed
        them."""
        now = dt_util.utcnow()
        for other in lamps:
            state = self.hass.states.get(other)
            if other == lamp or state is None or state.state not in (STATE_ON, STATE_OFF):
                continue
            back = self.returned.get(other)
            if back is None or (now - back).total_seconds() > RETURN:
                return False
        return True

    @callback
    def _row_lamp_changed(self, room: str, lamp: str, old: State | None, new: State) -> None:
        """A lamp of a room with a rule row reports. What the engine does follows from this report and from what the
        room's lamps read now; of the lamps it keeps only when each got its reading back, for a minute's use."""
        back = old is None or old.state not in (STATE_ON, STATE_OFF)
        if back and new.state in (STATE_ON, STATE_OFF):
            self.returned[lamp] = dt_util.utcnow()
        if lamp in self.signaling:
            return  # a signal's blink switches nothing on or off
        row = self.tables.follows[room]
        # A room that comes back lit is timed, as at a start of Home Assistant.
        if (
            back
            and new.state == STATE_ON
            and room not in self.quiet
            and not self._row_rests(row)
            and self._room_returns(self.tables.rooms[room], lamp)
        ):
            self._time(room)
        # An off is read once the reports of this turn are in: a look that lights other lamps than the look before
        # it leaves every lamp off for a moment, and that moment is no off.
        if new.state == STATE_OFF:
            self.hass.loop.call_soon(self._room_off, room, not back)

    @callback
    def _room_off(self, room: str, switched: bool) -> None:
        """A lamp of the room reported off. Where no lamp that has a reading is lit now: switched off, whoever did
        it, the room is no longer the row's, and without the wish it is timed no longer. A lamp without a reading
        neither keeps the wish nor ends it, and one that comes back dark gets the look again."""
        row = self.tables.follows.get(room)
        if row is None or not self._dark(self.tables.rooms[room]):
            return
        if switched and (wish := self._row_wish(row)) is not None:
            self._end(wish.id, "its room's lamps are off")
        self._rows_untimed((room,))

    @callback
    def _rows_untimed(self, rooms: Iterable[str]) -> None:
        """A dark room without its row's wish is timed no longer: nothing is left to switch off, and what a hand
        lights there later is not the end's. Read when a lamp of the room reports off, when the row's wish ends, and
        at a start of Home Assistant and after a reload of the tables; a lamp that only loses its reading untimes
        nothing."""
        for room in list(rooms):
            if (
                room in self.quiet
                and room in self.tables.follows
                and self._row_wish(self.tables.follows[room]) is None
                and self._dark(self.tables.rooms[room])
            ):
                self._quiet_set(room, None)

    @callback
    def _lit_again(self, room: str, lamp: str, old: State, new: State) -> None:
        """A lamp that was off reports on in a room whose `hand_off` ends once it is lit: every hold on its lamps is
        over."""
        hand_off = self.tables.hand_offs.get(room)
        if hand_off is None or not hand_off.until_lit or (old.state, new.state) != (STATE_OFF, STATE_ON):
            return
        covered = set(self.tables.lamps(hand_off.lamps) or ())
        if lamp not in covered:
            return
        for wish in list(self.wishes.values()):
            if wish.presence is not None and covered & set(lamps_of(self.tables, wish)):
                self._end(wish.id, "its room is lit again")

    def _pressed_since(self, control: str, when: datetime | None) -> bool:
        """Whether the control shows an event newer than `when`: a press the engine did not see, as one while Home
        Assistant started."""
        state = self.hass.states.get(control)
        stamp = dt_util.parse_datetime(state.state) if state is not None else None
        return when is not None and stamp is not None and dt_util.as_utc(stamp) > when

    @callback
    def _rows_read(self, dropped: list[Wish], start: bool = False) -> None:
        """At a start of Home Assistant and after a reload of the tables: each row's wish against its room. A row
        that rests has none, nor has one whose hand was pressed since the wish began; at a start, nor has a dark
        room: what switched it off went unseen."""
        for room, row in self.tables.follows.items():
            lamps = self.tables.rooms[room]
            if (wish := self._row_wish(row)) is None:
                continue
            if self._row_rests(row):
                why = "its row names no look"
            elif start and self._dark(lamps):
                why = "its room is dark"
            elif any(self._pressed_since(hand, wish.started) for hand in row.hands):
                why = "a hand took its room"
            else:
                continue
            LOGGER.info("Wish %s of %s dropped: %s", wish.id, wish.source, why)
            dropped.append(self._remove(wish.id))

    @callback
    def _rows_started(self) -> None:
        """At a start of Home Assistant: an end to come is kept. A room without one is timed from now where it is
        lit; where it is not, its time ended while Home Assistant was down, and so has the row's wish."""
        self._rows_read(self.dropped, start=True)
        for room, row in self.tables.follows.items():
            self._quiet_arm(room)
            if room in self.quiet:
                continue
            if self._lit(self.tables.rooms[room]):
                if not self._row_rests(row):
                    self._time(room)
            elif (wish := self._row_wish(row)) is not None:
                LOGGER.info("Wish %s of %s dropped at the start: its room's time ended", wish.id, wish.source)
                self.dropped.append(self._remove(wish.id))
        self._rows_untimed(self.tables.follows)

    @callback
    def _entity_changed(self, event: Event[EventStateChangedData]) -> None:
        """A look's scene or select that comes, or comes back, or changes while a look is gone: the looks that waited
        for it go out."""
        entity_id = event.data["entity_id"]
        old, new = event.data["old_state"], event.data["new_state"]
        back = old is None or old.state == STATE_UNAVAILABLE
        cleared = self._clear_failures_for(entity_id) if back else self._clear_failures_naming(entity_id)
        if back or (new is not None and new.state == STATE_UNAVAILABLE) or self.gone or cleared:
            self._decide()

    @callback
    def _uptime_changed(self, event: Event[EventStateChangedData]) -> None:
        """An uptime that falls is a reboot; a reading that is no number is passed over and keeps the last."""
        sensor = event.data["entity_id"]
        value = self._number(sensor)
        if value is None:
            return
        last = self.uptime.get(sensor)
        self.uptime[sensor] = value
        lamps = {
            lamp
            for address, uptime in self.tables.uptimes.items()
            if uptime == sensor
            for lamp in self.tables.lamps(address) or ()
        }
        if last is None or value >= last:
            # No reboot: a level a lamp of it reported from outside meanwhile was a hand's.
            for lamp in lamps:
                if (waiting := self.pending_outside.get(lamp)) is not None:
                    self._confirm_soon(lamp, waiting[0])
            return
        for lamp in lamps:
            if lamp not in self.pending_outside:
                # The lamp has not reported since the reboot: Home Assistant still holds the level from before it.
                self.booting[lamp] = self.hass.loop.time() + UPTIME_WAIT
            self._cancel_outside(lamp)
            if (cur := self._current_device_brightness(lamp)) is not None:
                self.expected_brightness[lamp] = {cur}
            self._clear_failures_for(lamp)
        self._back(tuple(sorted(lamps)), "rebooted")

    @callback
    def _back(self, lamps: tuple[str, ...], why: str) -> None:
        """The lamps show what they were sent no more: each gets the look that wins on it now, if it may go again."""
        shown: list[str] = []
        for lamp in lamps:
            self.send_gen += 1
            self.shown_gen[lamp] = self.send_gen
            if self.shown.pop(lamp, None) is not None:
                shown.append(lamp)
        due_levels = [lamp for lamp in lamps if lamp in self.levels]
        if shown:
            LOGGER.info("%s %s: the winners' looks go out again", ", ".join(shown), why)
            self.hass.async_create_task(self._save(), "tyc_lightdesk save", eager_start=False)
        elif due_levels:
            LOGGER.info("%s %s: pending levels go out", ", ".join(due_levels), why)
        self._decide()

    # Hands

    @callback
    def _event_changed(self, event: Event[EventStateChangedData]) -> None:
        """A press is a new event of a control. The row a start writes, an event given back after the control was
        unavailable, an event from before the engine watched and a replay of the last are none."""
        control = event.data["entity_id"]
        old, new = event.data["old_state"], event.data["new_state"]
        stamp = dt_util.parse_datetime(new.state) if new is not None else None
        if stamp is None:
            return
        last = self.events.get(control)
        self.events[control] = new.state
        if old is None or new.state == last or dt_util.as_utc(stamp) <= self.since[control]:
            return
        kind = new.attributes.get("event_type")
        for row in self.tables.controls.values():
            if (row.event, row.press) == (control, kind):
                self._press(row, asked=False)
        for follow in self.tables.follows.values():
            if control in follow.hands and (wish := self._row_wish(follow)) is not None:
                self._end(wish.id, "a hand took its room")

    async def async_press(self, control: str) -> None:
        """A press of a row asked from elsewhere, such as a card: it counts as the control's own."""
        row = self.tables.controls.get(control)
        if row is None:
            raise Refused(f"{control!r} is no control")
        if not row.card:
            raise Refused(f"no card asks control {control}: its row does not say card: true")
        self._press(row, asked=True)

    @callback
    def _press(self, row: Control, asked: bool) -> None:
        """What the row causes: the engine sends it where the control's bridge does not. Then a hold, if the row
        takes one, once the lamps' report confirms it."""
        LOGGER.info("Press of %s%s", row.name, ", asked from elsewhere" if asked else "")
        hold = row if row.presence is not None else None
        if self._wanted(row) == STATE_OFF:
            self._outdate(self.tables.lamps(row.lamps) or ())
        if asked or row.by == "engine":
            self._queue_command(action="recall", address=row.lamps, source=row.source, look=row.look, press=hold)
        elif hold is not None:
            self._await_report(row, sent=False)

    def _wanted(self, row: Control) -> str:
        """What the row's lamps report once it is carried out: a look that is not of values lights them."""
        look = self.tables.looks[row.look]
        return STATE_OFF if look.kind == "values" and not look.body["state"] else STATE_ON

    @callback
    def _await_report(self, row: Control, sent: bool) -> None:
        """Take the row's hold once each of its lamps Home Assistant can reach reports what the row causes. Where the
        engine `sent` the row's recall, what they report now counts, and a lamp that stays silent, such as one another
        box streams to, only delays the hold until the wait is over; where the control's bridge carries the press out,
        only a report after the press does, of a lamp that shows what the row causes, and only a lamp that a running
        stream drives may stay silent."""
        self._stop_waiting(row.name)
        if self.tables.controls.get(row.name) != row:
            LOGGER.info("Press of %s takes no hold: a reload changed its row", row.name)
            return
        lamps = self.tables.lamps(row.lamps)
        wanted = self._wanted(row)
        done: set[str] = set()
        changed: set[str] = set()

        @callback
        def moved(event: Event[EventStateChangedData]) -> None:
            """A lamp that turns to something else than the row's is not silent: someone wants it so. Not a lamp a
            stream's reservation wins on: what turns such a lamp is nobody's wish."""
            old, new = event.data["old_state"], event.data["new_state"]
            if (
                old is not None
                and new is not None
                and old.state in (STATE_ON, STATE_OFF)
                and new.state in (STATE_ON, STATE_OFF)
                and new.state != wanted
                and not isinstance(self.winner(new.entity_id), Reservation)
            ):
                changed.add(new.entity_id)
            report(event)

        @callback
        def report(event: Event | None = None) -> None:
            states = [state for lamp in lamps if reachable(self.hass, lamp) and (state := self.hass.states.get(lamp))]
            shown = {state.entity_id for state in states if state.state == wanted}
            changed.difference_update(shown - done)  # it only reported a level on its way
            changed.update(
                state.entity_id
                for state in states
                if state.entity_id in done - shown and not self._streams(state.entity_id)
            )
            whole = bool(states) and len(shown) == len(states)
            # Where the bridge carried the press out, a report counts where its lamp shows the row's state itself: a
            # frame of a stream's lamp says nothing of lamps that showed that state before the press.
            if sent or whole or (event is not None and event.data["entity_id"] in shown):
                done.update(shown)
            if whole:
                confirmed()

        @callback
        def confirmed() -> None:
            self._stop_waiting(row.name)
            seen = tuple(lamp for lamp in lamps if lamp in done and reachable(self.hass, lamp))
            now = self.hass.loop.time()
            if any(
                (would := self.would.get(lamp)) and now - would[0] <= RECENT and would[1] == wanted for lamp in seen
            ):
                LOGGER.info(
                    "Press of %s: its lamps report what the engine would have sent in shadow; no hold", row.name
                )
                return
            self.hass.async_create_task(self._hold(row, seen), "tyc_lightdesk hold", eager_start=False)

        @callback
        def expired(_now: datetime) -> None:
            # A lamp that did it and changed again got something newer than the press. In shadow nothing was sent.
            shaded = any(self.tables.room_of(lamp) in self.tables.shadow for lamp in lamps)
            # A press its bridge carried out: only a lamp that a running stream drives may stay silent.
            streams = all(
                self._streams(lamp)
                for lamp in lamps
                if reachable(self.hass, lamp) and self.hass.states.get(lamp).state != wanted
            )
            if (sent or streams) and done and not changed and not shaded:
                confirmed()
                return
            self._stop_waiting(row.name)
            LOGGER.info("Press of %s not confirmed by its lamps within %g s: no hold", row.name, CONFIRM)

        self.waiting[row.name] = [
            async_track_state_change_event(self.hass, lamps, moved),
            async_track_state_report_event(self.hass, lamps, report),
            async_call_later(self.hass, CONFIRM, expired),
        ]
        if sent:
            report()

    @callback
    def _stop_waiting(self, name: str) -> None:
        for cancel in self.waiting.pop(name, []):
            cancel()

    async def _hold(self, row: Control, lamps: tuple[str, ...]) -> None:
        """A reload since the report may have changed the row or its lamps."""
        if self.tables.controls.get(row.name) != row:
            LOGGER.info("Press of %s takes no hold: a reload changed its row", row.name)
            return
        lamps = tuple(lamp for lamp in lamps if lamp in (self.tables.lamps(row.held) or ()))
        try:
            wish_id = await self.async_wish(
                slot=row.slot,
                look=row.look,
                address=row.held,
                source=row.source,
                presence=row.presence,
                clear=row.clear,
                shown=lamps,
            )
        except Refused as err:
            LOGGER.warning("Press of %s takes no hold: %s", row.name, err)
            return
        LOGGER.info("Press of %s confirmed by its lamps: hold %s", row.name, wish_id)

    # Commands

    async def async_command(
        self,
        *,
        action: str,
        address: str,
        source: str,
        check: str | None = None,
        limit: float = COMMAND_LIMIT,
        step: str | None = None,
        direction: str | None = None,
        amount: int | None = None,
        look: str | None = None,
        blinks: int = 3,
        period: float = 1.0,
    ) -> str:
        """Queue a command, split by target, and answer with its id; or refuse it with the reason."""
        if reason := self._command_misfits(action, address, source, step, direction, look, amount):
            raise Refused(reason)
        return self._queue_command(
            action=action,
            address=address,
            source=source,
            check=check,
            limit=limit,
            step=step,
            direction=direction,
            amount=amount,
            look=look,
            blinks=blinks,
            period=period,
        )

    @callback
    def _queue_command(
        self,
        *,
        action: str,
        address: str,
        source: str,
        check: str | None = None,
        limit: float = COMMAND_LIMIT,
        step: str | None = None,
        direction: str | None = None,
        amount: int | None = None,
        look: str | None = None,
        blinks: int = 3,
        period: float = 1.0,
        press: Control | None = None,
    ) -> str:
        """`press`: the row whose hold waits for the recall."""
        command = Command(
            id=ulid_now(),
            action=action,
            address=address,
            source=source,
            check=check or ("lit" if action == "step" else "none"),
            deadline=self.hass.loop.time() + limit,
            step=step,
            direction=direction,
            amount=amount,
            look=look,
            blinks=blinks,
            period=period,
        )
        lamps = self.tables.lamps(address)
        group = self.tables.groups.get(address)
        toggle: dict[str, bool] = {}
        parts: dict[str, list[str] | tuple[str, ...]] = {}
        if action == "recall" and (entity := entity_of(self.tables.looks[look])):
            parts[target_of(self.hass, entity)] = lamps
        elif action == "recall" and self.tables.looks[look].kind == "actions":
            parts[self._target(self.tables.looks[look], lamps)] = lamps
        elif group is not None and (action == "toggle" or (action == "step" and amount is not None)):
            # One part, on the targets of the group and of its lamps together: it may go to the group in one call.
            parts[" ".join(sorted({target_of(self.hass, entity) for entity in (group, *lamps)}))] = lamps
        else:
            for lamp in lamps:
                parts.setdefault(target_of(self.hass, lamp), []).append(lamp)
        if press is not None:
            self.presses[command.id] = Press(press, len(parts))
        for target, mine in parts.items():
            self._put(target, Part(command, tuple(mine), toggle))
        return command.id

    def _command_misfits(
        self,
        action: str,
        address: str,
        source: str,
        step: str | None,
        direction: str | None,
        look: str | None,
        amount: int | None = None,
    ) -> str | None:
        tables = self.tables
        if action not in ACTIONS:
            return f"{action!r} is no command; the commands are {', '.join(ACTIONS)}"
        if source not in tables.sources:
            return f"{source!r} is no source"
        if reason := tables.no_address(address):
            return reason
        if action == "step":
            if step not in tables.steps:
                return f"{step!r} is no step"
            if direction not in ("up", "down"):
                return "a step goes up or down"
        if amount is not None and action != "step":
            return "only a step takes an amount"
        if action == "recall":
            return look_misfits(tables, look, address) if look else "a recall names its look"
        return None

    async def _run(self, target: str, part: Part) -> None:
        """A command's part leaves its queue: sent once if the command still applies, otherwise dropped, or expired
        past its limit. A press's recall that was sent in every part lets its hold wait for the lamps' report; a part
        none of whose lamps Home Assistant can reach is left out, as long as another part was sent."""
        sent: bool | None = False
        try:
            sent = await self._run_part(target, part)
        finally:
            self._ran(part.command.id, sent)

    @callback
    def _ran(self, command_id: str, sent: bool | None) -> None:
        """`sent` None: Home Assistant can reach none of the part's lamps, which cannot confirm the press either."""
        if (press := self.presses.get(command_id)) is None:
            return
        press.left -= 1
        if sent is not None:
            press.sent = press.sent and sent
            press.reached = press.reached or sent
        if press.left:
            return
        del self.presses[command_id]
        if press.sent and press.reached:
            self._await_report(press.row, sent=True)
        else:
            LOGGER.info("Press of %s takes no hold: its recall was not sent", press.row.name)

    async def _run_part(self, target: str, part: Part) -> bool | None:
        """Answers whether the part was sent, or recorded where its lamps are in shadow; None where it was dropped
        only because Home Assistant can reach none of its lamps."""
        command = part.command
        what = f"Command {command.id} ({command.action} for {command.address} from {command.source})"
        if self.hass.loop.time() > command.deadline:
            LOGGER.info("%s expired: its time limit passed (part for %s)", what, target)
            return False
        why = None
        free: tuple[str, ...] = ()
        if reason := self._command_misfits(
            command.action,
            command.address,
            command.source,
            command.step,
            command.direction,
            command.look,
            command.amount,
        ):
            why = reason
        else:
            every = self.tables.lamps(command.address)
            free = self._below(command, every)
            whole = command.action == "recall" and self.tables.looks[command.look].kind != "values"
            # As for a wish's look that goes out whole: a running stream's row may let it pass beside the stream.
            beside = self._beside() if whole else frozenset()
            held = [(self.decision.winners.get(lamp), lamp) for lamp in every if lamp not in free]
            if not free:
                why = f"a higher slot holds every lamp of {command.address}"
            elif whole and not all(pair in beside for pair in held):
                why = f"look {command.look} goes out whole and a higher slot holds part of {command.address}"
            elif command.check == "lit" and not self._lit(free):
                why = f"no lamp of {command.address} is lit"
        lamps = tuple(lamp for lamp in part.lamps if lamp in free)
        if not why and not lamps:
            why = "a higher slot holds its lamps"
        look = self.tables.looks.get(command.look) if command.action == "recall" else None
        away = False
        if not why:
            # As for a wish: a look that is gone, or that Home Assistant cannot reach, is not sent.
            lamps = tuple(lamp for lamp in lamps if reachable(self.hass, lamp))
            if not lamps:
                why = "Home Assistant cannot reach its lamps"
                away = True
            elif look and (reason := gone(self.hass, look)):
                why = f"look {look.name} is gone: {reason}"
            elif look and (unreachable := next((e for e in look_entities(look) if not reachable(self.hass, e)), None)):
                why = f"Home Assistant cannot reach {unreachable}"
        if why:
            LOGGER.info("%s dropped: %s (part for %s)", what, why, target)
            return None if away else False
        if command.action == "signal":
            LOGGER.info("%s %s (part for %s)", what, await self._signal(target, command, lamps), target)
            return False
        grouped = False
        off: tuple[str, ...] = ()
        reach: dict[str, tuple[str, ...]] = {}  # per group a call names, the lamps the call reaches
        if command.action == "step" and command.amount is not None:
            calls, off, reach = self._relative_step(command, lamps, free)
            grouped = bool(reach)
        elif command.action == "step":
            calls = self._step(command, lamps)
        elif command.action == "toggle":
            if "lit" not in part.toggle:
                part.toggle["lit"] = bool(self._lit(free))
            if group := self._group(command.address, lamps, free):
                # Home Assistant's own toggle of the group: off where a lamp of it is lit, otherwise on.
                calls = [("light", "toggle", {}, {"entity_id": [group]})]
                grouped = True
                off = lamps if part.toggle["lit"] else ()
            elif part.toggle["lit"]:
                lit = self._lit(lamps)
                calls = [("light", "turn_off", {}, {"entity_id": list(lit)})] if lit else []
            else:
                calls = [("light", "turn_on", {}, {"entity_id": list(lamps)})]
        else:
            # Its calls are made each, so that a lamp that refuses keeps no other from its look; action calls in order.
            try:
                prepared = calls_for(self.hass, look, lamps)
            except HomeAssistantError as err:
                why_err = f"look {look.name}: {err.__cause__ or err}"
                answer = self._record(
                    target, [], lamps, f"command {command.id} of {command.source}", Answer(REFUSED, why_err), look.name
                )
                LOGGER.info("%s %s (part for %s)", what, answer.answer, target)
                return False
            answer = await self._send_look_to(
                target,
                look,
                lamps,
                f"command {command.id} of {command.source}",
                False,
                look.kind != "actions",
                prepared=prepared,
            )
            if answer.answer in (SENT, SHADOW) and _calls_set_level(look, prepared):
                dropped_any = False
                for lamp in lamps:
                    if self._consume_level(lamp, shadow=(answer.answer == SHADOW)):
                        dropped_any = True
                if dropped_any:
                    await self._save()
            LOGGER.info("%s %s (part for %s)", what, answer.answer, target)
            if answer.answer == SENT:
                self._changed_outside(lamps)
            return answer.answer in (SENT, SHADOW)
        if calls:
            sent_calls: list[Call] = []
            answer = await self._send(
                target,
                calls,
                lamps,
                f"command {command.id} of {command.source}",
                False,
                each=True,
                whole=grouped,
                sent_calls=sent_calls,
                off=off,
            )
            stepped = lamps
            if command.action == "step" and (answer.answer == SHADOW or sent_calls):
                stepped = (
                    lamps
                    if answer.answer == SHADOW
                    else tuple(
                        lamp
                        for _, _, _, called in sent_calls
                        if called
                        for entity in called.get("entity_id", ())
                        for lamp in reach.get(entity, (entity,))
                    )
                )
                dropped_any = False
                for lamp in stepped:
                    if self._consume_level(lamp, shadow=(answer.answer == SHADOW)):
                        dropped_any = True
                if dropped_any:
                    await self._save()
            LOGGER.info("%s %s (part for %s)", what, answer.answer, target)
            if answer.answer == SENT:
                self._changed_outside(stepped)
            return answer.answer in (SENT, SHADOW)
        return False

    def _below(self, command: Command, lamps: tuple[str, ...]) -> tuple[str, ...]:
        """The lamps a command acts on: those where no wish of a slot above its source's highest slot wins, unless
        the source's row names the command as one that acts regardless of rank. A recall of a look the row lets
        write over a stream acts on a stream's lamps too, as a wish of it would."""
        if command.action in self.tables.regardless.get(command.source, ()):
            return lamps
        rank = {slot: index for index, slot in enumerate(self.tables.slots)}
        own = min(rank[slot] for slot in self.tables.sources[command.source])
        over = command.action == "recall" and command.look in self.tables.over_stream.get(command.source, ())
        return tuple(
            lamp
            for lamp in lamps
            if (winner := self.winner(lamp)) is None
            or rank[winner.slot] >= own
            or (over and isinstance(winner, Reservation))
        )

    def _lit(self, lamps: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(lamp for lamp in lamps if (state := self.hass.states.get(lamp)) and state.state == "on")

    def _step(self, command: Command, lamps: tuple[str, ...]) -> list[Call]:
        """Each lamp's new brightness from what it shows now and its technology's amount; one call per level."""
        row = self.tables.steps[command.step]
        up = command.direction == "up"
        registry = er.async_get(self.hass)
        levels: dict[int, list[str]] = {}
        for lamp in lamps if up and row.up == "all" else self._lit(lamps):
            state = self.hass.states.get(lamp)
            if state is None or state.state not in ("on", "off"):
                continue
            current = state.attributes.get("brightness") if state.state == "on" else 0
            entry = registry.async_get(lamp)
            amount = row.amount.get(entry.platform if entry else "", row.amount.get("default"))
            if current is None or amount is None:
                continue
            level = min(255, current + amount) if up else max(row.floor, current - amount)
            levels.setdefault(level, []).append(lamp)
        return [
            ("light", "turn_on", {"brightness": level}, {"entity_id": group})
            if level
            else ("light", "turn_off", {}, {"entity_id": group})
            for level, group in levels.items()
        ]

    def _relative_step(
        self, command: Command, lamps: tuple[str, ...], free: tuple[str, ...]
    ) -> tuple[list[Call], tuple[str, ...], dict[str, tuple[str, ...]]]:
        """The caller's amount as a step from what each light shows, worked out by Home Assistant: to the room's group
        where it reaches the whole room, otherwise to the lamps by name. Its row says which lamps a step up reaches.
        Answers the calls, the lamps they switch off, and per group a call names the lamps it reaches."""
        up = command.direction == "up"
        reached = tuple(
            lamp
            for lamp in (lamps if up and self.tables.steps[command.step].up == "all" else self._lit(lamps))
            if (state := self.hass.states.get(lamp)) is not None and state.state in (STATE_ON, STATE_OFF)
        )
        if not reached:
            return [], (), {}
        pct = command.amount if up else -command.amount
        if group := self._group(command.address, reached, free):
            off = reached if not up and _steps_to_off(self.hass.states.get(group), pct) else ()
            return [("light", "turn_on", {"brightness_step_pct": pct}, {"entity_id": [group]})], off, {group: reached}
        off = tuple(lamp for lamp in reached if not up and _steps_to_off(self.hass.states.get(lamp), pct))
        return [("light", "turn_on", {"brightness_step_pct": pct}, {"entity_id": list(reached)})], off, {}

    def _group(self, address: str, lamps: tuple[str, ...], free: tuple[str, ...]) -> str | None:
        """The room's group, where a call to `lamps` may go to it in one call: the address is a room that names a group
        Home Assistant can reach and that holds exactly the room's lamps (its `entity_id` attribute, as a bridge's room
        and a light group give it), no higher slot holds a lamp of the room, and `lamps` are each lamp of the room that
        Home Assistant can reach. Otherwise None, and the call goes to the lamps by name."""
        group = self.tables.groups.get(address)
        if group is None or not reachable(self.hass, group):
            return None
        room = set(self.tables.rooms[address])
        members = self.hass.states.get(group).attributes.get("entity_id")
        if not isinstance(members, (list, tuple, set, frozenset)) or set(members) != room or set(free) != room:
            return None
        return group if set(lamps) == {lamp for lamp in room if reachable(self.hass, lamp)} else None

    async def _signal(self, target: str, command: Command, lamps: tuple[str, ...]) -> str:
        """Blink against what each lamp shows, then give it back what it showed: no wish and no hold. A higher slot
        that takes one of the lamps meanwhile ends the blinking and restores any remaining flashed lamps."""
        before = {
            lamp: state for lamp in lamps if (state := self.hass.states.get(lamp)) and state.state in ("on", "off")
        }
        if not before:
            return "dropped: none of its lamps shows on or off"
        bright: dict[int, list[str]] = {}
        back_level: dict[str, int | None] = {}
        for lamp, state in before.items():
            level = state.attributes.get("brightness") if state.state == "on" else 0
            bright.setdefault(40 if level and level >= 100 else 180, []).append(lamp)
            back_level[lamp] = level
        flash = [("light", "turn_on", {"brightness": level}, {"entity_id": group}) for level, group in bright.items()]

        def restore_calls(which: tuple[str, ...]) -> list[Call]:
            grouped: dict[int | None, list[str]] = {}
            for lamp in which:
                if lamp in back_level:
                    grouped.setdefault(back_level[lamp], []).append(lamp)
            return [
                ("light", "turn_off", {}, {"entity_id": group})
                if level == 0
                else ("light", "turn_on", {} if level is None else {"brightness": level}, {"entity_id": group})
                for level, group in grouped.items()
            ]

        restore = restore_calls(lamps)
        by = f"command {command.id} of {command.source}"
        flashed: set[str] = set()
        self.signaling.update(lamps)
        try:
            for _ in range(command.blinks):
                for is_flash, calls in ((True, flash), (False, restore)):
                    free = self._below(command, lamps)
                    if free != lamps:
                        due = tuple(lamp for lamp in free if lamp in flashed)
                        if due:
                            sent_restore: list[Call] = []
                            ans = await self._send(
                                target, restore_calls(due), due, by, False, each=True, sent_calls=sent_restore
                            )
                            if ans.answer == SHADOW:
                                flashed.clear()
                            else:
                                for _, _, _, called in sent_restore:
                                    if called:
                                        flashed.difference_update(called.get("entity_id", ()))
                                flashed.intersection_update(free)
                        else:
                            flashed.intersection_update(free)
                        return "stopped: a higher slot took one of its lamps"
                    sent_calls: list[Call] = []
                    answer = await self._send(target, calls, lamps, by, False, each=not is_flash, sent_calls=sent_calls)
                    if is_flash:
                        if answer.answer == SHADOW:
                            flashed.update(lamps)
                        else:
                            for _, _, _, called in sent_calls:
                                if called:
                                    flashed.update(called.get("entity_id", ()))
                    else:
                        if answer.answer == SHADOW:
                            flashed.clear()
                        else:
                            for _, _, _, called in sent_calls:
                                if called:
                                    flashed.difference_update(called.get("entity_id", ()))
                    if answer.answer not in (SENT, SHADOW):
                        if is_flash and flashed:
                            due = tuple(lamp for lamp in self._below(command, lamps) if lamp in flashed)
                            if due:
                                sent_restore = []
                                ans = await self._send(
                                    target, restore_calls(due), due, by, False, each=True, sent_calls=sent_restore
                                )
                                if ans.answer == SHADOW:
                                    flashed.difference_update(due)
                                else:
                                    for _, _, _, called in sent_restore:
                                        if called:
                                            flashed.difference_update(called.get("entity_id", ()))
                        return f"stopped: {answer.answer}"
                    await asyncio.sleep(command.period / 2)
            return "sent"
        finally:
            self.signaling.difference_update(lamps)
            if flashed:
                dirty = False
                for lamp in tuple(flashed):
                    if self.shown.pop(lamp, None) is not None:
                        dirty = True
                    self.send_gen += 1
                    self.shown_gen[lamp] = self.send_gen
                self._decide()
                if dirty:
                    await self._save()

    # Read by the tests and by the engine's entities

    def winner(self, lamp: str) -> Wish | Reservation | None:
        holder = self.decision.winners.get(lamp)
        if holder is None:
            return None
        return self.wishes.get(holder) or self._reservation(holder)


COLOURS = {
    "color_temp": "color_temp_kelvin",
    "hs": "hs_color",
    "xy": "xy_color",
    "rgb": "rgb_color",
    "rgbw": "rgbw_color",
    "rgbww": "rgbww_color",
}


def target_name(hass: HomeAssistant, target: str) -> str:
    """A target by the title of its integration entry; an entity, or several targets together, as they are."""
    names = []
    for part in target.split(" "):
        entry = hass.config_entries.async_get_entry(part)
        names.append(entry.title if entry else part)
    return " ".join(names)


def picture_of(state: State) -> dict[str, Any]:
    """What a lamp shows: off, or on with its brightness and the colour of its colour mode."""
    if state.state != STATE_ON:
        return {"state": STATE_OFF}
    picture: dict[str, Any] = {"state": STATE_ON}
    if (brightness := state.attributes.get("brightness")) is not None:
        picture["brightness"] = brightness
    colour = COLOURS.get(state.attributes.get("color_mode"))
    if colour and (value := state.attributes.get(colour)) is not None:
        picture[colour] = list(value) if isinstance(value, (list, tuple)) else value
    return picture


__all__ = ["ACTIONS", "BACKGROUND", "LOGGER", "STANDING", "Lightdesk", "Refused"]
