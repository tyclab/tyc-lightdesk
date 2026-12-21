# Proposal: fix master level restores, shadow observation, holds and scene calls

## Why

Rooms moving through shadow comparison and live cutover exposed gaps in v0.1.0: single-segment WLED boards lose
segment trim or stay at full brightness after a temporary override, static Hue scenes change call form or miss
deleted scenes inside action looks, outside manual offs without a button event start no hold, hold expiry is hidden
from rollback readers, shadow records miss outside service calls, and review of v0.1.0 found stream, retry and
signal edge cases.

## What Changes

- Capture and restore WLED master brightness directly through the WLED entry's coordinator (lit or dark, without
  resetting segment brightness or waking an off target), persist pending level restores across streams, restarts,
  refusals and winner changes, wait when no wish wins, and cancel when a newer explicit level wins.
- Recall a scene look with `hue.activate_scene` when `dynamic` is explicitly `true` or `false` (`scene.turn_on`
  when omitted), detect missing or unreachable scenes and selects inside `actions` looks, and report unreachable
  look entities in `waits`.
- Support an optional `hand_off` block on a room so lit lamps turning off outside the engine (and outside recent
  shadow `would` offs) start a stored clear hold.
- Expose each winning wish's `look`, `until`, `presence` and `clear` in `holder`, active wishes and `evicted` count
  plus optional `clear` in `tyc_lightdesk.record`, `observed_call` capture and report deduplication in shadow with
  a 2000-entry ring buffer, stable `unique_id` on room sensors, and repair-issue updates on `tyc_lightdesk.reload`.
- Fix stream `keep: false` to `keep: true` re-arm picture capture, bounded backoff on repeated send refusals,
  winner re-check before stamping `shown`, best-effort signal restore on early stop, and corrupt store recovery.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: direct WLED master level capture and persisted deferred restore, `dynamic: false` scene calls,
  missing/unreachable look entities in `actions` and `waits`, room `hand_off` holds, `holder` expiry fields, shadow
  `observed_call` recording, bounded retry backoff, stream re-arm picture guard and signal restore on stop.

## Impact

Updates `custom_components/tyc_lightdesk/`, `README.md` and `tests/` for release `0.2.0` on Home Assistant
2026.12.2, keeping all tables and tests home-agnostic.
