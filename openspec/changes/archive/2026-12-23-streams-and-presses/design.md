# Design: six faults where a stream or a press meets a hold

## Context

A `hand_off` hold starts when the last lit lamp of a row reports off from outside. A press takes its hold when the
row's lamps confirm it within 5 seconds. A reservation holds a stream's lamps, darkens others and may keep their
picture. Releases `0.3.1` and `0.3.2` made the `hand_off` check read the lamp that reports off last. That took away an
accident that had covered two of the faults below: on `0.3.0` an off of the engine for any lamp of the room kept a hold
from starting, and a bridge's own off at a stream's end was read as a hand's and gave a press at the wall its hold late.

The findings came from a review of 2026-12-23 of the engine and of the home that uses it. Each was read against the
code and run as a probe on `0.3.0` and `0.3.2` before it was built. Every code path below except the `hand_off` check is
the same in both releases.

## Decisions

### 1. No hand switched a row off while a reservation darkens a lamp of it

- **Choice:** the `hand_off` check starts no hold while a lamp of the row that Home Assistant can reach is won by a
  reservation that darkens it. It holds for a report with a user too.
- **Why:** the engine switched that lamp off itself, for the stream, and owes it its picture. To read it as proof of a
  hand is wrong. The hold that started was a wish for the darkened lamps too, so their pictures no longer came back,
  and nothing in the home ended the hold at the show's end.
- **Why with a user:** the 10 seconds of an own off never applied to a user's report. A toggle on a dashboard carries
  a user, and it met the same dark row.
- **What it changes on purpose:** an off in an app or in Home Assistant holds nothing while a reservation darkens a
  lamp of the row, whatever was switched off. An off at a control, or on a card that asks a row, still takes its row's
  hold: a press does not go through this check.
- **Alternative considered:** let the hold start and give the pictures back at the stream's end all the same.
  Rejected: the engine cannot tell this hold from one a control took, which must keep the pictures away.
- **Alternative considered:** a rule of the home that releases such a hold. Rejected: the hold's start has already
  marked the pictures as not to be given back.
- **Alternative considered:** no lamp a reservation holds counts at all, streamed or darkened. Rejected for now: it
  turns over what `0.3.2` decided, that an off of a stream's own lamp under a running stream is a hand's, and it would
  start holds during a stream whose lamps go on reporting on.

### 2. A winner at the reserve that is no wish is no winner

- **Choice:** where a reservation keeps a lamp's picture and another stream's reservation wins on that lamp then, the
  picture records no winner, and counts as one made while nothing won.
- **Why:** a picture comes back where the wish that won at the reserve wins again, or where nothing wins and nothing
  came for the lamp since. Another stream's reservation fitted neither: it is no wish that could win again, and the
  picture did not count as made while nothing won. The description of the release already said "if no wish won at the
  reserve".
- **While the other stream still holds the lamp at the release:** no picture. The lamp is that stream's.
- **A reservation stored by `0.3.2`** keeps what it recorded: no picture, as before.

### 3. A part without a reachable lamp is left out of a press

- **Choice:** a part of a press's recall that is dropped only because Home Assistant can reach none of its lamps
  answers neither sent nor failed. The hold waits for the report where no part failed and at least one part was sent.
- **Why:** the wait for the report already leaves unreachable lamps out. The two disagreed: with one target away as a
  whole the reachable lamps went off, confirmed the press, and the press still took no hold. With one lamp of each
  target away it held.
- **The hold covers the lamps that are away too.** When they come back lit they get the hold's look, as any lamp that
  comes back gets its winner's.
- **Unchanged:** a refusal, a higher slot, a look that is gone, an expired command and a recall of which no part went
  out take no hold.
- **Alternative considered:** drop the rule that every part must be sent. Rejected: a refused off would hold a lit
  room.

### 4. A lamp a running stream drives may stay silent after a bridge's press too

- **Choice:** at the end of the wait a press its bridge carried out takes its hold where every reachable lamp that
  does not show the row's state is one a running stream drives, a lamp that shows the row's state reported after the
  press, and none was turned to something else. And the wait no longer counts such a lamp as turned where it showed
  the row's state and shows it no more.
- **A lamp a running stream drives:** a reservation wins on it, the player answered that the stream runs, and the lamp
  is of the reservation's own address. Not a lamp the reservation only darkens, and not a lamp of a reservation that
  was never answered or whose answer is unknown. It is the reading the engine already has for a look that passes
  beside a stream.
- **Why:** a stream's lamp goes on showing its stream whoever carried the press out, and only a recall the engine sent
  let a silent lamp pass.
- **A report counts where its lamp shows the row's state itself.** A frame of the stream's lamp after the press says
  nothing of lamps that were dark before it.
- **A lamp that is no stream's and stays silent** still costs a bridge's press its hold.
- **The hold leaves the stream's lamp to its stream** unless the row's source may write the look over a stream.
- **Unchanged:** a lamp that turns to something else than the row's state during the wait is nobody's turn where any
  reservation wins on it, as in `0.3.2`. That check was not narrowed: a stream that runs before its player's answer
  would cost a press the engine sent its hold.
- **Alternative considered:** any lamp a reservation wins on may stay silent. Built first and rejected by the review:
  a press held beside a darkened lamp whose off was lost, beside a reservation that never ran, and where only the
  stream's lamp reported after the press.
- **Alternative considered:** rows that the engine carries out in place of the bridge. Rejected: the engine would
  send its own off beside the bridge's at every press, and a lost off of any lamp would then hold too.

### 5. A reservation's off is tried again as a look is

- **Choice:** an off for darkened lamps that is refused or gets no answer is noted under the reservation and its
  target, as a look's failure is under its wish: again at the next decision, otherwise by itself after 5 seconds,
  backing off, and after five retries not until a lamp of the target comes back, another look went out to its lamps or
  the tables are reloaded. A reservation that ends takes its failures with it. A darkened lamp Home Assistant cannot
  reach is not due, and gets the off when it comes back.
- **Why:** the off went out again only when something else was decided, and then at every decision without a pause.
  For a lamp that was away an empty send was queued at every decision.
- **Alternative considered:** a retry by itself without the back-off. Rejected: a bridge that refuses would be called
  at every decision, as before.

### 6. A stored picture is read only with its state

- **Choice:** when the store is read, a picture of a lamp of the tables is taken only where it is a mapping whose
  state is on or off. Any other is left out, with one error line that names the lamp.
- **Why:** a picture without its state raised at its send. A send that fails decides again, and the picture, still
  owed, was queued again, without end: 989 failed sends in 0.3 seconds in the review's probe. The engine's own writes
  always set the state, so this needs a damaged or hand-edited store.

### 7. A darkened lamp that someone lit is theirs

- **Choice:** a lamp a reservation darkens that reports on from outside, with no call of the engine on its way, has
  its kept picture marked as a wish, a command or an off at a control marks it: the picture no longer comes back where
  nothing wins on the lamp at the release.
- **Why:** decision 1 took a hold away. A person who lit a darkened lamp and then switched it and the last lit lamp
  off got no hold, and the show's end lit that lamp again from its picture, over their off. On `0.3.2` the hold kept it
  dark.
- **What cannot mark it:** the stream's own lamps are no darkened lamps, so what their bridge reports at the stream's
  start or end marks nothing. A call of the engine that is on its way, a signal's blinking and a boot level do not
  count as from outside.
- **A darkened lamp nobody touched** gets its picture as before.

## Risks

- A person who switches every lit lamp off in an app during a show that darkens lamps of the row gets no hold: a rule
  may light the room again after the show. A control, a card that asks a row or a spoken off that goes through a row
  holds.
- A reservation that nobody releases keeps the `hand_off` of the rows it darkens from starting for as long as it
  stands.
- A kept picture of a lamp another stream still holds at the release is dropped, and the lamp gets nothing when that
  stream ends later: it stays as that stream left it.
- A target that comes back hours after the press, while the hold still stands, has its lit lamps switched off then.
- After five retries a reservation's off is no longer sent at every decision. A bridge that refuses for longer leaves
  the darkened lamps lit until one of its lamps comes back, another look went out to them or the tables are reloaded.
- A darkened lamp that a person lights while its off waits for a retry goes dark at that retry. A look's retry ends at
  a change from outside; this one does not, because the lamp is dark for the stream.
- A hold's off that a stream's lamp ignored counts as shown. If the bridge gives that lamp back lit at the stream's
  end, nothing sends the off again.
- A press at the wall beside a stream whose player has not answered yet, or whose answer is unknown, takes no hold, as
  on `0.3.2`.
- Where the wish that won on a darkened lamp at the reserve wins again at the release, the lamp gets its picture back
  though someone lit it and switched it off meanwhile, as after a command. Without a hold nothing keeps a lamp dark
  under a wish that wins.
- A darkened lamp that reports on late, from a call made before the reserve, reads as lit by someone: where nothing
  wins at the release it stays dark.

## Recorded, not changed

The review named more. These were read and run, and left as they are:

- A lamp that gets brighter during a fade ends the fade's stamp of every lamp of the row. Already a recorded risk of
  the change that reads the 10 seconds per lamp. It needs an off with a transition.
- A look that goes out whole and may not go again ends what its lamps were owed, also for a lamp its call never
  reached. Intended, and a scenario of the requirement.
- A press whose lamps report before the control's event: only the `hand_off` row can hold then, and not within 10
  seconds of an own off of the reporting lamp. Whether a bridge reports in that order is not measured.
- A press marks kept pictures as outdated before its lamps confirm it. Intended: something newer came for the lamps.
- The holder's state is cut at 255 characters, and its `lamps` attribute may be left out. Both need more lamps or
  sources than a room has.
- The pictures inside a stored reservation are not checked when the store is read. One without its state would reach
  the same send at the release. It needs a damaged store too.
- A bridge's own off that arrives before the answer that its stream stopped gets no stamp of the stream's end.
