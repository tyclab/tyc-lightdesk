# Proposal: a rule row's state stays whole, whatever happens and in whatever order

## Why

A second review of a home that uses the rule row found six faults in release 0.4.1. All are of one kind: a piece of
what the row keeps (its wish, the room's end, the lamps it remembered) outlived the moment it belonged to.

- One lamp without a reading kept an off from ending the row's wish: the wish remembered that lamp as lit and waited
  for it. A room switched off by hand was lit again once the hand's hold was over.
- A start of Home Assistant after the room's end had passed, with the lamps not yet back, kept the stored wish without
  an end. The lamps that came back dark were lit, and nothing switched them off.
- A time that could not be read after a start let the room's end switch the lamps off on someone.
- An end stayed on a dark room after the row's wish was gone (a start, a look that went, a reload), and switched off
  what a hand lit there later.
- A press of a control under `hands` while Home Assistant started was not seen, and the wish stayed.
- Lamps that read unknown, not unavailable, did not count as away, so a room that came back lit was not timed.

## What Changes

- The row's wish ends when a lamp is switched off and no lamp that has a reading is lit. The engine no longer
  remembers which lamps the wish saw lit; a lamp without a reading, unavailable or unknown, counts for nothing.
- The row's wish always has an end: a wish handed for a room that is not timed times it, and a wish of a row's source
  is refused while the row rests.
- A time that cannot be read is the one read last, and a minute where none was read: timing a room always sets an end.
- A dark room without the row's wish is timed no longer, read at every moment that can make it so: a lamp's off, the
  wish's end, a start of Home Assistant.
- At a start of Home Assistant a wish whose room's end passed while it was down ends where no lamp is lit, and a wish
  whose hand shows an event newer than the wish ends too.
- A row that comes with a reload times the room of the wish it takes.
- A test walks the row through its events in orders drawn from seeds and checks after each step that its state is
  whole.
- Tables, calls and the store of 0.4.1 are taken unchanged. Release 0.4.2.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: the requirements on the room's end, the off at the end, the row's wish and the reload; one added,
  on the row's state in any order of events.

## Impact

`engine.py`, the README, `tests/test_follow.py`, the test home `follow`.
