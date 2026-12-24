# Proposal: a room that follows presence is a row of the tables

## Why

A home whose rooms light at a walk in and go dark after it writes the same rule per room: a wish with a condition that
reads the room's lamps, a timer and the room's controls, a second rule that keeps the timer going and sends the off,
and a third for a start of Home Assistant. The engine already keeps a hold's end by a presence sensor; a rule's wish
cannot use it, and the engine sends nothing when a wish ends.

## What Changes

- A room MAY name a `follow` row: the sensors that start it, its presence sensor, its look and its time as a name or a
  template, its off, and optionally the controls whose press hands the room back, a sensor that keeps a start from
  lighting it, and whether the look's coming is a start.
- The engine hands the row's wish at a start, keeps one stored end per room, recalls the row's off at that end, and
  ends the row's wish by an off, a hand, a look that is gone or the room's end.
- A room's `hand_off` MAY say `until_lit: true`: a lamp lit again ends every hold on its lamps.
- The holder names the row under `follow`.
- Tables without the new keys mean what they meant. Release 0.4.0.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: the rule row, the room's end, the off at the end, the ends of the row's wish, `until_lit`.

## Impact

`tables.py`, `engine.py`, the README, `tests/test_follow.py`, `tests/test_tables.py`, the test home `follow`.
