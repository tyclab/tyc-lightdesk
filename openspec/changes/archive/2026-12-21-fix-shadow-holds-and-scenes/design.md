# Design: master level restores, shadow observation, holds and scene calls

## Context

See `proposal.md` for motivation. In Home Assistant 2026.12.2 (`components/wled/light.py` L303-313, L394-405),
single-segment `WLEDSegmentLight` reports `int(seg[0].bri * state.bri / 255)` when lit and `None` when off, and
`light.turn_on(brightness=n)` sends `wled.segment(brightness=255)` before `wled.master(on=True, brightness=n)`,
clobbering segment trim and waking dark boards. WLED 16.0.1 (`json.cpp` L378-389, L648-649) reports master `bri`
(`briLast` when off) in `coordinator.data.state.brightness`, and treats positive `bri` without `on: false` as
turning the device on.

## Goals / Non-Goals

**Goals:**
- Exact per-board WLED master capture and deferred restoration through the target queue and shadow recorder.
- Non-destructive Hue static scene recalls (`dynamic: false`), missing/unreachable look checks across `actions`,
  room-level `hand_off` hold fallback, exposed hold expiry, shadow `observed_call` capture and bounded retry
  backoff.

**Non-Goals:**
- Resolving rooms from Home Assistant's area registry (tables stay explicit lamp lists).
- Polling WLED over HTTP outside Home Assistant's coordinator.

## Decisions

### 1. Direct WLED master capture and `wled.master` queue call

- **Choice:** Resolve a WLED entity's coordinator via `entity_registry` (`entry.platform == "wled"`) and its
  config entry's `runtime_data`. Read `int(coordinator.data.state.brightness)` (1..255, lit or dark) once per
  reachable board before a `keep_level` wish's first write, carrying an existing un-restored `PendingLevel` or
  renewed wish's `kept` value rather than re-reading an already-overridden level. Restore via a synthetic queue
  call `("wled", "master", payload, {"entity_id": [lamp]})` handled in `send._async_call` by
  `coordinator.wled.master(...)`, with `payload = {"on": False, "bri": level}` for an off target and
  `{"bri": level}` for a lit target. Fall back to `state.attributes["brightness"]` and `light.turn_on` where no
  WLED coordinator is loaded.
- **Alternatives considered:** Calling `light.turn_on(brightness=n)` (rejected: overwrites `seg[0].bri` to 255 and
  lights dark boards) or `rest_command` per home (rejected: pushes engine state into per-home YAML).

### 2. Persisted `PendingLevel` debt per lamp and causal ordering

- **Choice:** Persist `levels` in `tyc_lightdesk.wishes` storage as per-lamp `PendingLevel` records (`level`,
  `live`, `shadow_done`), independent of a single `after` wish id, alongside `expected_brightness` per lamp.
  Track `last_wish_sent` separately from `shown` so `_darken` (streams) and `_back` (offline/reboot) never discard
  `wish.kept` before a `keep_level` wish ends. Wait while `winner` is `None` or a `Reservation`. Cancel a kept or
  pending level when a winning look (`values` on, or `actions` setting `brightness`/`brightness_pct` or top-level
  JSON `bri`), a `step` command or an outside hand brightness change (during or after the wish) sets an explicit
  level. On WLED boards, execute a lit restore immediately before the winning look under the board's held turn (and
  an off restore with `on: False` right after an off look), keeping the debt due on `REFUSED` or `NO_ANSWER`. On
  non-WLED lamps, send a pending restore only while the lamp is `on`. In shadow, record the `SHADOW` entry once
  without calling `coordinator.wled` and without consuming a `live` debt.
- **Alternatives considered:** Tying `LevelSend` to one `after` wish id in memory (rejected: loses restores across
  restarts and winner renewals while a board is offline).

### 3. Static Hue scenes and `actions` look entity checks

- **Choice:** In `send.calls_for`, check `if look.dynamic is not None:` on a Hue scene (falling back to
  `scene.turn_on` for non-Hue scenes) and send `hue.activate_scene` with `{"dynamic": look.dynamic, **timing}`;
  keep `scene.turn_on` when `dynamic` is `None`. Extract static `scene.*` and `select.*` entity ids from `actions`
  looks so `gone()`, `_watch()` and `why_waiting()` treat missing or `unavailable` scene/select targets
  identically across `scene`, `preset` and `actions` looks.
- **Alternatives considered:** Requiring `actions` looks for `dynamic: false` (rejected: loses native scene syntax).

### 4. Room `hand_off` fallback, exposed hold expiry and shadow `observed_call`

- **Choice:** Allow optional `hand_off: {slot, source, look, presence, clear}` on `rooms.<room>` (checked that
  `look` is off `values` and `(slot, source, room)` is a valid wish). When a lit lamp transitions `on -> off`
  without an automation parent context (`user_id` unset and `parent_id` set) and all reachable lamps of the room
  read `off` without an active control press wait or an engine, shadow `would` or non-user rule off within 10 s,
  start the stored hold. Expose `look` and `until` (plus `presence` and `clear` when present) on winning wishes in
  `holder(room)`, and return `evicted`, `wishes` and optional `clear: true` from `tyc_lightdesk.record`. For
  shadow rooms, listen to `EVENT_CALL_SERVICE` (excluding contexts created by `send._async_call` and resolving
  light groups, `device_id` and registry `area_id`), deduplicate unchanged `(state, brightness)` reports, and
  raise `RECORD` to 2000.

### 5. Bounded refusal backoff, stream re-arm guard, signal restore and resilience

- **Choice:** Allow one immediate retry after a `REFUSED` or `NO_ANSWER` send (preserving single-glitch recovery),
  then apply exponential backoff (5 s to 60 s, scheduled via `async_call_later` and cleared on entity/lamp/uptime
  change or a new winning wish). In `async_reserve`, skip capturing `picture` when `self.shown.get(lamp) ==
  reservation.id` (carried over from an unkept `old` arm). In `_signal`, track lamps currently flashed and send
  best-effort restore to `flashed & set(self._below(command, lamps))` on early stop. Catch corrupt store loads in
  `async_setup`, assign `_attr_unique_id` on `RoomEntity` (removing the registry entry when a room leaves the
  tables), and update/delete the `tables_refused` repair issue on `tyc_lightdesk.reload`.

## Risks / Trade-offs

- [Stale HA state after async WLED preset/off calls] → Determine power intent from the winning look (`off` vs lit)
  rather than waiting on `hass.states` to flip before sending `wled.master`.
- [False outside brightness or `hand_off` detection on engine sends or reconnects] → Exclude `unavailable`/
  `unknown`/`restored` transitions and stamp engine off sends and engine brightnesses per lamp.
- [Holder attributes exceeding 16 KB recorder cap in large rooms] → Keep existing 8 KB progressive compaction in
  `holder_attributes`; full `holder` and `wishes` stay available via `tyc_lightdesk.record`.
