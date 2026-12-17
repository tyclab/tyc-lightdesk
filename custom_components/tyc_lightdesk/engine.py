"""The engine: the tables, the wishes, the store, and the queue through which every send goes out.

The store is written at every change, so that a kill of Home Assistant keeps what was handed in. Nothing is sent
before Home Assistant has started: then each wish's condition is read, and every lamp whose winner differs from the
wish last sent to it gets the winner's look. A queued send is checked when it leaves the queue: it goes only to the
lamps on which its wish still wins.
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

from .send import async_send, calls_for
from .tables import Tables, check, read_folder
from .wishes import BACKGROUND, STANDING, Decision, Wish, decide, splittable, why_not

LOGGER = logging.getLogger(__package__)
STORE_VERSION = 1
STORE_KEY = "tyc_lightdesk.wishes"


class Refused(Exception):
    """A wish or a command the engine cannot take; the message says why."""


@dataclass(frozen=True)
class LookSend:
    wish: str
    lamps: tuple[str, ...]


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
        self.queue: deque[LookSend] = deque()
        self.queued: set[tuple[str, str]] = set()
        self.draining: asyncio.Task | None = None
        self.ends: dict[str, list[CALLBACK_TYPE]] = {}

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
        for wish in list(self.wishes.values()):
            if reason := why_not(tables, wish):
                LOGGER.info("Wish %s of %s dropped by the reload: %s", wish.id, wish.source, reason)
                self._remove(wish.id)
        self._decide()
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
                continue
            self.wishes[wish.id] = wish
        self.decision = decide(self.tables, self.wishes.values())
        async_at_started(self.hass, self._async_started)

    async def _async_started(self, hass: HomeAssistant) -> None:
        self.started = True
        for wish in list(self.wishes.values()):
            if wish.id in self.wishes:
                self._watch_end(wish)
        self._decide()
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
        )
        if reason := why_not(self.tables, wish):
            raise Refused(reason)
        if until is not None and until <= dt_util.utcnow():
            raise Refused("its end has passed")
        if condition is not None and self.started and not self._holds(condition):
            raise Refused("its condition does not hold")
        self.seq = wish.seq
        old = next((w for w in self.wishes.values() if (w.slot, w.source) == (slot, source)), None)
        if old is not None:
            # A renewal: one wish per source in a slot.
            self._remove(old.id)
        self.wishes[wish.id] = wish
        if self.started:
            self._watch_end(wish)
        self._decide()
        await self._save()
        return wish.id

    async def async_release(self, wish_id: str) -> bool:
        """End a wish by its id; False for an id the engine does not hold (ended, renewed or never given)."""
        if wish_id not in self.wishes:
            return False
        self._remove(wish_id)
        self._decide()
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
        self._decide()
        self.hass.async_create_task(self._save(), "tyc_lightdesk save", eager_start=False)

    # Deciding and sending

    @callback
    def _decide(self) -> None:
        """Work every winner out; queue a send to each lamp whose winner is not the wish last sent to it."""
        self.decision = decide(self.tables, self.wishes.values())
        if not self.started:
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
        self._kick()

    @callback
    def _kick(self) -> None:
        if self.started and self.queue and (self.draining is None or self.draining.done()):
            self.draining = self.hass.async_create_task(self._drain(), "tyc_lightdesk queue", eager_start=False)

    async def _drain(self) -> None:
        while self.queue:
            item = self.queue.popleft()
            try:
                await self._send_look(item)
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
        await async_send(self.hass, calls_for(self.hass, look, lamps))
        for lamp in lamps:
            self.shown[lamp] = wish.id
        wish.sent_to.update(lamps)
        # The wish may have ended or lost while its look was on the way: the winner's look goes out again.
        self._decide()
        await self._save()

    # Read by the tests and, later, by the engine's entities

    def winner(self, lamp: str) -> Wish | None:
        wish_id = self.decision.winners.get(lamp)
        return self.wishes.get(wish_id) if wish_id else None


__all__ = ["BACKGROUND", "STANDING", "Lightdesk", "Refused"]
