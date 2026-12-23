# room-lighting Specification Delta

## MODIFIED Requirements

### Requirement: A lamp that does not answer costs only itself

A lamp or board that is unavailable, raises or does not answer SHALL cost no other target its call, and a send that
a device refuses SHALL not count as sent. Repeated refusals or timeouts on the same target SHALL back off instead
of repeating on unrelated room decisions, and SHALL retry when the target changes or a new wish wins. A lamp that
comes back or reboots SHALL get the look that wins on it then, and no command a second time.

Met by: a home's rules; a person at home.

#### Scenario: A silent board and an off on another target

- **WHEN** the atelier's board does not answer, and an off for the stairs is wished in the same moment
- **THEN** the stairs' off goes out at once
- Proof: `tests/test_sending.py`.

#### Scenario: A refused send

- **WHEN** a board answers a send with a refusal, and on a second run keeps refusing across unrelated decisions
- **THEN** the sent record reads refused, one immediate retry is allowed, and further unrelated decisions do not
  hammer the board during backoff
- Proof: `tests/test_sending.py`.

#### Scenario: A lamp comes back in a lit room

- **WHEN** a stairs lamp comes back from unavailable while the stairs are lit
- **THEN** that lamp alone is sent the stairs' look
- Proof: `tests/test_sending.py`.

#### Scenario: A scene with a lamp away

- **WHEN** the library's shelf is unavailable and a rule wishes the library's bright scene
- **THEN** the scene goes out once, decisions for other rooms do not send it again, and it goes out again when the
  shelf comes back
- Proof: `tests/test_sending.py`.

#### Scenario: Darkened lamps that are away

- **WHEN** a show darkens the stairs while Home Assistant cannot reach them, and other decisions follow
- **THEN** no off waits in a queue for them, and they get the off when they come back
- Proof: `tests/test_faults.py`.

### Requirement: A reservation can give darkened lamps back

A reservation MAY ask that the lamps outside it that it darkens show again at its release what they showed before.
The engine SHALL keep that picture in its own store across scene reloads, and a re-arm from `keep: false` to
`keep: true` SHALL not take the earlier arm's darkness as that picture. The end of a wish whose look may not go again
SHALL leave the picture in place, as it leaves the lamps, unless something newer came for the lamp.

Met by: a person at home.

#### Scenario: An arm with the picture kept

- **WHEN** the show is armed with the picture kept while the stairs are lit, the scenes reload, and it is disarmed
- **THEN** the stairs go dark at the arm and show at the disarm what they showed before
- Proof: `tests/test_streams.py`.

#### Scenario: The wish of a look that may not go again ends during the stream

- **WHEN** a wish lit the library with a look that may not go again, a show over the shelf darkens the rest with its
  picture kept, the wish ends and then the show, also with a restart in between
- **THEN** the darkened lamps show again what they showed; after the end of a wish whose look may go again they stay
  dark, and so they do where a wish, a command or an off by hand came for them during the show, also if no wish had lit
  them
- Proof: `tests/test_streams.py`.

#### Scenario: A wish wins on a darkened lamp meanwhile

- **WHEN** the stairs are darkened with their picture kept and a rule wishes them lit before the disarm
- **THEN** the stairs get the rule's look at the disarm, not the picture
- Proof: `tests/test_streams.py`.

#### Scenario: A lamp a higher slot holds

- **WHEN** the alarm holds the stairs while a show that darkens them with their picture kept arms and stops
- **THEN** the stairs get nothing from the show, at the arm or at the disarm
- Proof: `tests/test_streams.py`.

#### Scenario: A scene and the pictures at the disarm

- **WHEN** the library's dusk scene wins on the library, and a show over the shelf that darkens the library with its
  picture kept stops
- **THEN** the scene goes out again for the shelf, and the pictures of the darkened lamps come after it
- Proof: `tests/test_streams.py`.

#### Scenario: A picture refused

- **WHEN** the stairs refuse their picture at the disarm
- **THEN** they get the look that wins on them, and do not stay dark
- Proof: `tests/test_streams.py`.

#### Scenario: A re-arm from unkept darkness to kept picture

- **WHEN** the show first darkens lit stairs without keeping their picture, then re-arms darkening the stairs with
  the picture kept, and stops while a rule wishes the stairs lit
- **THEN** the stairs get the rule's lit look and do not stay dark
- Proof: `tests/test_streams.py`.

#### Scenario: A lamp another stream held at the reserve

- **WHEN** a second player streams to the lit stairs, a show darkens them with their picture kept, the second player
  lets go and then the show ends
- **THEN** the stairs show again what they showed before the show; where the show ends while the second player still
  streams to them, they get nothing, also not when that player lets go later
- Proof: `tests/test_streams.py`.

#### Scenario: Someone lights a darkened lamp meanwhile

- **WHEN** a show darkens the lit stairs with their picture kept, an app lights the upper lamp and switches it off
  again, the show's own shelf reports on and off, and the show ends
- **THEN** the upper lamp gets nothing and stays as it was left, and the lower lamp gets its picture
- Proof: `tests/test_streams.py`.

### Requirement: A hand is a row of the control table

Each control SHALL have rows in the home's tables: the control and the kind of press, what it causes, on which
lamps, whether it takes a hold and what ends the hold. A hold SHALL start when the lamps' report confirms the
press; a silent lamp SHALL only delay it where the engine sent the row's look itself or a running stream drives the
lamp. A replayed press and the row a start of Home Assistant writes SHALL count as no press. A sensor SHALL never be a
hand.

Met by: a person at home.

#### Scenario: A short press that steps a scene

- **WHEN** the wall dimmer is pressed short and its bridge steps to the next scene
- **THEN** no off hold starts
- Proof: `tests/test_holds.py`.

#### Scenario: A press whose bridge lights dark stairs

- **WHEN** the stairs are dark, the wall dimmer's off row is pressed and its bridge lights them
- **THEN** no off hold starts
- Proof: `tests/test_holds.py`.

#### Scenario: A press the engine could not carry out

- **WHEN** the library is dark and the remote's off is refused by the lamps, or dropped by a higher slot
- **THEN** no hold starts
- Proof: `tests/test_holds.py`.

#### Scenario: A lamp that stays silent after an off the engine sent

- **WHEN** the remote switches the lit library off and the shelf goes on reporting on
- **THEN** the hold starts when the wait for the report is over, and the shelf gets its off again; if someone lights the
  ceiling or turns the shelf up meanwhile, or no lamp reports off, no hold starts
- Proof: `tests/test_holds.py`.

#### Scenario: A stream lights its lamp again after an off the engine sent

- **WHEN** a show streams to the shelf, the remote switches the library off, the shelf reports the off and its stream
  lights it again, and the reading lamp stays silent
- **THEN** the hold starts when the wait for the report is over
- Proof: `tests/test_holds.py`.

#### Scenario: A press at the wall beside a stream

- **WHEN** a show streams to the shelf, a control whose bridge switches the library and the stairs off is pressed, and
  the shelf goes on reporting on
- **THEN** the hold starts when the wait for the report is over and leaves the shelf to its stream; no hold starts
  where the ceiling, which is no stream's, stays lit too, where the lamp that stays lit is one the show only darkens,
  where the show's player never answered that its stream runs, or where no lamp but the shelf reports after the press
- Proof: `tests/test_holds.py`.

#### Scenario: A target that is away when the engine carries a press out

- **WHEN** a row switches the library and the stairs off, the engine carries its press out, and the stairs' network is
  away as a whole
- **THEN** the library goes off and the hold starts over both, and the stairs get its off when they come back lit; where
  both targets are away, or the stairs are and the library's bridge refuses the off, no hold starts
- Proof: `tests/test_holds.py`.

#### Scenario: Home Assistant starts

- **WHEN** Home Assistant starts and every button's event entity gets its first state
- **THEN** no press is taken and no hold starts
- Proof: `tests/test_holds.py`.

### Requirement: A change from outside is seen, not routed

A lamp changed by its bridge's own controls, an app, a stream or Home Assistant's lamp dialog SHALL keep its change.
The engine SHALL not send against it unless a wish's winner changes; it SHALL read it as a hand only where a row of
the control table or a room's `hand_off` row says so. An off of the engine or of a rule SHALL count for its own lamp
only: whether a `hand_off` hold starts SHALL be read from the lamp that reports off last.

Met by: a person at home; whoever writes a home's tables.

#### Scenario: An app dims a lamp a rule lit

- **WHEN** a rule's wish lit the library and an app dims the reading lamp
- **THEN** the engine sends nothing back to the reading lamp
- Proof: `tests/test_holds.py`.

#### Scenario: An app switches off a room with a hand_off row

- **WHEN** the stairs carry a `hand_off` row, a rule's wish lit them and an app switches their lamps off without a
  button event
- **THEN** the configured off hold starts and keeps a fresh motion wish dark until the stairs were clear for their
  time, while an automation-originated off or an off within 10 seconds of an engine, shadow or rule off of the same
  lamp starts no hold
- Proof: `tests/test_holds.py`.

#### Scenario: An app's off after a rule's off of another lamp

- **WHEN** the engine, for a rule's wish, or a rule by its own call switches the stairs' upper lamp off, and an app
  switches the lower lamp off right after it
- **THEN** the hold starts; so it does where the engine's off of the upper lamp still waits to go out and an app
  switches both lamps off, the lower one last, and in shadow, where the engine only would have sent that off
- Proof: `tests/test_holds.py`.

#### Scenario: A rule's off of the last lit lamp

- **WHEN** an app switches the stairs' lower lamp off, and the engine or a rule's own call then switches the upper
  lamp off
- **THEN** no hold starts; nor does one where the upper lamp reports off while the engine's off of it waits to go out,
  or in shadow after the engine would have sent it
- Proof: `tests/test_holds.py`.

#### Scenario: A bridge switches a stream's lamps off after the stream

- **WHEN** the atelier carries a `hand_off` row, a show over its board stops, and the board's bridge switches the board
  off right after it, with no sender
- **THEN** no hold starts, nor where the show moved to another lamp under a new arm; an app's off of the bench, which
  the show did not drive, starts one, and so does an off of the board later than 10 seconds after the show's end, or
  under a new arm that drives the board on
- Proof: `tests/test_holds.py`.

#### Scenario: The last lit lamp goes off while a show darkens another

- **WHEN** the library carries a `hand_off` row, a show over the shelf, which stays dark, darkens the reading lamp with
  its picture kept, and an app or a person in Home Assistant switches the lit ceiling off
- **THEN** no hold starts, and the show's end gives the reading lamp what it showed before; an app's off of the lit
  lamps after the show starts the hold; where an app lit the reading lamp during the show and switched it off with the
  ceiling, no hold starts either, and the show's end leaves the reading lamp dark
- Proof: `tests/test_holds.py`.

### Requirement: A refused look is tried again by itself

A look that is refused or gets no answer SHALL be tried again at the next decision or, without one, after 5 seconds, and
at most five times by itself. A look that may not go again SHALL count as sent when its last call gets no answer. A
change from outside or a command to one of its lamps SHALL end its retries. A reservation's off for the lamps it darkens
SHALL be tried again as often and as late; no change from outside SHALL end that.

Met by: whoever changes the engine; a person at home.

#### Scenario: A first refusal and nothing else to decide

- **WHEN** the atelier's board refuses its preset once and nothing else is decided
- **THEN** the preset goes out again by itself after 5 seconds
- Proof: `tests/test_sending.py`.

#### Scenario: A look that is always refused

- **WHEN** the library's bridge refuses its scene each time
- **THEN** the scene is sent six times and no more, until a lamp of the bridge comes back or another look went out to the
  library's lamps
- Proof: `tests/test_faults.py`.

#### Scenario: A hand before the retry

- **WHEN** the library's scene is refused and a hand sets the ceiling, or the reading lamp is toggled, before the retry
- **THEN** the scene is not sent again, also after a restart
- Proof: `tests/test_faults.py`.

#### Scenario: A look that may not go again gets no answer

- **WHEN** a look for the stairs that may not go again is answered too late
- **THEN** it is sent once, while a look whose first call of two got no answer goes out again
- Proof: `tests/test_faults.py`.

#### Scenario: A reservation's off that does not go out

- **WHEN** a show darkens the lit stairs, their network refuses the off or does not answer it, and nothing else is
  decided
- **THEN** the off goes out again by itself after 5 seconds, also where someone changed a stairs lamp meanwhile; refused
  each time, it is sent six times and no more until a stairs lamp comes back; a show that ended meanwhile sends none
  and leaves nothing to try again
- Proof: `tests/test_faults.py`.

### Requirement: An owed picture is stored and tried again

The picture a released stream owes a darkened lamp SHALL be stored until it went out. Where it is refused or the lamp is
unavailable, and no wish wins whose look may go again, it SHALL be tried again as a look is, and when the lamp comes back.
A stored picture without its state SHALL be dropped at a start and named in the log.

Met by: whoever changes the engine; a person at home.

#### Scenario: A picture that does not go out

- **WHEN** a stream that darkened the stairs ends and their pictures are refused, a stairs lamp is unavailable, or Home
  Assistant is killed first
- **THEN** each stairs lamp gets its picture later, and not over what a hand set meanwhile
- Proof: `tests/test_faults.py`.

#### Scenario: A stored picture without its state

- **WHEN** the store was damaged so that the picture a stairs lamp is owed has no state, and Home Assistant starts
- **THEN** that picture is dropped with one line in the log and no send is tried for it, and the other stairs lamp gets
  its picture
- Proof: `tests/test_faults.py`.
