# Proposal: a hold on a part of the lamps, and who holds a room since when

## Why

A home whose rules leave the end of a hand's hold to the engine needs five things release `0.2.3` does not give:

- A room with accent lamps is switched off while the accents stay lit. The room's `hand_off` waits for every lamp of
  the room, so an app's off takes no hold. And a hold covers all lamps of its row, also those a rule may light again,
  such as the lamps of a way through the dark room.
- A rule cannot ask how old a hold is. The time stands in the wish's id, made by the machine's clock, not by Home
  Assistant's.
- A rule cannot read who lit the room once the room has too many lamps to list, nor act at the moment a hold begins.
- An off that a look's script sends takes a hold in a room with `hand_off`, as if a person had switched the room off.
- A look that may not go again and goes out whole beside a stream goes out a second time when the stream ends, over
  what a person set meanwhile.

## What Changes

- `hand_off` takes `lamps`, the lamps whose off starts the hold, and `held`, the part of them it covers. A control row
  takes `held` too. Tables without the keys mean what they meant.
- The action `record` gives each wish its `started`. It is read from the id, so wishes stored by an earlier release
  have it; the id is made from Home Assistant's clock.
- The holder always names `sources`, each with the number of its lamps and its looks, and `holds`, each with its
  source, its start and its end. **Changed form:** `sources` stood only where the lamps were too many to list, as a
  number per source, with `none` for the free lamps.
- A `light.turn_off` of a script that a look called counts as the engine's own, whenever it comes; for an off with a
  transition, the time in which its report is the engine's counts from the end of the transition.
- A look that may not go again and went out whole counts as sent for all its lamps, those of a stream included.
- **Visible change:** where a wish kept a lamp's level over such a look that sets no level of its own, the lamp gets it
  back at once after the hand or the show, not with the next look.
- Release `0.3.0`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: what a hold covers and what starts it, a wish's start, what the holder names, whose off a script's
  off is, and how often a look that may not go again is sent.

## Impact

Updates `custom_components/tyc_lightdesk/` (`tables.py`, `wishes.py`, `engine.py`, `sensor.py`, `services.yaml`,
`manifest.json`), `README.md`, `tests/` and the example home, whose control table gains a row with `held`. The store's
form does not change: the store of `0.2.3` is read, and `0.2.3` reads the store of this release.
