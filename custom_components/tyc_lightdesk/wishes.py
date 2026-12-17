"""Wishes and the winner per lamp.

A wish names its slot, its look, an address of the tables, its source and its end (a time, a condition or none).
On each lamp the highest slot wins; inside a slot a standing wish beats a background one, and the newer the better.
A look that cannot be split shows only where its wish wins on every lamp it changes; until then it waits.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.util import dt as dt_util

from .tables import Look, Tables

STANDING = "standing"
BACKGROUND = "background"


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
    sent_to: set[str] = field(default_factory=set)
    """The lamps this wish's look was sent to."""
    presence: str | None = None
    """A hold's sensor of someone in its room: while it reads on, the hold has no end."""
    clear: float | None = None
    """A hold's seconds from its room's last reading of nobody to its end."""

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
            sent_to=set(data.get("sent_to", [])),
            presence=data.get("presence"),
            clear=data.get("clear"),
        )


def splittable(look: Look) -> bool:
    """Whether a look can go out to part of its lamps.

    Values can. A part of a scene or of a preset would need each lamp's own values, which the engine does not read:
    such a look goes out whole, even when its table says it may be split.
    """
    return look.split and look.kind == "values"


def lamps_of(tables: Tables, wish: Wish) -> tuple[str, ...]:
    return tables.lamps(wish.address) or ()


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
    """Per lamp, the id of the wish that wins on it."""
    shows: dict[str, tuple[str, ...]]
    """Per wish, the lamps its look goes to."""
    waits: dict[str, tuple[str, ...]]
    """Per wish whose look cannot be split, the lamps it waits for."""


def decide(tables: Tables, wishes: Iterable[Wish]) -> Decision:
    wishes = list(wishes)
    rank = {slot: index for index, slot in enumerate(tables.slots)}
    best: dict[str, tuple[tuple[int, bool, int], Wish]] = {}
    for wish in wishes:
        key = (rank[wish.slot], wish.kind != STANDING, -wish.seq)
        for lamp in lamps_of(tables, wish):
            if lamp not in best or key < best[lamp][0]:
                best[lamp] = (key, wish)
    winners = {lamp: wish.id for lamp, (_, wish) in best.items()}
    shows: dict[str, tuple[str, ...]] = {}
    waits: dict[str, tuple[str, ...]] = {}
    for wish in wishes:
        lamps = lamps_of(tables, wish)
        mine = tuple(lamp for lamp in lamps if winners.get(lamp) == wish.id)
        if not mine:
            continue
        if splittable(tables.looks[wish.look]) or len(mine) == len(lamps):
            shows[wish.id] = mine
        else:
            waits[wish.id] = tuple(lamp for lamp in lamps if lamp not in mine)
    return Decision(winners=winners, shows=shows, waits=waits)
