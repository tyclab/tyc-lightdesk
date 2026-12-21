# Proposal: a step by the caller's amount, and a room's group

## Why

A twist knob reports how far it was turned: a home's rule works a percent out of the twist's speed and dims or
brightens the room by that much, relative to what the lamps show. The engine could not carry that turn. Its `step`
sends each lamp an absolute level from a step row's fixed amount, and its `toggle` switches lamps by name. A home
that moves such a knob onto the engine would lose the turn's amount, and would send a room that its bridge holds as
one room (a Hue room, a light group) a call per lamp instead of one call to the room.

## What Changes

- A step may carry the caller's `amount`, a percent of full brightness from 1 to 100. It goes out as a relative
  step, `light.turn_on` with `brightness_step_pct` (negative on the way down), and Home Assistant works each level out
  from what the light shows. The step's row says which lamps a step up reaches; its amounts and floor do not apply.
  Everything else is a step's: rank, `regardless: [step]`, the `lit` check by default, the lit lamps on the way down,
  a pending level restore superseded on the lamps it reached, and an off the engine's own where the step leaves a
  lamp without brightness. A step without an amount is as before.
- A room's row may name its `group`, the light entity that holds its lamps. A toggle, or a step with an amount, to
  that room goes to the group in one call where it reaches the whole room and the group reports exactly the room's
  lamps; otherwise to the lamps by name as before. A toggle then goes out as Home Assistant's `light.toggle` of the
  group. The tables refuse a group that is a lamp or another room's group.
- Release `0.2.2`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: a step by the caller's amount, and a room's group for a toggle and such a step.

## Impact

Updates `custom_components/tyc_lightdesk/` (`engine.py`, `tables.py`, `__init__.py`, `services.yaml`,
`manifest.json`), `README.md` and `tests/` (the example home's library names its group `light.library`; the light
fakes answer `light.toggle` and a group's call as a bridge's room does) for release `0.2.2` on Home Assistant
2026.12.2. Tables without a `group` and commands without an `amount` behave as in `0.2.1`.
