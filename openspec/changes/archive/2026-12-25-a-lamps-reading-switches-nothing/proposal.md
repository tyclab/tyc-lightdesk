# Proposal: a lamp's reading switches nothing

## Why

A fourth review of a home that uses the rule row found three faults, two of them added by release 0.4.3, and four
releases in a row had each closed one hole about lamps without a reading and opened the next.

- 0.4.3 read an off one turn later, to see a look that lights other lamps than the look before it. A walk, an
  arrival or a rule's wish in the turn of the room's off was read before that off, and the off then ended the new
  wish: someone walked into a dark room and got no light.
- 0.4.3 kept when each lamp got its reading back, to time a room that comes back lit. Within a minute of a return,
  one lamp that dropped out and came back timed a room lit by hand, and so did two lamps that dropped out one after
  the other in a room that never lost its reading.
- A reload kept the look a row gave last while the row could not be read, also where the new tables no longer had
  that look; a start then timed the room, its wish was refused, and the end stayed on a dark room.

The first two share a cause: the engine took a lamp's report about its reading for something that happened to the
room, and so had to guess from the order and the time of the reports.

## What Changes

- One rule for lamps without a reading. A lamp that loses its reading, or gets one back, is neither switched on nor
  off: it times nothing, ends nothing and untimes nothing, alone or with every lamp of the room, in any order.
  Whether a room is lit is read from the lamps that have a reading. While none has one, a start makes no wish, and
  the room's end sends no off but counts again.
- So nothing is kept about the lamps. A room that was timed before its lamps went away still has its end when they
  come back, and goes dark at it; a room that had no end has none after it. At a start of Home Assistant a room
  none of whose lamps has a reading yet is timed, as a lit one is.
- An off is read when it is reported, as before 0.4.3. That a look which lights other lamps than the look before it
  ends the wish is named again as the engine's way.
- A row that cannot be read at a reload keeps its last look only where the tables still have it for the room, and a
  start whose wish is refused leaves no end on a dark room.
- The rule is a table of what happens to the lamps' readings against the state of the room, and a test per cell.
  The walk takes the table's rows as steps and checks them in any order, together with what it did not check: that
  a start in a dark room makes the row's wish.
- Tables, calls and the store of 0.4.3 are taken unchanged. Release 0.4.4.

## Capabilities

### Modified Capabilities

- `room-lighting`: what times a room, what its end does while no lamp has a reading, what a reload keeps, and the
  table of the lamps' readings.

## Impact

- `custom_components/tyc_lightdesk/engine.py`, `README.md`, `tests/test_follow.py`, `tests/test_holds.py`.
- A room that comes back lit after its lamps were away, and had no end before, has none: it stays lit until the next
  start, as any room lit by hand. Until 0.4.3 it was timed.
- A room whose end came while its lamps were away goes dark within the row's time after they are back, not the row's
  full time after it.
