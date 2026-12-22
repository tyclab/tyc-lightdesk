# Tasks

## 1. What a call leaves

- [x] 1.1 The kept level taken and stored before the first call; verify: `tests/test_faults.py` `KeptLevelTests`.
- [x] 1.2 Bounded retries, a late look that may not go again, and a change from outside or a command before the retry;
      verify: `RetryTests`.
- [x] 1.3 No look counts as shown after a refusal or no answer; verify: `test_a_late_look_over_an_ended_wish`.
- [x] 1.4 The boot level in either order; verify: `RebootOrderTests`.
- [x] 1.5 The pictures stored and tried again; verify: `PictureFaultTests`.

## 2. What waits

- [x] 2.1 All targets or none, and commands for a lamp in their order; verify: `TurnTests`.
- [x] 2.2 A command's default limit of 30 seconds; verify: `test_a_command_waits_longer_than_two_silent_calls`.

## 3. Tests

- [x] 3.1 A level reported during an engine call; verify: `test_a_report_while_the_engines_call_is_on_its_way`.
- [x] 3.2 `test_two_ends_that_pass_while_home_assistant_starts` sets the clock in place of waiting 0.3 seconds, within
      which a loaded machine did not finish the setup.

## 4. Release

- [x] 4.1 The README and `services.yaml` say what changed.
- [x] 4.2 Run `ruff check .`, `ruff format --check .`, `openspec validate --all --strict` and the full offline suite on
      Home Assistant 2026.12.2 and 2026.12.3.
- [x] 4.3 Version `0.2.3` in `manifest.json` and `README.md`.
