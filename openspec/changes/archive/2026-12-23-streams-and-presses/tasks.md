# Tasks

## 1. No hand_off hold while a reservation darkens a lamp of the row

- [x] 1.1 The check starts no hold while a lamp of the row is won by a reservation that darkens it, for a report with a
      user too; verify: `tests/test_holds.py` `HandOffDarkenedTests`, the off of the last lit lamp during the show.
- [x] 1.2 The same off after the show starts the hold, and an off of a stream's own lamp under a reservation that
      darkens nothing stays a hand's; verify: `HandOffDarkenedTests`, the same off after the show, and
      `HandOffStreamTests`, a new arm over the same board.

- [x] 1.3 A darkened lamp that someone lit meanwhile gets no kept picture back, and one nobody touched does; verify:
      `HandOffDarkenedTests`, a person lights the darkened lamp and switches the room off, and `tests/test_streams.py`
      `PictureTests`, a person lights a darkened lamp meanwhile.

## 2. A kept picture of a lamp another stream held

- [x] 2.1 A winner at the reserve that is no wish is recorded as no winner; verify: `tests/test_streams.py`
      `PictureTests`, the two tests of a second stream on the stairs.

## 3. A part of a press's recall without a reachable lamp

- [x] 3.1 Such a part does not cost the press its hold where another part was sent; verify: `tests/test_holds.py`
      `TargetAwayTests`, a target that is away as a whole.
- [x] 3.2 No part sent, or a part refused, takes no hold; verify: the other tests of `TargetAwayTests`.

## 4. A press beside a stream

- [x] 4.1 A press its bridge carries out takes its hold where only lamps a running stream drives stayed silent; verify:
      `tests/test_holds.py` `WallBesideStreamTests`, the stream's lamp stays lit.
- [x] 4.2 No hold beside a lamp the show only darkens, beside a show that never answered, or where only the stream's
      lamp reports after the press; verify: the three tests of `WallBesideStreamTests` of those names.
- [x] 4.3 A stream's lamp that reported the row's state and is lit again does not count as turned; verify:
      `PressTests`, a press the engine carries out and a stream lights its lamp again.

## 5. A reservation's off that does not go out

- [x] 5.1 A refused or unanswered off is tried again by itself, with a look's waits and count, and a reservation that
      ends takes its failures with it; verify: `tests/test_faults.py` `DarkFaultTests`.
- [x] 5.2 No off is queued for a darkened lamp that is away; verify: `DarkFaultTests`, darkened lamps that are away.
- [x] 5.3 An off that fails after its stream ended leaves nothing to try again, and a change from outside does not end
      the retries; verify: `DarkFaultTests`, an off that fails after its stream ended, and a hand before the off's
      retry.

## 6. A stored picture without its state

- [x] 6.1 It is dropped when the store is read, with one line; verify: `tests/test_faults.py` `PictureFaultTests`, a
      stored picture that lost its state.

## 7. Release

- [x] 7.1 The README and the requirement say it.
- [x] 7.2 Run `ruff check .`, `ruff format --check .`, `openspec validate --all --strict` and the full offline suite on
      Home Assistant 2026.12.2 and 2026.12.3.
- [x] 7.3 Version `0.3.3` in `manifest.json` and `README.md`.
