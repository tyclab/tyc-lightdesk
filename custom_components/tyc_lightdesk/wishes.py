"""Wishes and the winner per lamp.

A wish names its slot, its look, an address of the tables, its source and its end (a time, a condition or none).
On each lamp the highest slot wins; inside a slot a standing wish beats a background one, and the newer the better.
A look that cannot be split shows only where its wish wins on every lamp it changes; until then it waits.

A stream's reservation holds its lamps in its source's highest slot like a wish, and sends them nothing: the stream
drives them. It also holds the lamps it darkens, which get an off. On a lamp a reservation holds, a wish of a source
that may write over a stream wins. A look that cannot be split goes out beside a stream where the stream's source
names the technology of the lamps it holds.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_to_bytes_or_none

from .tables import Look, Tables

STANDING = "standing"
BACKGROUND = "background"


RESERVED = "reserved"
ARMED = "armed"
UNKNOWN = "unknown"


@dataclass
class Wish:
    id: str
    seq: int
    """The order in which wishes were handed in; it survives a restart."""
    slot: str
    look: str
    address: str
    source: str
    kind: str = STANDING
    until: datetime | None = None
    condition: str | None = None
    """A template; the wish lasts while it renders true."""
    keep_level: bool = False
    kept: dict[str, int] = field(default_factory=dict)
    """Per lamp, the brightness it had before this wish's look was first sent to it."""
    live_kept: set[str] = field(default_factory=set)
    """Lamps whose kept level came from a live send rather than shadow only."""
    sent_to: set[str] = field(default_factory=set)
    """The lamps this wish's look was sent to."""
    presence: str | None = None
    """A hold's sensor of someone in its room: while it reads on, the hold has no end."""
    clear: float | None = None
    """A hold's seconds from its room's last reading of nobody to its end."""

    @property
    def started(self) -> datetime | None:
        """When the wish was handed in: an id is a ULID, whose first six bytes are that time in milliseconds."""
        if (data := ulid_to_bytes_or_none(self.id)) is None:
            return None
        return dt_util.utc_from_timestamp(int.from_bytes(data[:6]) / 1000)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "seq": self.seq,
            "slot": self.slot,
            "look": self.look,
            "address": self.address,
            "source": self.source,
            "kind": self.kind,
            "until": self.until.isoformat() if self.until else None,
            "condition": self.condition,
            "keep_level": self.keep_level,
            "kept": self.kept,
            "live_kept": sorted(self.live_kept),
            "sent_to": sorted(self.sent_to),
            "presence": self.presence,
            "clear": self.clear,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Wish:
        until = data.get("until")
        return cls(
            id=data["id"],
            seq=data["seq"],
            slot=data["slot"],
            look=data["look"],
            address=data["address"],
            source=data["source"],
            kind=data.get("kind", STANDING),
            until=dt_util.parse_datetime(until) if until else None,
            condition=data.get("condition"),
            keep_level=data.get("keep_level", False),
            kept=dict(data.get("kept", {})),
            live_kept=set(data.get("live_kept", data.get("kept", {}).keys())),
            sent_to=set(data.get("sent_to", [])),
            presence=data.get("presence"),
            clear=data.get("clear"),
        )


@dataclass
class Reservation:
    """A stream's hold on its lamps: one per source, for one session and one arm."""

    id: str
    seq: int
    source: str
    slot: str
    session: str
    arm: str
    address: str
    """The lamps the stream drives."""
    previous: tuple[str, ...] = ()
    """The addresses of the source's earlier arms that no answer has settled: they stay reserved until one does."""
    darken: str | None = None
    """The lamps outside the stream that the reservation switches off."""
    keep: bool = False
    picture: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Per darkened lamp, what it showed when it was reserved; kept only when the reservation asks for it."""
    answer: str = RESERVED
    """What the stream's player last said: reserved (nothing yet), armed, or unknown (an answer without its state)."""
    kind: str = STANDING

    def streamed(self, tables: Tables) -> tuple[str, ...]:
        lamps: dict[str, None] = {}
        for address in (self.address, *self.previous):
            lamps.update(dict.fromkeys(tables.lamps(address) or ()))
        return tuple(lamps)

    def darkened(self, tables: Tables) -> tuple[str, ...]:
        streamed = self.streamed(tables)
        return tuple(lamp for lamp in tables.lamps(self.darken) or () if lamp not in streamed) if self.darken else ()

    def lamps(self, tables: Tables) -> tuple[str, ...]:
        return self.streamed(tables) + self.darkened(tables)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "seq": self.seq,
            "source": self.source,
            "slot": self.slot,
            "session": self.session,
            "arm": self.arm,
            "address": self.address,
            "previous": list(self.previous),
            "darken": self.darken,
            "keep": self.keep,
            "picture": self.picture,
            "answer": self.answer,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Reservation:
        fields = {key: data[key] for key in cls.__dataclass_fields__ if key != "kind" and key in data}
        fields["previous"] = tuple(fields.get("previous", ()))
        return cls(**fields)


def splittable(look: Look) -> bool:
    """Whether a look can go out to part of its lamps.

    Values can. A part of a scene or of a preset would need each lamp's own values, which the engine does not read:
    such a look goes out whole, even when its table says it may be split.
    """
    return look.split and look.kind == "values"


def lamps_of(tables: Tables, holder: Wish | Reservation) -> tuple[str, ...]:
    if isinstance(holder, Reservation):
        return holder.lamps(tables)
    return tables.lamps(holder.address) or ()


def reservation_misfits(tables: Tables, reservation: Reservation) -> str | None:
    """Why the tables cannot take this reservation, or None."""
    if reservation.source not in tables.sources:
        return f"{reservation.source!r} is no source"
    if reservation.slot not in tables.sources[reservation.source]:
        return f"source {reservation.source} may not wish in slot {reservation.slot}"
    for address in filter(None, (reservation.address, *reservation.previous, reservation.darken)):
        if reason := tables.no_address(address):
            return reason
    return None


def why_not(tables: Tables, wish: Wish) -> str | None:
    """Why the tables cannot take this wish, or None."""
    if wish.slot not in tables.slots:
        return f"{wish.slot!r} is no slot"
    if wish.source not in tables.sources:
        return f"{wish.source!r} is no source"
    if wish.slot not in tables.sources[wish.source]:
        return f"source {wish.source} may not wish in slot {wish.slot}"
    return look_misfits(tables, wish.look, wish.address)


def look_misfits(tables: Tables, name: str, address: str) -> str | None:
    """Why a look cannot go to an address, or None."""
    look = tables.looks.get(name)
    if look is None:
        return f"{name!r} is no look"
    if reason := tables.no_address(address):
        return reason
    lamps = tables.lamps(address)
    if look.lamps is not None:
        own = set(tables.lamps(look.lamps) or ())
        if not set(lamps) <= own:
            return f"look {look.name} changes {look.lamps}, which does not hold all of {address}"
        if not splittable(look) and set(lamps) != own:
            return f"look {look.name} goes out whole: its address is all of {look.lamps}"
    return None


@dataclass(frozen=True)
class Decision:
    winners: dict[str, str]
    """Per lamp, the id of the wish or the reservation that wins on it."""
    shows: dict[str, tuple[str, ...]]
    """Per wish, the lamps its look goes to; per reservation, the lamps it holds."""
    waits: dict[str, tuple[str, ...]]
    """Per wish whose look cannot be split, the lamps it waits for."""


def decide(
    tables: Tables,
    wishes: Iterable[Wish],
    reservations: Iterable[Reservation] = (),
    beside: frozenset[tuple[str, str]] = frozenset(),
) -> Decision:
    """The winner per lamp. `beside` holds (reservation, lamp) where a look that goes out whole may pass the stream."""
    wishes = list(wishes)
    holders: list[Wish | Reservation] = [*wishes, *reservations]
    rank = {slot: index for index, slot in enumerate(tables.slots)}

    def key(holder: Wish | Reservation) -> tuple[int, bool, int]:
        return (rank[holder.slot], holder.kind != STANDING, -holder.seq)

    best: dict[str, Wish | Reservation] = {}
    over: dict[str, Wish] = {}
    for holder in holders:
        for lamp in lamps_of(tables, holder):
            if lamp not in best or key(holder) < key(best[lamp]):
                best[lamp] = holder
            if isinstance(holder, Wish) and holder.look in tables.over_stream.get(holder.source, ()):
                if lamp not in over or key(holder) < key(over[lamp]):
                    over[lamp] = holder
    for lamp, holder in best.items():
        if isinstance(holder, Reservation) and lamp in over:
            best[lamp] = over[lamp]
    winners = {lamp: holder.id for lamp, holder in best.items()}
    shows: dict[str, tuple[str, ...]] = {}
    waits: dict[str, tuple[str, ...]] = {}
    for holder in holders:
        lamps = lamps_of(tables, holder)
        mine = tuple(lamp for lamp in lamps if winners.get(lamp) == holder.id)
        if not mine:
            continue
        if isinstance(holder, Reservation) or splittable(tables.looks[holder.look]) or len(mine) == len(lamps):
            shows[holder.id] = mine
            continue
        others = tuple(lamp for lamp in lamps if lamp not in mine)
        if all((winners[lamp], lamp) in beside for lamp in others):
            shows[holder.id] = mine
        else:
            waits[holder.id] = others
    return Decision(winners=winners, shows=shows, waits=waits)
