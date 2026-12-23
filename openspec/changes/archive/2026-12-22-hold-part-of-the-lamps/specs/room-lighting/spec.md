# room-lighting Specification Delta

## ADDED Requirements

### Requirement: A part of a room can start its hold

A `hand_off` MAY name under `lamps` a part of its room: an off of these lamps SHALL start the hold once all of them
that Home Assistant can reach are off, whatever the room's other lamps show. Without the key it SHALL be the whole
room.

Met by: whoever writes a home's tables; a person at home.

#### Scenario: An off beside a lit accent

- **WHEN** the library's `hand_off` names the reading corner and holds the reading lamp, and an app switches the corner
  off while the ceiling stays lit
- **THEN** a hold covers the reading lamp, and a rule's look lights the ceiling and the shelf only
- Proof: `tests/test_holds.py`.

#### Scenario: The accent's own off

- **WHEN** the corner is dark, no hold stands, and an app switches the ceiling off
- **THEN** no hold starts
- Proof: `tests/test_holds.py`.

### Requirement: A hold covers the lamps its row names

A control row and a room's `hand_off` MAY name under `held` a part of their lamps: the hold SHALL cover that part,
while all of the row's lamps confirm it. Without the key it SHALL cover them all. Tables whose keys do not fit SHALL be
refused with the reason.

Met by: whoever writes a home's tables; a person at home.

#### Scenario: A press that holds a part

- **WHEN** a row switches the library and holds the reading corner, and its control is pressed or a card asks the press
- **THEN** all three lamps go off, the hold covers the corner, and a rule's look lights the ceiling only
- Proof: `tests/test_holds.py`.

#### Scenario: A second off while the hold stands

- **WHEN** the shelf is lit by an app and switched off again while the hold on the reading lamp stands
- **THEN** that hold goes on with its start
- Proof: `tests/test_holds.py`.

#### Scenario: Keys that do not fit

- **WHEN** the tables are reloaded with an unknown address, a lamp outside the room or outside the row's lamps, `held`
  on a row without a hold, or a part of a scene that goes out whole
- **THEN** each reload is refused with its reason
- Proof: `tests/test_tables.py`.

### Requirement: An off of a look's script is the engine's own

A `light.turn_off` that a script sends which a look called SHALL start no `hand_off` hold, at once or later, whatever
context the lamps report with, where it names the lamps, their group, their device or their area. It need not be known
where it names `entity_id: all`, a label or a floor, nor where the script toggles or sets a brightness of 0. A person's
own call of the same script SHALL count as a person's.

Met by: whoever writes a home's tables; a person at home.

#### Scenario: A script that switches the stairs off later

- **WHEN** a look starts a script that switches the stairs off at once, or after longer than an engine's off counts
- **THEN** no hold starts, and an app's off after that takes one
- Proof: `tests/test_holds.py`.

#### Scenario: A script that switches a bridge's room off

- **WHEN** a look's script switches off a bridge's room over the stairs, a light group of such rooms, or the lamps'
  area or devices
- **THEN** no hold starts
- Proof: `tests/test_holds.py`.

#### Scenario: An off that names no lamp

- **WHEN** a look's off for the lit lamps of the library names none, since none is lit, and an app then switches the
  stairs off
- **THEN** the stairs' hold starts
- Proof: `tests/test_holds.py`.

#### Scenario: A person starts the script

- **WHEN** a person starts the same script
- **THEN** the hold starts
- Proof: `tests/test_holds.py`.

### Requirement: A fade to off is the engine's until it ends

For an off of the engine or of a look's script with a transition, the lamps' report at its end SHALL start no `hand_off`
hold. The transition SHALL no longer count once one of the lamps whose off starts the hold comes on or gets brighter, or
its call is refused; it need not count where a script sends the off after 256 further calls of the engine. A rule's own
off SHALL count from its call, whatever its transition.

Met by: whoever writes a home's tables; a person at home.

#### Scenario: The stairs fade to off

- **WHEN** a look, or its script, fades the stairs to off, and they report off, or each lower level, until its end
- **THEN** no hold starts, and an app's off after that takes one
- Proof: `tests/test_holds.py`.

#### Scenario: A person lights the stairs during the fade

- **WHEN** a person lights the stairs or one of their lamps, or turns it up, while they fade, and switches them off
  before the fade would end
- **THEN** the hold starts
- Proof: `tests/test_holds.py`.

#### Scenario: Another lamp of the room gets brighter during the fade

- **WHEN** the library's corner, whose off starts the hold, fades to off, and the ceiling gets brighter meanwhile
- **THEN** no hold starts at the fade's end
- Proof: `tests/test_holds.py`.

#### Scenario: A fade that is refused

- **WHEN** the bridge refuses the fade, whether its call names the lamps, their area or their devices, the look's wish
  ends, and an app switches the stairs off before the fade would have ended
- **THEN** the hold starts
- Proof: `tests/test_holds.py`.

#### Scenario: A fade without an answer

- **WHEN** the fade's call gets no answer, and the stairs report off at its end
- **THEN** no hold starts
- Proof: `tests/test_holds.py`.

### Requirement: A look that may not go again goes out once

A look that may not go again and goes out whole SHALL go out once for its wish: not again at the end of a stream,
handed in before or during it, at the end of a hold, when a lamp comes back, after a reload or after a restart. One
that never went out SHALL go out once when it can.

Met by: a home's rules; a person at home.

#### Scenario: A scene handed during a film

- **WHEN** a rule wishes such a scene for the library while a stream runs on the shelf, and the stream stops
- **THEN** the scene went out at the hand-in and does not go out again
- Proof: `tests/test_streams.py`.

#### Scenario: A level that is owed beneath such a scene

- **WHEN** a hand that keeps the library's levels lets go while a stream runs on the shelf, a rule wishes such a scene,
  and the stream stops
- **THEN** the shelf gets its own level back, and the scene does not go out again
- Proof: `tests/test_streams.py`.

#### Scenario: A level raised over such a look

- **WHEN** such a look sets the library to a level of its own, and a hand that keeps the levels raises it and lets go
- **THEN** the look does not go out again, and each lamp gets the look's level back with the next look that sets none
- Proof: `tests/test_streams.py`.

#### Scenario: Such a look sets a newer level

- **WHEN** such a look with a level of its own goes out beside a stream on the shelf, which is owed an older level
- **THEN** the shelf gets no level at the stream's end
- Proof: `tests/test_streams.py`.

#### Scenario: A lamp switched off before its level comes back

- **WHEN** such a look went out, a hand that keeps the levels raises the library, a person switches the shelf off, the
  hand lets go, and the person lights the shelf again
- **THEN** the shelf keeps the level the person lights it at
- Proof: `tests/test_streams.py`.

#### Scenario: A scene a hand kept waiting

- **WHEN** a hand holds the reading lamp while a rule wishes such a scene, and lets go
- **THEN** the scene goes out then, and not again after the next hold
- Proof: `tests/test_streams.py`.

#### Scenario: A person's change after a refusal

- **WHEN** the bridge refuses such a scene beside a stream, a person sets the ceiling, and the stream stops
- **THEN** the scene is not sent over that change
- Proof: `tests/test_streams.py`.

### Requirement: A wish says when it started

The engine SHALL give each wish's start, by Home Assistant's clock, in its record. A wish SHALL keep its start over a
restart, and one stored by an earlier release SHALL have it too.

Met by: a home's rules.

#### Scenario: A hold from before the release

- **WHEN** the engine starts on a store that release `0.2.3` wrote with a hold on the stairs
- **THEN** the record and the stairs' holder give the time the hold began
- Proof: `tests/test_record.py`.

#### Scenario: A clock that is driven

- **WHEN** Home Assistant's clock is set to a time and a wish is handed in
- **THEN** the wish's start is that time
- Proof: `tests/test_record.py`.

### Requirement: The holder names its sources and its holds

A room's holder SHALL always name each source that wins on a lamp of the room, with its looks, and each hold on a lamp
of the room, with its source, its start and its end, also where the lamps are too many to list. It SHALL stay within
what Home Assistant's recorder stores.

Met by: a home's rules; a person at home.

#### Scenario: A hold under the away mode

- **WHEN** the away mode's wish wins on the stairs and the wall dimmer takes a hold there
- **THEN** the stairs' holder names the away mode as the one source and the hold under `holds`, until the hold ends
- Proof: `tests/test_record.py`.

#### Scenario: A held room of 38 lamps

- **WHEN** a hold covers 22 of a hall's 38 lamps, two scenes wait for them, and a third scene shows on the other lamps
- **THEN** the recorder stores the whole holder, with the winner of each lamp and the lamps each scene waits for
- Proof: `tests/test_record.py`.

#### Scenario: A hall of 400 lamps

- **WHEN** eighty sources each hold a part of a hall of 400 lamps and eighty wishes wait beneath them
- **THEN** the recorder stores the holder's attributes with every source, its looks and every hold
- Proof: `tests/test_record.py`.

## MODIFIED Requirements

### Requirement: A hand is a row of the control table

Each control SHALL have rows in the home's tables: the control and the kind of press, what it causes, on which
lamps, whether it takes a hold and what ends the hold. A hold SHALL start when the lamps' report confirms the
press; where the engine sent the row's look itself, a silent lamp SHALL only delay it. A replayed press and the row a
start of Home Assistant writes SHALL count as no press. A sensor SHALL never be a hand.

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

#### Scenario: Home Assistant starts

- **WHEN** Home Assistant starts and every button's event entity gets its first state
- **THEN** no press is taken and no hold starts
- Proof: `tests/test_holds.py`.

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
