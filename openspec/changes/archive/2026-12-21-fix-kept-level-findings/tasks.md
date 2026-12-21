# Tasks

## 1. Kept levels and retries

- [x] 1.1 M1: on a lamp an uptime row watches, an outside level waits for that sensor's next reading or 60 s;
      no restore goes out meanwhile; verify: `tests/test_wled_levels.py` `RebootAndHandTests` (reboot lit with an
      active wish and with a pending restore, a hand confirmed by a reading, a silent sensor) fails before and
      passes after.
- [x] 1.2 M3: only a call on its way to a lamp explains its report; verify: `RebootAndHandTests` hand while a send
      waits in the queue fails before and passes after.
- [x] 1.3 N13: a master restore to a dark board carries an explicit off; verify: `RebootAndHandTests` dark board
      fails before and passes after.
- [x] 1.4 N16: a first refusal arms a retry after `RETRY_BASE`; verify: `tests/test_sending.py`
      `test_a_first_refusal_is_tried_again_without_another_decision` fails before and passes after.
- [x] 1.5 Record M2, N14, N15, N17 and the `0.1.0` store in `design.md`, unchanged, with the reason.

## 2. Release

- [x] 2.1 Version `0.2.1` in `manifest.json` and `README.md`; the README describes the new behaviour.
- [x] 2.2 Run `ruff check .`, `ruff format --check .`, `openspec validate --all --strict` and the full offline
      Home Assistant 2026.12.2 suite.
