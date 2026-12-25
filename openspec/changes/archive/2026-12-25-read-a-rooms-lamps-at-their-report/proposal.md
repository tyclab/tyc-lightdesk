# Proposal: read a room's lamps at their report

## Why

A third review of a home that uses the rule row found three faults in release 0.4.2, and showed that a limit the
README named can be met on a real bridge.

- The engine remembered that no lamp of a room had a reading, to time the room when its lamps came back lit. With one
  lamp left behind the memory never ended: hours later a lamp lit by hand was timed and switched off, and a signal's
  blink timed a dark room and left its end behind.
- A reload that gave a row another source or slot dropped the wish and looked for the room to untime by the new row's
  source: the end stayed on a dark room.
- A look that lights other lamps than the look before it leaves every lamp off for a moment. One message of a bridge
  carries such reports together, and the engine read each as it came: the row's wish ended, and a `hand_off` hold was
  taken over a lit room.

## What Changes

- The engine no longer remembers a room as away. A room comes back lit when a lamp gets its reading back lit and
  every other lamp that has a reading got its own back within the last minute; of the lamps the engine keeps only
  those times. A lamp a hand lights, a signal's blink and one lamp that comes back beside lamps that kept their
  reading time nothing.
- An off is read once the reports of its turn are in, for the row's wish, the room's end and a `hand_off` hold.
- A reload reads every row's room for an end without a wish.
- The walk goes through two rooms, generates the events it lacked (a signal, a reload that changes a row, a bridge
  that is away and leaves a lamp behind, a late start with a lamp left behind, time and changes while Home Assistant is
  down, refused looks, two changes in one turn, a higher slot's wish), and checks what it lacked: a dark room by its
  readings, the row's look and hands, the end's bounds, and that every end and every call has its reason.
- Tables, calls and the store of 0.4.2 are taken unchanged. Release 0.4.3.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: the room's end, the row's wish, the reload, the walk; one added, on an off read after its turn.

## Impact

`engine.py`, the README, `tests/test_follow.py`, `tests/test_holds.py`, the test home `walk`.
