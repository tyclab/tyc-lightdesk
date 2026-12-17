# room-lighting Specification

## Purpose

Who changes a room's lamps in a home that uses the engine. Inside Home Assistant every source hands the engine a
wish; the engine decides per lamp which wish wins, sends it and says what it did. What changes lamps from outside
is seen, not routed. The engine knows no home: rooms, lamps, slots, sources and looks are the home's tables. The
names below are the example home's, which the tests load: the rooms `library`, `atelier` and `stairs`, the slots
`alarm`, `away`, `stream`, `hand` and `rule`, highest first.

## Requirements

### Requirement: The engine knows no home

The engine SHALL hold no room, lamp, look, slot or source of any home: they stand in the home's tables. With the
same tables and the same events the engine SHALL decide the same.

Met by: whoever changes the engine.

#### Scenario: A second home with the slot order reversed

- **WHEN** the example home and a second home, whose slots stand in the reverse order, get the same two wishes on
  one lamp
- **THEN** each home shows the wish that its own order ranks first
- Proof: `tests/test_wishes.py`.

### Requirement: The engine installs from its repository alone

The engine SHALL install as a custom integration from this repository and SHALL be set up from
`configuration.yaml`, with no config flow. A home's rooms, slots, sources, looks and controls SHALL stand only in its
tables, in the one form the README documents.

Not confirmed.

Met by: whoever sets up a home.

#### Scenario: Set up from configuration.yaml

- **WHEN** Home Assistant starts with `tyc_lightdesk:` in its configuration
- **THEN** the engine sets up, and no config flow is offered
- Proof: `tests/test_setup.py`.

#### Scenario: An empty Home Assistant with the example home

- **WHEN** the engine of a release is copied into an empty Home Assistant and the example home's tables into its
  folder
- **THEN** the engine sets up with those tables
- Proof: live check at each release.

### Requirement: The tables are checked whole and reloaded by the engine's own action

The engine SHALL load its tables from one folder when it sets up, and again on its action `tyc_lightdesk.reload`,
without a restart. Tables that do not pass every check SHALL be refused whole, with every reason, and the last good
tables SHALL stay. After a reload the engine SHALL drop what is queued for targets that left, work every winner out
again and send only to a lamp whose winner changed.

Not confirmed.

Met by: whoever writes a home's tables; a home's rules.

#### Scenario: The example home loads

- **WHEN** the engine sets up with the example home's tables
- **THEN** its rooms, sets, slots, sources and looks are loaded
- Proof: `tests/test_tables.py`.

#### Scenario: The tables hold a mistake

- **WHEN** the tables are reloaded with a look whose lamps name no room, set or lamp of the tables
- **THEN** the reload is refused with the look's name and the reason, and the engine goes on with the tables from
  before
- Proof: `tests/test_tables.py`.

#### Scenario: A lamp leaves a set while a wish holds it

- **WHEN** the tables reload without one lamp of a set that a wish holds
- **THEN** nothing more is sent to that lamp for the wish, and the other lamps get no call
- Proof: `tests/test_wishes.py`.

### Requirement: A look is a scene, a preset, full values or action calls

A look SHALL name the lamps it changes and SHALL be one of: a scene; a board's preset; full values, which are on
with a brightness and one colour, or off; or a list of action calls whose data is worked out when it is sent. A
look of values MAY leave its lamps out; it then sets the lamps its wish names. A look SHALL say whether it can be
sent lamp by lamp and whether it may be sent again.

Met by: whoever writes a home's tables.

#### Scenario: Values that set less than a whole look

- **WHEN** a look's values are on with a brightness and no colour
- **THEN** the tables are refused, and the reason names the look
- Proof: `tests/test_tables.py`.

#### Scenario: Action calls worked out at send time

- **WHEN** a look of action calls whose data reads a level is sent twice, and the level changed in between
- **THEN** each send carries the level of its moment
- Proof: `tests/test_sending.py`.

### Requirement: A wish has five parts and an id

A wish SHALL name its slot, its look, an address of the tables, its end and its source. An address SHALL be a room
or a set of lamps of the tables, never a single lamp's entity; a set may hold one lamp. The engine SHALL answer
with an id that stays unique across restarts, and a release SHALL name that id. A wish the engine cannot take
SHALL be refused with the reason.

Met by: a home's rules.

#### Scenario: A wish for a single lamp

- **WHEN** a rule hands a wish whose address is a lamp's entity and no room or set of the tables
- **THEN** the engine refuses it and says why, and no lamp gets a call
- Proof: `tests/test_wishes.py`.

#### Scenario: The id after a restart

- **WHEN** a wish is handed, Home Assistant restarts, and the wish is released by its id
- **THEN** the release ends that wish and no other
- Proof: `tests/test_wishes.py`.

### Requirement: The winner is decided per lamp

On each lamp the engine SHALL show the highest live wish in the order of the home's slots. A slot SHALL hold one
wish per source, and inside a slot the newest SHALL win on a lamp. A wish that loses is suspended on that lamp and
shows again when the winner ends, if its own condition still holds. A background wish SHALL not replace a running
look of its own slot.

Met by: a home's rules.

#### Scenario: Two sources in one slot

- **WHEN** wish A, then wish B of another source take one lamp in one slot, and A is released
- **THEN** B shows; in a second run B is released first and A returns
- Proof: `tests/test_wishes.py`.

#### Scenario: A late release leaves the renewal

- **WHEN** wish A is renewed as B and A's release arrives afterwards
- **THEN** B holds
- Proof: `tests/test_wishes.py`.

#### Scenario: A hand's off runs out on empty stairs

- **WHEN** a hand's off ends on the stairs, which have been empty since
- **THEN** the stairs stay dark until someone walks in: the rule's old wish is not shown again
- Proof: `tests/test_wishes.py`.

#### Scenario: A background wish is renewed under a running look

- **WHEN** a background wish on the atelier is renewed while a wish of the same slot runs on its board
- **THEN** the board keeps its look and the background wish shows on the bench
- Proof: `tests/test_wishes.py`.

### Requirement: A lamp goes off only by a wish for off

When the last wish on a lamp ends, the engine SHALL send that lamp nothing. A lamp SHALL go off only because a
wish names off.

Met by: a home's rules.

#### Scenario: A wish ends and nothing holds the lamp

- **WHEN** the only wish on the atelier's bench ends
- **THEN** the bench gets no call
- Proof: `tests/test_wishes.py`.

### Requirement: A standing wish names a whole look; a command is sent once

A standing wish SHALL name a look that sets everything its lamps show. A step, a toggle, a button's recall or a
signal SHALL be a command: queued, checked when it leaves the queue, sent once if it still applies, dropped when
its time limit has passed, and never sent again. A command SHALL go ahead of the sends that wait on its target.
After a signal a lamp SHALL show its winner again.

Met by: a home's rules; a person at home.

#### Scenario: A step to a room that went off

- **WHEN** a brightness step for the library waits in the queue and the library goes off meanwhile
- **THEN** the step is dropped and the library stays off
- Proof: `tests/test_commands.py`.

#### Scenario: A press behind a beat

- **WHEN** a beat's sends to four lamps wait on the library's bridge and a toggle for the reading lamp is handed in
- **THEN** the toggle leaves within half a second
- Proof: `tests/test_sending.py`.

#### Scenario: A lamp is identified

- **WHEN** a signal is sent to a lamp of a lit room
- **THEN** the lamp blinks and then shows the room's look again, and no hold starts
- Proof: `tests/test_commands.py`.

### Requirement: A command keeps to its source's rank and has an id

A command SHALL act only on lamps where no wish of a slot above its source's wins, unless the home's tables name it
as one that acts regardless of rank. Each command SHALL have an id, and what became of it SHALL be named by that id.

Met by: a person at home; a home's rules.

#### Scenario: A wall dimmer's toggle beside the alarm

- **WHEN** the alarm holds the reading lamp red and the wall dimmer toggles the library
- **THEN** the library's other lamps switch, and the reading lamp stays red
- Proof: `tests/test_commands.py`.

### Requirement: A step and a kept level

A brightness step SHALL change what its lamps show by the amount its row names for each technology, and never to
off where its row says so. A wish MAY ask to keep the level: the engine SHALL store what the lamp showed and give
it back when that wish ends, also when it ends at a start or a reload, and only where that wish's look was the
last one sent.

Met by: a person at home; a home's rules.

#### Scenario: A step down that never goes off

- **WHEN** a step down of a quarter reaches the library with two lamps lit, one of them at the lowest level
- **THEN** both lit lamps step down, none goes off, and the dark lamp gets no call
- Proof: `tests/test_commands.py`.

#### Scenario: A kept level comes back

- **WHEN** a wish that keeps the level dims the atelier's board and then ends
- **THEN** the board gets the level it had before that wish
- Proof: `tests/test_commands.py`.

### Requirement: A look that is gone is said, not guessed

A wish whose look names a scene or a preset that Home Assistant no longer has SHALL send nothing for that look.
The engine SHALL say which look is missing, and the lamps SHALL keep what they show.

Not confirmed.

Met by: a person at home; a home's rules.

#### Scenario: A scene was deleted

- **WHEN** a rule wishes the library's dusk scene and that scene entity no longer exists
- **THEN** no call goes out for it, the library's holder names the missing scene, and other rooms' wishes go on
- Proof: `tests/test_sending.py`.

#### Scenario: A scene that comes back

- **WHEN** the library's dusk scene that a rule's wish waits for exists again
- **THEN** the scene goes out
- Proof: `tests/test_sending.py`.

### Requirement: A look that cannot be split waits for all its lamps

A look that cannot be sent lamp by lamp SHALL go out only when its wish wins on every lamp it changes; until then
it waits and the engine says for what. The one exception SHALL be lamps inside a running stream that the home's
tables name for it.

Not confirmed.

Met by: a home's rules.

#### Scenario: A room scene beside a lamp a hand holds

- **WHEN** a rule wishes the library's dusk scene while a hand holds the reading lamp
- **THEN** no recall goes out, and the library's holder says that the scene waits for the reading lamp
- Proof: `tests/test_wishes.py`.

#### Scenario: A room scene beside a running stream

- **WHEN** a stream that the tables name for its bridge's lamps runs on the library's shelf, and a rule wishes the
  library's dusk scene
- **THEN** the scene is recalled, also by a wall dimmer's recall, and the shelf stays the stream's; before the stream
  runs, the scene waits
- Proof: `tests/test_streams.py`.

### Requirement: A run checks before every send that its wish still wins

A run that sends more than once (a chase's beat, a loop over boards, a delayed write) SHALL check before each send
that its wish still wins on that lamp. A lamp that dropped out SHALL keep its place in the pattern.

Met by: a home's rules.

#### Scenario: A stream takes a lamp inside a beat

- **WHEN** the first send of a chase's beat over the show area hangs and a stream takes one of its lamps meanwhile
- **THEN** the remaining sends skip that lamp, and the other lamps keep their position and colour
- Proof: `tests/test_sending.py`.

### Requirement: A lamp that does not answer costs only itself

A lamp or board that is unavailable, raises or does not answer SHALL cost no other target its call, and a send that
a device refuses SHALL not count as sent. A lamp that comes back or reboots SHALL get the look that wins on it then,
and no command a second time.

Met by: a home's rules; a person at home.

#### Scenario: A silent board and an off on another target

- **WHEN** the atelier's board does not answer, and an off for the stairs is wished in the same moment
- **THEN** the stairs' off goes out at once
- Proof: `tests/test_sending.py`.

#### Scenario: A refused send

- **WHEN** a board answers a send with a refusal
- **THEN** the sent record reads refused, not sent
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

### Requirement: The engine says what it decided, what waits and what it sent

For each room the engine SHALL give the winner per lamp, what waits and why, and what it sent last with its time
and the answer. A recall that waits SHALL read as not sent. The engine SHALL keep this record itself, not only in
Home Assistant's traces.

Not confirmed.

Met by: a person at home; whoever writes a home's tables.

#### Scenario: The library during a stream

- **WHEN** a stream holds the show area and a rule wishes the library's dusk scene
- **THEN** the library's holder reads which lamps the stream has, which wish waits and for what
- Proof: `tests/test_record.py`.

### Requirement: A room's light state is one value

The engine SHALL give each room one value that reads the first of the room's light states, in the order the
tables give, that holds. A rule that decides a lamp SHALL be able to read this value instead of the modes it
derives from.

Met by: a home's rules.

#### Scenario: A rule reads one value

- **WHEN** the example home's modes are set in every combination
- **THEN** the library's light state reads the first state of its table that holds
- Proof: `tests/test_record.py`.

### Requirement: A stream owns its lamps by a handover

A stream's lamps SHALL be reserved before its first frame and SHALL come back only on a report that the stream
stopped, or at a start once its state was read; never after a time alone. A reservation SHALL belong to one
session and one arm. An answer without an armed state SHALL count as unknown. What may write over a stream SHALL
be a row of the home's tables.

Met by: a home's rules; a person at home.

#### Scenario: The player gives no answer

- **WHEN** an arm may have gone through and the show player stops answering
- **THEN** automatic sends to the reserved lamps wait and say why; the other lamps go on
- Proof: `tests/test_streams.py`.

#### Scenario: A disarm while an arm waits

- **WHEN** a disarm comes while an arm waits, and the arm's old acknowledgement arrives afterwards
- **THEN** nothing is released by the late answer
- Proof: `tests/test_streams.py`.

#### Scenario: A stream ends

- **WHEN** the stream over the show area stops
- **THEN** each of its lamps gets its winning wish of that moment once, and no saved picture is restored
- Proof: `tests/test_streams.py`.

#### Scenario: A new arm over another area

- **WHEN** the player arms again over another area before it answered for the arm before
- **THEN** the lamps of both areas stay reserved until an answer for the new arm says how it went
- Proof: `tests/test_streams.py`.

#### Scenario: A hand's off over a stream

- **WHEN** the tables let the library remote's off write over a stream and the remote switches the library off
- **THEN** the shelf goes off with the library, and a rule's look over the library leaves the shelf to the stream
- Proof: `tests/test_streams.py`, `tests/test_holds.py`.

### Requirement: A reservation can give darkened lamps back

A reservation MAY ask that the lamps outside it that it darkens show again at its release what they showed before.
The engine SHALL keep that picture in its own store, so that a reload of the scenes does not lose it.

Met by: a person at home.

#### Scenario: An arm with the picture kept

- **WHEN** the show is armed with the picture kept while the stairs are lit, the scenes reload, and it is disarmed
- **THEN** the stairs go dark at the arm and show at the disarm what they showed before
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

### Requirement: A hand is a row of the control table

Each control SHALL have rows in the home's tables: the control and the kind of press, what it causes, on which
lamps, whether it takes a hold and what ends the hold. A hold SHALL start when the lamps' report confirms the
press. A replayed press and the row a start of Home Assistant writes SHALL count as no press. A sensor SHALL never
be a hand.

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

#### Scenario: Home Assistant starts

- **WHEN** Home Assistant starts and every button's event entity gets its first state
- **THEN** no press is taken and no hold starts
- Proof: `tests/test_holds.py`.

### Requirement: A row's press can be asked from elsewhere

Each row of the control table SHALL say whether another control, such as a dashboard card, asks the same. Where it
does, both SHALL call the same command and take the same hold.

Met by: a person at home.

#### Scenario: The stairs' off from the wall and from a card

- **WHEN** the stairs are switched off by the wall dimmer, and in a second run by the card of that row
- **THEN** in both the stairs' lamps are off and the same hold runs
- Proof: `tests/test_holds.py`.

### Requirement: A hold has a stored end

A hold SHALL store its end as a time: none while its room still reads someone, and the room's time after it read
nobody. At a start a hold whose end passed SHALL be over, a hold whose room reads someone SHALL have no end, a hold
whose end is to come SHALL keep it while its room reads nobody, and a hold without an end SHALL go on until the room
was clear for the room's time.

Met by: a home's rules.

#### Scenario: A hold on stairs that stayed occupied

- **WHEN** the stairs were switched off by hand, someone stays on them, and Home Assistant restarts
- **THEN** the off holds after the start, until the stairs were clear for their time
- Proof: `tests/test_holds.py`.

#### Scenario: A hold ran out while Home Assistant was down

- **WHEN** a stairs hold's end passes while Home Assistant is down
- **THEN** after the start a walk lights the stairs at once
- Proof: `tests/test_holds.py`.

#### Scenario: Someone came onto the stairs while Home Assistant was down

- **WHEN** a stairs hold's end is to come at a start and the stairs read someone
- **THEN** the hold has no end while they read someone
- Proof: `tests/test_holds.py`.

### Requirement: A restart or a reload changes no lamp

A reload of Home Assistant's templates or scenes SHALL send nothing. A restart SHALL keep the wishes, the holds and
the reservations. A step, a toggle or a past beat SHALL never be sent again.

Met by: a home's rules.

#### Scenario: A restart in a lit evening

- **WHEN** Home Assistant restarts while rules' wishes light the library and the stairs
- **THEN** the same wishes win after the start and no lamp gets a call
- Proof: `tests/test_wishes.py`.

### Requirement: A room in shadow is computed, recorded and never sent

A room that the tables put in shadow SHALL be decided as usual; the engine SHALL record what it would send and,
beside it, what the room's lamps were sent by others, and SHALL send nothing to that room.

Met by: whoever writes a home's tables.

#### Scenario: The stairs in shadow

- **WHEN** the stairs are in shadow and a rule wishes them lit
- **THEN** the record holds the call the engine would send, and no stairs lamp gets a call from the engine
- Proof: `tests/test_record.py`.

#### Scenario: The stairs move and move back

- **WHEN** the stairs leave shadow by a reload while a rule's wish lights them, and later go back into shadow
- **THEN** the move sends nothing, the next wish's look goes out, and after the way back nothing goes out again
- Proof: `tests/test_record.py`.

#### Scenario: A look across a room in shadow

- **WHEN** the library is in shadow and a rule wishes an action call for the show area, the library's shelf and the
  atelier's board
- **THEN** the call goes to neither lamp and is recorded in both rooms; once the library leaves shadow, it goes out
- Proof: `tests/test_record.py`.

#### Scenario: A press beside a call in shadow

- **WHEN** a rule's wish would have switched the stairs off in shadow, and the stairs' dimmer is pressed and the
  lamps report off
- **THEN** the press takes no hold
- Proof: `tests/test_record.py`.

### Requirement: A change from outside is seen, not routed

A lamp changed by its bridge's own controls, an app, a stream or Home Assistant's lamp dialog SHALL keep its change.
The engine SHALL not send against it unless a wish's winner changes; it SHALL read it as a hand only where a row of
the control table says so.

Met by: a person at home.

#### Scenario: An app dims a lamp a rule lit

- **WHEN** a rule's wish lit the library and an app dims the reading lamp
- **THEN** the engine sends nothing back to the reading lamp
- Proof: `tests/test_holds.py`.

### Requirement: Looks are sent as the tables write them

A scene SHALL be recalled as its look says; a scene that its look marks dynamic SHALL be recalled with its dynamic
mode and without a speed. A preset SHALL be selected by its option. Values SHALL be sent whole, and action calls
with their data as worked out at the send.

Met by: whoever writes a home's tables.

#### Scenario: A dynamic scene

- **WHEN** the library's dusk scene, marked dynamic, wins on all its lamps
- **THEN** it is recalled once with its dynamic mode and without a speed
- Proof: `tests/test_sending.py`.
