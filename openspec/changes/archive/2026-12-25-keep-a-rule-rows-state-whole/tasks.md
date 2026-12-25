# Tasks

## 1. Tests

- [x] 1.1 A test per reviewed fault in `tests/test_follow.py`; on release 0.4.1 ten of them fail.
- [x] 1.2 `WalkTests`: the row's events in orders drawn from seeds, the invariants after each step, a walk at the
      end; on release 0.4.1 it fails at seed 1, step 27 ("the row's wish has no end").

## 2. The row

- [x] 2.1 `engine.py`: the wish ended by the lamps' readings at an off; the wish always with an end; a dark room
      without the wish untimed at an off, at the wish's end and at a start; a time that cannot be read; the hands
      read at a start; unknown as no reading.
- [x] 2.2 The README.

## 3. Release

- [x] 3.1 The `tests` and `lint` jobs pass; release 0.4.2.
