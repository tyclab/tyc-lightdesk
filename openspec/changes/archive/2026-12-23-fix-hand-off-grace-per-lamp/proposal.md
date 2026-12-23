# Proposal: an off of the engine or of a rule counts for its own lamp

## Why

A room's `hand_off` row starts a hold when its lamps go off from outside. An off of the engine or of a rule starts none,
for 10 seconds. Release `0.3.0` read those 10 seconds for the whole room: one lamp's off by a rule made every other
lamp's off in that time the rule's too. A rule switched one lamp off, a person switched the others off in an app right
after it, and no hold started. The next rule lit the room again.

## What Changes

- An off of the engine or of a rule counts for the lamp it switched. Whether a hold starts is read from the lamp whose
  report leaves the row's lamps dark.
- So it is for an off of the engine that still waits to go out, and for one the engine would have sent in shadow.
- Release `0.3.1`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: which off of the engine or of a rule keeps a `hand_off` hold from starting.

## Impact

Updates `custom_components/tyc_lightdesk/` (`engine.py`, `manifest.json`), `README.md` and `tests/test_holds.py` for
release `0.3.1` on Home Assistant 2026.12.2 and 2026.12.3. Tables, calls and the store of `0.3.0` are taken unchanged.
