# Tasks

## 1. Tests

- [x] 1.1 `tests/test_follow.py` rewritten for a timed room, with a test per reviewed fault, and a template as `off`
      among the mistakes of `tests/test_tables.py`; on release 0.4.0 17 of its 39 tests fail.

## 2. The row

- [x] 2.1 `engine.py`: the room timed by its starts, the presence read at the end, a look read only where its entities
      read, the wish ended by the lamps it saw lit, each row read again at a start and after a reload, no blink of a
      signal as a lamp lit again.
- [x] 2.2 `tables.py`: a template as `off` refused.
- [x] 2.3 The README.

## 3. Release

- [x] 3.1 The `tests` and `lint` jobs pass; release 0.4.1.
