# Tasks

## 1. A stream's end counts for its lamps

- [x] 1.1 A reservation that ends stamps the lamps its stream drove, and a `hand_off` reads the stamp on the reporting
      lamp; verify: `tests/test_holds.py` `HandOffStreamTests`, the bridge's own off of the board after its show.
- [x] 1.2 A lamp the stream did not drive, and an off later than 10 seconds, start the hold; verify: the two other
      tests of `HandOffStreamTests`.
- [x] 1.3 A new arm that leaves a lamp ends that lamp's stream, at the arm and at the answer that it runs; one over
      the same lamps ends none; verify: the two tests of a new arm in `HandOffStreamTests`.
- [x] 1.4 The README says it.

## 2. Release

- [x] 2.1 Run `ruff check .`, `ruff format --check .`, `openspec validate --all --strict` and the full offline suite on
      Home Assistant 2026.12.2 and 2026.12.3.
- [x] 2.2 Version `0.3.2` in `manifest.json` and `README.md`.
