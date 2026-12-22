# Proposal: what a refused, late or lost answer leaves

## Why

A review of release `0.2.2` found that the engine is right while every call is answered in time, and wrong in places
where one is not. A level kept before an override was stored only after the override was answered, so a refusal, a late
answer or a kill made the override's own brightness the level to give back. A look that was refused or late was sent
again without end, over what a person set since, also where the look may not go again. A look over several targets held
the free ones while it waited for a silent one. A board that reboots lit lost its kept level where its uptime fell
before its light reported, which is the usual order. A command waited no longer than one silent call.

## What Changes

- The level before an override is stored before the override's first call.
- A look that did not go out is tried again at most five times. A look that may not go again counts as sent when its
  last call gets no answer. A change from outside, or a command, to one of its lamps ends the retries.
- After a look that was refused or got no answer, no look counts as shown on its lamps.
- A send to several targets takes all of them or none. Commands for the same lamp keep their order across queues.
- After a fall of the uptime, the next unexpected level the lamp reports is its boot level; so is the level a lamp comes
  back from unavailable with.
- A command waits 30 seconds unless it says otherwise, in place of 10.
- The pictures a released stream owes are stored until they went out, and are tried again where no look takes their
  place.
- Release `0.2.3`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: what follows a call that was refused, got no answer or was cut by a kill; the order and the turns of
  what waits.

## Impact

Updates `custom_components/tyc_lightdesk/` (`engine.py`, the default of `limit` in `__init__.py` and `services.yaml`,
`manifest.json`), `README.md` and `tests/` (`test_faults.py` is new) for release `0.2.3` on Home Assistant 2026.12.2 and
2026.12.3. Tables and calls of `0.2.2` are taken unchanged; the store of `0.2.2` is read, and gains `pictures`.
