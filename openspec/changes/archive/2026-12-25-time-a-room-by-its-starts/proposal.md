# Proposal: a room is timed by its starts, and what a review of a home found in the rule row

## Why

Release 0.4.0 gave a room an end whenever one of its row's sensors changed, and none while someone was read. A review
of a home that moved two rooms onto the row found that this differs from the timer rules it replaced, and found faults
of the row itself:

- A home that reloads its templates takes the entity the look's template reads through unavailable. The row read that
  as a look that is none: its wish ended, its end went, and the sensors' return gave a room lit by hand an end.
- Home Assistant started with a look that is none kept a stored wish, and lit the room when its lamps came back.
- `unless` kept a start from lighting a room, not from timing it: a walk through a room a show had lit switched it off.
- A reload of the tables left the wish of a row that went, and did not read the rows that stayed.
- A presence that read unknown counted as nobody.
- One lit lamp that dropped out, or a dark lamp that reported first after a reconnect, ended the row's wish.
- A signal's blink ended a hold whose `hand_off` says `until_lit`.
- A sensor that lost its reading for a moment counted a room's whole time anew, a look that went none took the end of
  a room that stayed lit, and any sensor's change timed a room lit by hand.
- A template under `off` passed the tables' check and was never rendered.

## What Changes

- **A room is timed** by a start, by a start of Home Assistant that finds it lit, and by lamps that come back lit after
  none could be reached. Only a timed room has an end. **Changed from 0.4.0:** a sensor's change no longer gives a room
  lit by hand an end, and a room that reads someone keeps its end.
- **Edges count the time anew**, not readings that come or go. **At the end** the presence is read: on, unavailable,
  unknown or no entity, and the time counts again; off, and the room goes dark.
- **A look that cannot be read changes nothing.** A look that reads none ends the wish and leaves a running end.
- `unless`, a look that is none and a higher slot keep a start from timing too.
- The row's wish ends when the lamps it saw lit are switched off, not when one cannot be reached or comes back dark.
- A start of Home Assistant and a reload of the tables read each row again.
- No signal's blink ends a hold. `off` is a look's name; a template there is refused.
- Tables, calls and the store of 0.4.0 are taken unchanged. Release 0.4.1.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: the five requirements on a room's rule row and `until_lit`; two added, on a look that cannot be
  read and on a reload.

## Impact

`engine.py`, `tables.py`, the README, `tests/test_follow.py`, `tests/test_tables.py`, the test home `follow`.
