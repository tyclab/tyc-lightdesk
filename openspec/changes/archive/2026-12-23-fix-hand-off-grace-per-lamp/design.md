# Design: an off of the engine or of a rule counts for its own lamp

## Context

The check runs when a lamp of a `hand_off` row reports off and every lamp of the row that Home Assistant can reach is
off. For a report without a user, three things keep the hold from starting: an off of the engine or of a rule no older
than 10 seconds, or a fade that has not ended; a values look for off that waits in the queue; an off the engine would
have sent in shadow. Each was looked up on every lamp of the row: the check was first written without the lamp that
had reported (`3f88656`), and kept that walk when it was handed the lamp (`d334a13`, both before release `0.2.0`).

## Decisions

### 1. The lamp that reports off last decides

- **Choice:** the three are looked up on the lamp whose report left the row's lamps dark, and on no other.
- **Why:** the hold is for the hand that made the room dark. An earlier off of another lamp says nothing about it.
- **The other way round:** a hand switches some lamps off, the engine or a rule the last lit one. No hold starts, as
  before.
- **An off of the engine for a whole room** still starts none: each lamp waits in the queue until its send is done,
  and is stamped before its call. Whichever lamp reports last has its own.
- **Alternative considered:** a hold unless every lamp went off by the engine or a rule. Rejected: a hand's off of one
  lamp before a rule's off of the others would hold a room the rule made dark.

### 2. The waiting off and the off in shadow follow

- **Choice:** both are read on the reporting lamp too.
- **Why:** a test for each showed the same fault. A rule's off of one lamp waited behind a silent call, or the engine
  would have sent it in shadow, and an app's off of the other lamp took no hold.

## Risks

- A lamp that reports off more than 10 seconds after its own off call, while a later off of another lamp of the room is
  newer, now starts a hold. Before, the newer off covered it. A fade counts from its end, and a call waits 10 seconds
  at most, so this needs a lamp that reports late by itself.
- An off that reaches a lamp it does not name, by a bridge's own doing, now starts a hold where another lamp of the room
  was named. Before, the named lamp covered it. The README already says which offs the engine does not know.
- One app's off of several lamps, while the engine's off of one of them is on its way: the order of the reports
  decides. Where the engine's lamp reports last, no hold starts, as before.
- A fade to off of a row's lamps, during which the engine lights one of them brighter and fades it off again: a lamp
  that gets brighter ends the fade's stamp of every lamp of the row, so another lamp's report at its fade's end has
  only its old call stamp and now starts a hold. Before, the first lamp's newer stamp covered it. Shown by a probe of
  the review on 2026-12-23. To end the stamp for the brighter lamp alone would break the scenario "A person lights
  the stairs during the fade"; it is left as it is.

## Recorded, not changed

- A control row's press takes no hold where a lamp of the row reports what the engine would have sent in shadow. That
  check still reads every lamp of the row. A press has no lamp that reports last in this sense; no test here shows a
  fault.
