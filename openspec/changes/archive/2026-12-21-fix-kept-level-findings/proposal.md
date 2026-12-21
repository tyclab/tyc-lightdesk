# Proposal: keep a board's level through a lit reboot and a hand beside a waiting send

## Why

The review of release `0.2.0` left three findings and two notes on kept levels and retries:

- M1: a board that reboots lit loses its kept level. Its light reports the boot level before its uptime sensor,
  polled on its own, reads the fall; the engine read that report as a hand's on the next turn of the loop.
- M3: a hand's level was dropped while any send to its lamp waited in the queue. The restore that followed wrote
  over the hand.
- N13: the master write before a winning look lit a dark board, as WLED does on a positive `bri` without an explicit
  off.
- N16: a first refusal armed no retry. The look waited for some other decision.
- M2: a home's own writes past the engine look like a hand's in shadow. Recorded, not changed (see `design.md`).

## What Changes

- On a lamp an uptime row watches, an outside level counts as a hand's at that sensor's next reading that does not
  fall, or after 60 seconds without one. A falling reading makes it the board's boot level, and the kept or pending
  level stays. No restore goes to the lamp while it waits.
- A report counts as the engine's only while an engine call to its lamp is on its way. A send that waits in the queue
  has sent nothing, so a hand's level meanwhile supersedes the pending restore.
- A master restore to a board that is dark writes the level with an explicit off. The look that wins lights the
  board, at that level.
- A first refusal arms a retry after 5 seconds and backs nothing off. The next decision may still try at once.
- Release `0.2.1`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: a board's kept master level, a pending level restore through a lit reboot and a hand beside a
  waiting send, and a first refusal's retry.

## Impact

Updates `custom_components/tyc_lightdesk/engine.py`, `manifest.json`, `README.md` and `tests/` for release `0.2.1` on
Home Assistant 2026.12.2. The tables do not change.
