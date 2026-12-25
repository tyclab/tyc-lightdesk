# Design

## Context

Release 0.4.1 kept, per room with a rule row: the row's wish, the room's end and its timer, the look and the time read
last, the lamps the wish saw lit, and whether no lamp could be reached. Each of the review's faults is one of these
outliving its moment.

## Decisions

**D1. The wish ends by what the lamps read at an off, not by what the engine remembers.** A lamp's report from on to
off ends the wish when no lamp that has a reading is lit. The set of lamps the wish saw lit is gone: a lamp that was
remembered as lit and then lost its reading kept the wish for good. A lamp without a reading, unavailable or unknown,
counts for nothing. What stays from 0.4.1: lamps that only drop out end no wish, and a lamp that comes back dark gets
the look, since neither is a report from on to off.

**D2. The wish always has an end.** Timing a room always sets an end (D4). A wish handed with the row's source for a
room that is not timed times it. At a start of Home Assistant an end that passed while it was down is not kept; the
wish then goes with it unless a lamp is lit, in which case the room is timed from the start. So no wish stands
without a time at which the engine looks at it again.

**D3. A dark room without the wish has no end, read at the moments that make it so.** A lamp's report of off, the end
of the row's wish (by whatever way a wish ends) and a start of Home Assistant. Not at any other moment: a lit lamp
that only loses its reading leaves the room's readings dark for a while, and its end must stay.

**D4. A time that cannot be read is the one read last, or a minute.** The row's time is a template; after a start
none was read yet. Without a time the end could not be set again, and the end's own code went on to the off.

**D5. A start reads the row's hands.** A control under `hands` whose event is newer than the wish was pressed while
the engine did not watch, as while Home Assistant started: the hand took the room.

**D6. The walk.** The faults of three reviews were all found by putting the row's events in an order nobody had
written a test for. `WalkTests` draws orders from seeds and checks the invariants after each step; a failure names the
seed and the last steps.

## Risks / Trade-offs

- The engine reads each lamp's report as it comes. A look that lights other lamps than the look before it may leave
  every lamp off for a moment; that moment reads as the room switched off and ends the row's wish. The README says so.
- At a start with one lamp without a reading and the others off, the wish is over although the lamp that is away may
  be the lit one; it then comes back lit and stays so until the next walk.
