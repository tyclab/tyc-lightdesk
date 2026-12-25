# Design

## Context

Three reviews found faults of one kind in the rule row: a piece of what the engine kept for a room outlived the
moment it belonged to. Release 0.4.2 removed the lamps a wish "saw lit" and kept one more piece, the rooms none of
whose lamps had a reading; this review's first two faults are that piece.

## Decisions

**D1. A room's return is read at a lamp's report.** The reporting lamp had no reading and is lit now, and every
other lamp of the room that has a reading got its own back within `RETURN` seconds. So the lamps of a bridge that was
away bring the room back in whatever order they report, also where a home writes them all before the engine hears
of the first; and a lamp that kept its reading keeps one lamp's return from timing the room, whatever it shows and
whenever a hand changed it. Of the lamps the engine keeps only when each got its reading back; a time older than
`RETURN` counts for nothing, so nothing here outlives a minute. What the row keeps beside it: its wish, the room's
end with its timer, and the look and the time read last.

**D2. An off is read after its turn.** The lamp's report schedules the reading with `call_soon`; reports that came in
the same turn, as the items of one message of a bridge, are in by then. Home Assistant writes each lamp's state as
its item is handled, so a look that swaps lamps showed every lamp off between two items. Reports that come apart
still read as an off; a wait long enough for those would hold every real off back as long. The `hand_off` hold's
task already ran after the turn and now reads the lamps again when it takes the hold.

**D3. A reload reads every row's room.** The rooms were found by the source of the wish that ended; after a row got
another source that named nothing.

**D4. The walk checks reasons, not only states.** The first fault left every state whole: the room was timed, with
its timer, within its time. What was wrong was that nothing had timed it. The walk now knows which steps time a room
and which calls a step may bring, and fails on an end or a call without one.

## Risks / Trade-offs

- `RETURN` is a minute. A lamp that comes back lit more than a minute after the other lamps of its room came back
  does not time the room.
- The walk's looks are values; a look that goes out whole, a hold's own time and a stream are not in it.
