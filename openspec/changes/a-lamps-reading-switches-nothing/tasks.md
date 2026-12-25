# Tasks

## 1. Tests

- [x] 1.1 The table of the lamps' readings against the room's state, one test per cell, with the lamps unavailable
      and unknown and in both orders.
- [x] 1.2 A test per fault of the review: a start in the turn of the room's off; a lamp that drops out just after
      the lamps came back, and lamps that drop out one after the other; a look the tables no longer have, and a
      start whose wish is refused.
- [x] 1.3 The walk: the table's rows as steps, a room that goes dark with a walk in the same turn, tables that come
      while the look cannot be read; the checks that a lamp's reading alone changes nothing and that a start in a
      dark room makes the wish.

## 2. The row

- [x] 2.1 `engine.py`: a lamp's report about its reading is no event; the end counts again while no lamp has a
      reading; a room without a reading is timed at a start; an off read when reported; the kept look and the
      refused start.
- [x] 2.2 The README.

## 3. Release

- [x] 3.1 The `tests` and `lint` jobs pass; release 0.4.4.
