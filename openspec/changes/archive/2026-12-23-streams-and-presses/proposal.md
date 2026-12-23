# Proposal: six faults where a stream or a press meets a hold

## Why

A review of 2026-12-23 read the engine against the home that uses it. Six of its findings are faults of the engine.
Each was read against the code and run as a probe before it was built.

- A show that darkens lamps and keeps their picture leaves its own lamps as they were, and a lamp that was dark goes on
  reporting off. An off of the last lit lamp then left every lamp of a `hand_off` row dark. The engine read a room
  switched off by hand and held it, and the show's end gave the darkened lamps nothing back.
- A show that darkened a lamp another stream held never gave that lamp its picture back.
- A press the engine carries out over two targets took no hold while one target was away as a whole.
- A press its bridge carries out took no hold beside a stream, and a stream that lit its lamp again after the off cost a
  press the engine sent its hold.
- A reservation's off that was refused went out again only when something else was decided, and an off for a lamp that
  was away was queued at every decision.
- A stored picture that lost its state failed at its send and was queued again without end.

## What Changes

- A `hand_off` hold does not start while a reservation darkens a lamp of the row, for an off by a person in Home
  Assistant too. A darkened lamp that someone lit meanwhile gets no kept picture back.
- A kept picture of a lamp that another stream held at the reserve comes back once nothing wins on the lamp.
- A part of a press's recall that reaches no lamp, because Home Assistant can reach none of its lamps, does not cost
  the press its hold.
- A press its bridge carries out takes its hold at the end of the wait where only lamps a running stream drives stayed
  silent. Such a lamp that reported the row's state and is lit again by its stream is nobody's turn.
- A reservation's off that did not go out is tried again as a look is. A darkened lamp that is away gets the off when
  it comes back.
- A stored picture without its state is dropped at a start, with a line in the log.
- Release `0.3.3`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `room-lighting`: when a `hand_off` hold starts beside a reservation, which kept picture comes back, when a press
  takes its hold, how a reservation's off is tried again, and which stored picture is read.

## Impact

Updates `custom_components/tyc_lightdesk/` (`engine.py`, `manifest.json`), `README.md`, `tests/test_holds.py`,
`tests/test_streams.py` and `tests/test_faults.py` for release `0.3.3` on Home Assistant 2026.12.2 and 2026.12.3.
Tables, calls and the store of `0.3.2` are taken unchanged.
