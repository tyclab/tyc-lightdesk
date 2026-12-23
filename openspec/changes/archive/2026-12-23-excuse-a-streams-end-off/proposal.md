# Proposal: the off of a stream's lamp right after the stream is no hand's

## Why

A bridge ends a stream by switching the stream's lamps off itself, a few seconds after the player lets go, with no
sender. In a room with a `hand_off` row that report reads as an off from outside. Up to release `0.3.0` it started no
hold where the engine had switched any other lamp of the room off in the last 10 seconds, which a show's end often
does. Release `0.3.1` reads those 10 seconds for the reporting lamp alone, so the bridge's own off held the room: after
a show in an otherwise dark room no rule lit it again.

## What Changes

- The end of a stream counts for the stream's lamps: an off report of one of them within 10 seconds of that end starts
  no `hand_off` hold.
- An off of a lamp the stream did not drive, and an off later than 10 seconds, start a hold as before.
- Release `0.3.2`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: which off after a stream's end keeps a `hand_off` hold from starting.

## Impact

Updates `custom_components/tyc_lightdesk/` (`engine.py`, `manifest.json`), `README.md` and `tests/test_holds.py` for
release `0.3.2` on Home Assistant 2026.12.2 and 2026.12.3. Tables, calls and the store of `0.3.1` are taken unchanged.
