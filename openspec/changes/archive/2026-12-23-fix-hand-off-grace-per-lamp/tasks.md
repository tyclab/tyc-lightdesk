# Tasks

## 1. The lamp that reports off last decides

- [x] 1.1 An off of the engine or of a rule is read on the reporting lamp; verify: `tests/test_holds.py`
      `HandOffLampTests`, the four tests of an off of one lamp before or after an app's off of the other.
- [x] 1.2 So is an off that waits in the queue; verify: `test_an_off_that_waits_for_one_lamp_while_an_app_switches_both_off`
      and `test_an_off_that_waits_for_the_lamp_that_goes_off_last`.
- [x] 1.3 So is an off the engine would send in shadow; verify: the two tests of `HandOffLampTests` in shadow.
- [x] 1.4 The README says which lamp decides.

## 2. Release

- [x] 2.1 Run `ruff check .`, `ruff format --check .`, `openspec validate --all --strict` and the full offline suite on
      Home Assistant 2026.12.2 and 2026.12.3.
- [x] 2.2 Version `0.3.1` in `manifest.json` and `README.md`.
