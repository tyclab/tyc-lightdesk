# Tasks

## 1. A look that may not go again

- [x] 1.1 The cases as tests before the change: handed before, during and between the parts of a stream, over the end of
      a hold, a lamp's return, a reload and a restart; one that never went out; verify: `tests/test_streams.py`
      `OnceTests`.
- [x] 1.2 A look that goes out whole counts as sent for all its lamps; verify: the same.

## 2. Holds

- [x] 2.1 `lamps` and `held` of `hand_off`, `held` of a control row, and their checks; verify: `tests/test_tables.py`,
      `tests/test_holds.py` `HandOffPartTests` and `RowPartTests`.
- [x] 2.2 The off of a look's script, at once, later and in a fade; verify: `ScriptOffTests`.

- [x] 2.3 A silent lamp after an off the engine sent; verify: `tests/test_holds.py` `PressTests`.
- [x] 2.4 The picture of a stream after its wish ended; verify: `tests/test_streams.py` `OnceTests`.

## 3. What the engine says

- [x] 3.1 A wish's start; verify: `tests/test_record.py` `StartedTests`, with a store written by release `0.2.3`.
- [x] 3.2 The holder's `sources` and `holds`, within what the recorder stores; verify: `tests/test_record.py`
      `HolderTests`.

## 4. Release

- [x] 4.1 The README, `services.yaml` and the example home say what changed.
- [x] 4.2 Run `ruff check .`, `ruff format --check .`, `openspec validate --all --strict` and the full offline suite on
      Home Assistant 2026.12.2 and 2026.12.3.
- [x] 4.3 Version `0.3.0` in `manifest.json` and `README.md`.
