# Tasks

## 1. Tables, scene calls and look checks

- [x] 1.1 Update `tables.py` with optional room `hand_off` validation and `send.py` with `dynamic: false`
      `hue.activate_scene`, `actions` `scene.*`/`select.*` checks in `gone()`/`look_entities()`, own-context
      tagging, and `wled.master` coordinator execution; verify table refusal and look tests pass.

## 2. WLED master level restoration and persisted pending levels

- [x] 2.1 Implement direct WLED coordinator master capture (lit and dark), persisted `PendingLevel` storage,
      `last_wish_sent` tracking across streams and returns, wait-for-winner/stream rules, explicit-level
      cancellation (values, action JSON `bri`, steps, outside hand brightness), causal pre-theme / explicit-off
      `wled.master` sends, and shadow recording without live consumption in `engine.py` and `wishes.py`; verify
      dedicated WLED client-boundary tests in `tests/test_wled_levels.py` pass.

## 3. Manual-off holds, holder metadata, shadow call capture and review fixes

- [x] 3.1 Implement room `hand_off` outside-off hold detection, `holder` `look`/`until`/`presence`/`clear` fields,
      `tyc_lightdesk.record` `clear`/`evicted`/`wishes`, shadow `EVENT_CALL_SERVICE` `observed_call` capture,
      report deduplication, 2000-entry ring buffer, `would` off detection, `why_waiting` unreachable look entities,
      bounded refusal backoff, stream `keep` re-arm guard, `_send_look_now` winner re-check, `_signal` stop
      restore, corrupt store handling, `RoomEntity` `unique_id` with clean removal, and `reload` repair-issue
      updates across `engine.py`, `__init__.py`, `sensor.py`, `services.yaml`, `translations/en.json` and
      `README.md`; verify unit and integration tests in `tests/` pass.

## 4. Verification

- [x] 4.1 Run `ruff check .`, `ruff format --check .`, `openspec validate --all --strict`, the full offline
      Home Assistant 2026.12.2 test suite, and a privacy grep confirming zero home-specific names.
