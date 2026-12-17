"""The engine: the tables, the wishes, the store, and the queue through which every send goes out.

The store is written at every change, so that a kill of Home Assistant keeps what was handed in. Nothing is sent
before Home Assistant has started: then each wish's condition is read, and every lamp whose winner differs from the
wish last sent to it gets the winner's look. A queued send is checked when it leaves the queue: it goes only to the
lamps on which its wish still wins.

A command (a step, a toggle, a recall or a signal) waits in the same queue. It is checked when it leaves the queue,
sent once if it still applies, and otherwise dropped; it is not stored, so a restart never sends it again.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    TrackTemplate,
    TrackTemplateResult,
    async_track_point_in_utc_time,
    async_track_template_result,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.template import Template, result_as_boolean
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from .send import Call, async_send, calls_for
from .tables import ACTIONS, Tables, check, read_folder
from .wishes import BACKGROUND, STANDING, Decision, Wish, decide, look_misfits, splittable, why_not

LOGGER = logging.getLogger(__package__)
STORE_VERSION = 1
STORE_KEY = "tyc_lightdesk.wishes"


class Refused(Exception):
    """A wish or a command the engine cannot take; the message says why."""


@dataclass(frozen=True)
class LookSend:
    wish: str
    lamps: tuple[str, ...]


@dataclass(frozen=True)
class LevelSend:
    lamp: str
    level: int
    after: str | None
    """The wish that wins on the lamp once the kept wish has ended; the level goes out only after its look."""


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
    look: str | None = None
    blinks: int = 3
    period: float = 1.0


class Lightdesk:
    def __init__(self, hass: HomeAssistant, folder: Path) -> None:
        self.hass = hass
        self.folder = folder
        self.tables: Tables | None = None
        self.wishes: dict[str, Wish] = {}
        self.seq = 0
        self.shown: dict[str, str] = {}
        """Per lamp, the id of the wish whose look the engine sent to it last."""
        self.decision = Decision({}, {}, {})
        self.started = False
        self.store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, STORE_KEY)
        self.queue: deque[LookSend | LevelSend | Command] = deque()
        self.queued: set[tuple[str, str]] = set()
        self.draining: asyncio.Task | None = None
        self.ends: dict[str, list[CALLBACK_TYPE]] = {}
        self.dropped: list[Wish] = []
        """Wishes dropped at the setup, whose kept levels go back once Home Assistant has started."""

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
        tables = await self.async_load()
        lamps = {lamp for room in tables.rooms.values() for lamp in room}
        self.shown = {lamp: wish for lamp, wish in self.shown.items() if lamp in lamps}
        dropped = []
        for wish in list(self.wishes.values()):
            if reason := why_not(tables, wish):
                LOGGER.info("Wish %s of %s dropped by the reload: %s", wish.id, wish.source, reason)
                dropped.append(self._remove(wish.id))
        self._decide(dropped)
        await self._save()

    # Start and store

    async def async_setup(self) -> None:
        await self.async_load()
        data = await self.store.async_load() or {}
        self.seq = data.get("seq", 0)
        self.shown = dict(data.get("shown", {}))
        now = dt_util.utcnow()
        for item in data.get("wishes", []):
            wish = Wish.from_dict(item)
            reason = why_not(self.tables, wish) or ("its end passed" if wish.until and wish.until <= now else None)
            if reason:
                LOGGER.info("Wish %s of %s dropped at the start: %s", wish.id, wish.source, reason)
                self.dropped.append(wish)
                continue
            self.wishes[wish.id] = wish
        self.decision = decide(self.tables, self.wishes.values())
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
        self._decide(self.dropped)
        self.dropped = []
        await self._save()

    def _data(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "wishes": [wish.as_dict() for wish in self.wishes.values()],
            "shown": self.shown,
        }

    async def _save(self) -> None:
        await self.store.async_save(self._data())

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
    ) -> str:
        """Take a wish and answer with its id, or refuse it with the reason."""
        wish = Wish(
            id=ulid_now(),
            seq=self.seq + 1,
            slot=slot,
            look=look,
            address=address,
            source=source,
            kind=kind,
            until=until,
            condition=condition,
            keep_level=keep_level,
        )
        if reason := why_not(self.tables, wish):
            raise Refused(reason)
        if until is not None and until <= dt_util.utcnow():
            raise Refused("its end has passed")
        if condition is not None and self.started and not self._holds(condition):
            raise Refused("its condition does not hold")
        self.seq = wish.seq
        ended = []
        old = next((w for w in self.wishes.values() if (w.slot, w.source) == (slot, source)), None)
        if old is not None:
            # A renewal: one wish per source in a slot. A kept level stays kept where the renewal keeps levels too.
            self._remove(old.id)
            if keep_level and old.keep_level:
                lamps = set(self.tables.lamps(address) or ())
                wish.kept = {lamp: level for lamp, level in old.kept.items() if lamp in lamps}
                old.kept = {lamp: level for lamp, level in old.kept.items() if lamp not in lamps}
            ended.append(old)
        self.wishes[wish.id] = wish
        if self.started:
            self._watch_end(wish)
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
        for cancel in self.ends.pop(wish_id, []):
            cancel()
        self.queued = {(wish, lamp) for wish, lamp in self.queued if wish != wish_id}
        return self.wishes.pop(wish_id)

    def _holds(self, condition: str) -> bool:
        try:
            return result_as_boolean(Template(condition, self.hass).async_render())
        except TemplateError as err:
            LOGGER.warning("Condition %s cannot be read: %s", condition, err)
            return False

    def _watch_end(self, wish: Wish) -> None:
        """Track a wish's end: its time and its condition."""
        cancels = self.ends.setdefault(wish.id, [])
        if wish.until is not None:

            @callback
            def time_ended(_now: datetime) -> None:
                self._end(wish.id, "its time ended")

            cancels.append(async_track_point_in_utc_time(self.hass, time_ended, wish.until))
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

        A wish that ended and kept levels gives each lamp its level back, after the look that wins on the lamp then;
        not where that look is of values, which set the brightness themselves.
        """
        self.decision = decide(self.tables, self.wishes.values())
        if not self.started:
            self.dropped.extend(ended or ())
            return
        for wish_id, lamps in self.decision.shows.items():
            wish = self.wishes[wish_id]
            look = self.tables.looks[wish.look]
            due = tuple(lamp for lamp in lamps if self.shown.get(lamp) != wish_id)
            if not look.again:
                due = tuple(lamp for lamp in due if lamp not in wish.sent_to)
            if not splittable(look):
                # Goes out whole, once: a queued send of it is checked again when it leaves the queue.
                due = lamps if due and not any((wish_id, lamp) in self.queued for lamp in lamps) else ()
            else:
                due = tuple(lamp for lamp in due if (wish_id, lamp) not in self.queued)
            if not due:
                continue
            self.queue.append(LookSend(wish_id, due))
            self.queued.update((wish_id, lamp) for lamp in due)
        for wish in ended or ():
            for lamp, level in list(wish.kept.items()):
                if self.shown.get(lamp) != wish.id:
                    continue  # another look went out over it, or its own is still on the way
                del wish.kept[lamp]
                after = self.decision.winners.get(lamp)
                if after is None or self.tables.looks[self.wishes[after].look].kind != "values":
                    self.queue.append(LevelSend(lamp, level, after))
        self._kick()

    @callback
    def _kick(self) -> None:
        if self.started and self.queue and (self.draining is None or self.draining.done()):
            self.draining = self.hass.async_create_task(self._drain(), "tyc_lightdesk queue", eager_start=False)

    async def _drain(self) -> None:
        while self.queue:
            item = self.queue.popleft()
            try:
                if isinstance(item, LookSend):
                    await self._send_look(item)
                elif isinstance(item, LevelSend):
                    await self._send_level(item)
                else:
                    await self._run(item)
            except Exception:
                LOGGER.exception("Send %s failed", item)

    async def _send_look(self, item: LookSend) -> None:
        """A send counts as queued until it is done, so that no decision meanwhile queues it again."""
        try:
            await self._send_look_now(item)
        finally:
            self.queued -= {(item.wish, lamp) for lamp in item.lamps}

    async def _send_look_now(self, item: LookSend) -> None:
        wish = self.wishes.get(item.wish)
        showing = self.decision.shows.get(item.wish, ())
        lamps = tuple(lamp for lamp in item.lamps if lamp in showing)
        if wish is None or not lamps:
            return
        look = self.tables.looks[wish.look]
        if not splittable(look):
            lamps = showing
        if wish.keep_level:
            for lamp in lamps:
                state = self.hass.states.get(lamp)
                if lamp not in wish.kept and state and state.state == "on" and state.attributes.get("brightness"):
                    wish.kept[lamp] = int(state.attributes["brightness"])
        await async_send(self.hass, calls_for(self.hass, look, lamps))
        for lamp in lamps:
            self.shown[lamp] = wish.id
        wish.sent_to.update(lamps)
        # The wish may have ended or lost while its look was on the way: the winner's look goes out again, and an
        # end gives back the levels it kept.
        self._decide(None if wish.id in self.wishes else [wish])
        await self._save()

    async def _send_level(self, item: LevelSend) -> None:
        """A kept level goes out if the lamp is lit and nothing but the expected winner was sent to it since."""
        state = self.hass.states.get(item.lamp)
        if state is None or state.state != "on" or self.decision.winners.get(item.lamp) != item.after:
            return
        if item.after is not None and self.shown.get(item.lamp) != item.after:
            return
        await async_send(self.hass, [("light", "turn_on", {"brightness": item.level}, {"entity_id": [item.lamp]})])

    # Commands

    async def async_command(
        self,
        *,
        action: str,
        address: str,
        source: str,
        check: str | None = None,
        limit: float = 10,
        step: str | None = None,
        direction: str | None = None,
        look: str | None = None,
        blinks: int = 3,
        period: float = 1.0,
    ) -> str:
        """Queue a command and answer with its id, or refuse it with the reason."""
        if reason := self._command_misfits(action, address, source, step, direction, look):
            raise Refused(reason)
        command = Command(
            id=ulid_now(),
            action=action,
            address=address,
            source=source,
            check=check or ("lit" if action == "step" else "none"),
            deadline=self.hass.loop.time() + limit,
            step=step,
            direction=direction,
            look=look,
            blinks=blinks,
            period=period,
        )
        self.queue.append(command)
        self._kick()
        return command.id

    def _command_misfits(
        self, action: str, address: str, source: str, step: str | None, direction: str | None, look: str | None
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
        if action == "recall":
            return look_misfits(tables, look, address) if look else "a recall names its look"
        return None

    async def _run(self, command: Command) -> None:
        """A command leaves the queue: sent once if it still applies, otherwise dropped, or expired past its limit."""
        what = f"Command {command.id} ({command.action} for {command.address} from {command.source})"
        if self.hass.loop.time() > command.deadline:
            LOGGER.info("%s expired: its time limit passed", what)
            return
        why = None
        lamps = ()
        if reason := self._command_misfits(
            command.action, command.address, command.source, command.step, command.direction, command.look
        ):
            why = reason
        else:
            every = self.tables.lamps(command.address)
            lamps = self._below(command, every)
            if not lamps:
                why = f"a higher slot holds every lamp of {command.address}"
            elif command.action == "recall" and lamps != every and not splittable(self.tables.looks[command.look]):
                why = f"look {command.look} goes out whole and a higher slot holds part of {command.address}"
            elif command.check == "lit" and not self._lit(lamps):
                why = f"no lamp of {command.address} is lit"
        if why:
            LOGGER.info("%s dropped: %s", what, why)
            return
        if command.action == "signal":
            LOGGER.info("%s %s", what, await self._signal(command, lamps))
            return
        LOGGER.info("%s sent", what)
        if command.action == "step":
            calls = self._step(command, lamps)
        elif command.action == "toggle":
            lit = self._lit(lamps)
            calls = (
                [("light", "turn_off", {}, {"entity_id": list(lit)})]
                if lit
                else [("light", "turn_on", {}, {"entity_id": list(lamps)})]
            )
        else:
            calls = calls_for(self.hass, self.tables.looks[command.look], lamps)
        await async_send(self.hass, calls)

    def _below(self, command: Command, lamps: tuple[str, ...]) -> tuple[str, ...]:
        """The lamps a command acts on: those where no wish of a slot above its source's highest slot wins, unless
        the source's row names the command as one that acts regardless of rank."""
        if command.action in self.tables.regardless.get(command.source, ()):
            return lamps
        rank = {slot: index for index, slot in enumerate(self.tables.slots)}
        own = min(rank[slot] for slot in self.tables.sources[command.source])
        return tuple(lamp for lamp in lamps if (winner := self.winner(lamp)) is None or rank[winner.slot] >= own)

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

    async def _signal(self, command: Command, lamps: tuple[str, ...]) -> str:
        """Blink against what each lamp shows, then give it back what it showed: no wish and no hold. A higher slot
        that takes one of the lamps meanwhile ends the blinking; its look goes out. Answers what became of it."""
        before = {
            lamp: state for lamp in lamps if (state := self.hass.states.get(lamp)) and state.state in ("on", "off")
        }
        if not before:
            return "dropped: none of its lamps shows on or off"
        bright: dict[int, list[str]] = {}
        back: dict[int | None, list[str]] = {}
        for lamp, state in before.items():
            level = state.attributes.get("brightness") if state.state == "on" else 0
            bright.setdefault(40 if level and level >= 100 else 180, []).append(lamp)
            back.setdefault(level, []).append(lamp)
        flash = [("light", "turn_on", {"brightness": level}, {"entity_id": group}) for level, group in bright.items()]
        restore = [
            ("light", "turn_off", {}, {"entity_id": group})
            if level == 0
            else ("light", "turn_on", {} if level is None else {"brightness": level}, {"entity_id": group})
            for level, group in back.items()
        ]
        for _ in range(command.blinks):
            for calls in (flash, restore):
                if self._below(command, lamps) != lamps:
                    return "stopped: a higher slot took one of its lamps"
                await async_send(self.hass, calls)
                await asyncio.sleep(command.period / 2)
        return "sent"

    # Read by the tests and, later, by the engine's entities

    def winner(self, lamp: str) -> Wish | None:
        wish_id = self.decision.winners.get(lamp)
        return self.wishes.get(wish_id) if wish_id else None


__all__ = ["BACKGROUND", "STANDING", "Lightdesk", "Refused"]
