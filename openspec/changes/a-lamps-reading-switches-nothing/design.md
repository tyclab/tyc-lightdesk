# Design: a lamp's reading switches nothing

## Context

A rule row keeps three things for its room: the row's wish, the room's end with its timer, and the look and the time
it read last. Releases 0.4.1 to 0.4.3 each added something about the lamps to them: lamps seen lit, a room
remembered as away, the time each lamp got its reading back. Each was there to answer one question, whether a room
that comes back lit must be timed, and each answered it wrongly for some order of reports.

## Goals / Non-Goals

- Goal: one rule that needs no order and no memory of the lamps, written as a table and tested cell by cell.
- Non-goal: to see a look that lights other lamps than the look before it. Named, not built.

## Decisions

**D1. A report about a reading is no event for the row.** Only a lamp that read on and reads off is an off. A lamp
that loses its reading, or gets one back, changes neither the wish nor the end, whatever it reads then and whatever
the other lamps do. What the engine sends to a lamp that is back is the engine's older rule, unchanged: a lamp that
was unavailable gets the look that wins on it.

**D2. The end reads what was not seen.** The question the memories answered is asked once, at the room's end, of the
room as it then is. Nobody there and a lamp lit: the off. Nobody there and the room dark: the end is gone. No lamp
with a reading: the off would find none, so the time counts again; the row's wish is over all the same, as it is
wanted no longer than the room's time. A room timed before its lamps went away therefore still has its end when
they come back.

**D3. Without a reading at a start of Home Assistant, a room is timed.** A lit room without an end to come is timed
at a start; a room none of whose lamps has a reading may be lit, so it is timed too and read at that end. A wish
whose time ended while Home Assistant was down is over where no lamp is lit, as before.

**D4. A room that had no end has none after its lamps were away.** Until 0.4.3 a room that came back lit was timed
where it had no end. That was there for the off that found no lamp, which D2 now repeats. For a room lit by hand it
set an end no walk had asked for, and it is what needed the memories.

**D5. A start makes a wish only for a room that reads dark.** It read "not lit and a lamp can be reached" before;
with lamps that read unknown a wish went out to them.

**D6. An off is read when it is reported.** 0.4.3's turn of waiting let the off end a wish that began after it.

**D7. A kept look must still be in the tables.** At a reload a row that cannot be read keeps the look it gave last
only where the new tables have it for the room; else it has none until it can be read. A start whose wish the engine
refuses, for any reason, reads the room again and leaves no end on a dark one.

## Risks / Trade-offs

- A dark room keeps an end for at most the row's time in two cases: its lamps come back dark while an end stands,
  and a start of Home Assistant with no lamp read yet. A lamp lit by hand in that time, with nobody read at the end,
  is switched off at it.
- A look that lights other lamps than the look before it, with every lamp off in between, ends the row's wish and is
  an off for the room's `hand_off`. No record of a bridge that reports so; the README names it.
- While a bridge is away for long, the end of a timed room counts again each time it comes and is stored each time.

## Open Questions

None.
