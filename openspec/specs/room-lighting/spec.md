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

The engine SHALL load its tables from one folder at setup and on `tyc_lightdesk.reload` without a restart. Tables
failing any check SHALL be refused whole with every reason and a repair issue, keeping the last good tables; a
good load or reload SHALL clear that issue. Reload SHALL drop queues for targets that left, recompute winners and
send only where a winner changed.

Not confirmed.

Met by: whoever writes a home's tables; a home's rules.

#### Scenario: The example home loads

- **WHEN** the engine sets up with the example home's tables
- **THEN** its rooms, sets, slots, sources and looks are loaded
- Proof: `tests/test_tables.py`.

#### Scenario: The tables hold a mistake

- **WHEN** the tables are reloaded with a look whose lamps name no room, set or lamp of the tables
- **THEN** the reload is refused with the look's name, the reason and a repair issue, the engine goes on with the
  tables from before, and the next good reload clears the issue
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

When the last wish on a lamp ends, the engine SHALL send that lamp nothing, and any pending level restore SHALL
wait for a winner. A lamp SHALL go off only because a wish names off.

Met by: a home's rules.

#### Scenario: A wish ends and nothing holds the lamp

- **WHEN** the only wish on the atelier's bench ends
- **THEN** the bench gets no call
- Proof: `tests/test_wishes.py`.

#### Scenario: A board's pending restore waits when no wish wins

- **WHEN** the only wish on the atelier's board kept its master level and ends with no other wish on the board
- **THEN** the board gets no call while no wish wins, and gets its saved master level once a look without a level
  wins
- Proof: `tests/test_wled_levels.py`.

### Requirement: A standing wish names a whole look; a command is sent once

A standing wish SHALL name a look that sets everything its lamps show. A step, a toggle, a button's recall or a
signal SHALL be a command: queued, checked when it leaves the queue, sent once if it still applies, dropped when
its time limit has passed, and never sent again. A command SHALL go ahead of the sends that wait on its target.
After a signal, also one stopped mid-blink, each lamp its command still reaches SHALL show what it showed before.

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

#### Scenario: A signal stopped mid-blink restores remaining lamps

- **WHEN** a signal flashes the library and the alarm takes the reading lamp before the blink ends
- **THEN** the other flashed library lamps get back what they showed while the reading lamp gets the alarm's look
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
off where its row says so. A wish MAY ask to keep the level: the engine SHALL store what the lamp showed before
its first override and give it back when a look without an explicit level wins after that wish ends, respecting
later hand changes and sending to a non-WLED lamp only while it is on.

Met by: a person at home; a home's rules.

#### Scenario: A step down that never goes off

- **WHEN** a step down of a quarter reaches the library with two lamps lit, one of them at the lowest level
- **THEN** both lit lamps step down, none goes off, and the dark lamp gets no call
- Proof: `tests/test_commands.py`.

#### Scenario: A kept level comes back

- **WHEN** a wish that keeps the level dims the atelier's board and then ends into a look without an explicit
  level
- **THEN** the board gets the level it had before that wish, while a dark non-WLED lamp stays dark and a hand
  change during the wish supersedes the kept level
- Proof: `tests/test_commands.py`.

### Requirement: A board's kept master level

On a WLED board, a wish that keeps the level SHALL save the board's master brightness before its first override,
even when dark. When the wish ends, a winning look without an explicit level SHALL restore that master level
without changing segment brightness or playlists, and an off target SHALL keep the board dark. A board the wish
never wrote SHALL owe no restore.

Met by: whoever changes the engine; a home's rules.

#### Scenario: Master level restored with segment trim kept

- **WHEN** the atelier's board runs at master 50 with segment brightness 45, an alarm wish that keeps the level
  sets full brightness, renews itself and ends into a preset without a level
- **THEN** the board gets master 50 before the preset, segment brightness stays 45, and a delayed power report
  loses nothing
- Proof: `tests/test_wled_levels.py`.

#### Scenario: Override from a dark start ending into off after a stream

- **WHEN** an alarm wish that keeps the level overrides the dark atelier board at master 50, ends while the show
  stream holds the board, an off wish wins and the stream stops
- **THEN** nothing goes to the board during the stream, and at the stream's release the board gets master 50 with
  off explicit even if its last report still read on
- Proof: `tests/test_wled_levels.py`.

#### Scenario: An absent board gets no invented brightness

- **WHEN** the atelier's board is unavailable throughout a wish that keeps the level and comes back after it ended
- **THEN** the board gets only its current winning look and no master brightness restore
- Proof: `tests/test_wled_levels.py`.

### Requirement: A pending level restore follows the board

A pending level restore SHALL survive streams, restarts, refused writes and winner changes. It SHALL wait for a
confirmed stream release and a winning wish, and SHALL be cancelled when a newer winning look, action, step or
hand sets an explicit level. In shadow it SHALL record the full master payload and send nothing.

Met by: whoever changes the engine; a home's rules.

#### Scenario: An offline board returns after a restart and a new winner

- **WHEN** the atelier's board goes unavailable after a wish that keeps the level wrote it, that wish ends, Home
  Assistant restarts and a new preset wish without a level wins before the board returns
- **THEN** the board gets its saved master level once and the new preset, and a refused restore stays due until
  accepted
- Proof: `tests/test_wled_levels.py`.

#### Scenario: An explicit level supersedes a pending restore

- **WHEN** the atelier's board owes master 50 and its winning action look sets master 128, or a hand sets 128
  before a retry
- **THEN** the board stays at 128 and no later return, reboot or restart replays 50
- Proof: `tests/test_wled_levels.py`.

#### Scenario: Master restoration in shadow

- **WHEN** the atelier is in shadow and its board would recover master 50 while staying off
- **THEN** the record shows the target, order and full payload with off and 50, and no request reaches the board
- Proof: `tests/test_wled_levels.py`.

### Requirement: A look that is gone is said, not guessed

A wish whose look, or whose action call, names an action, a scene or a preset that Home Assistant no longer has
SHALL send nothing for that look. The engine SHALL say which look is missing, and the lamps SHALL keep what they
show.

Not confirmed.

Met by: a person at home; a home's rules.

#### Scenario: A scene was deleted

- **WHEN** a rule wishes the library's dusk scene and that scene entity no longer exists
- **THEN** no call goes out for it, the library's holder names the missing scene, and other rooms' wishes go on
- Proof: `tests/test_sending.py`.

#### Scenario: A scene named by an action look was deleted

- **WHEN** a rule wishes an action look that activates a scene entity that no longer exists
- **THEN** no call goes out for it and the room's holder names the missing scene until it exists again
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

### Requirement: The engine says what it decided, what waits and what it sent

For each room the engine SHALL give three entities with stable unique ids: its light state, its holder (winner per
lamp with look and end time, what waits and why including an unreachable scene or select, and gone looks) and its
sent record with time and answer. A recall that waits SHALL read as not sent. The engine SHALL keep a longer record
of its own with eviction count, active wishes and optional clearing.

Not confirmed.

Met by: a person at home; whoever writes a home's tables.

#### Scenario: The library during a stream

- **WHEN** a stream holds the show area and a rule wishes the library's dusk scene
- **THEN** the library's holder reads which lamps the stream has, which wish waits and for what
- Proof: `tests/test_record.py`.

#### Scenario: A hold's end and an unreachable scene in the holder

- **WHEN** a hold on the stairs counts down its clear time, and a scene look in the library waits on an unavailable
  scene entity
- **THEN** the stairs' holder and the record give the hold's look and stored end time, and the library's holder
  says why the scene waits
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
beside it, the service calls sent to the room's lamps or looks by others and deduplicated state reports of its
lamps, and SHALL send nothing to that room.

Met by: whoever writes a home's tables.

#### Scenario: The stairs in shadow

- **WHEN** the stairs are in shadow, a rule wishes them lit and an outside rule calls a lamp action on them
- **THEN** the record holds the call the engine would send and the observed outside call with its context, and no
  stairs lamp gets a call from the engine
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
  lamps after the show starts the hold
- Proof: `tests/test_holds.py`.

### Requirement: Looks are sent as the tables write them

A scene SHALL be recalled as its look says: a Hue scene whose look sets `dynamic` true or false SHALL be recalled
via `hue.activate_scene` with that `dynamic` value and without a speed, and any other scene with `scene.turn_on`.
A preset SHALL be selected by its option. Values SHALL be sent whole, and action calls with their data as worked
out at the send.

Met by: whoever writes a home's tables.

#### Scenario: A dynamic scene

- **WHEN** the library's dusk scene, marked dynamic, wins on all its lamps
- **THEN** it is recalled once with its dynamic mode and without a speed
- Proof: `tests/test_sending.py`.

#### Scenario: A static Hue scene

- **WHEN** a library scene look marked `dynamic: false` wins on all its lamps
- **THEN** it is recalled once via `hue.activate_scene` with `dynamic` false and without a speed, while a scene look
  without `dynamic` uses `scene.turn_on`
- Proof: `tests/test_sending.py`.

### Requirement: A level from outside is a hand's unless an engine call explains it

A level a lamp reports from outside SHALL count as a hand's and supersede a kept or pending level, unless an engine
call to the lamp is on its way then. A send that waits in its queue has sent nothing.

Met by: whoever changes the engine; a person at home.

#### Scenario: A hand while a send waits in the queue

- **WHEN** the atelier's board owes master 50, a preset's send waits for the board's turn, and a hand sets the
  board to 128 meanwhile
- **THEN** the preset goes out without a restore and the board stays at 128
- Proof: `tests/test_wled_levels.py`.

### Requirement: A board that reboots lit keeps its level

On a lamp an uptime row watches, a level from outside SHALL count as a hand's only at that sensor's next reading
that does not fall, or after 60 seconds without one. A reading that falls makes it the board's boot level, and the
kept or pending level SHALL stay. No restore SHALL go to the lamp while its level waits.

Met by: whoever changes the engine; whoever writes a home's tables.

#### Scenario: A board that reboots lit

- **WHEN** the atelier's board owes master 50, or a wish that kept 50 holds it, and it reboots lit at another
  master, its light reporting before its uptime falls
- **THEN** the board keeps the 50, a look that wins meanwhile goes out without it, and after the fall the board gets
  master 50 once before its winning look
- Proof: `tests/test_wled_levels.py`.

#### Scenario: A hand on a board an uptime watches

- **WHEN** a hand sets the atelier's board to 128 while it owes master 50, and its uptime then reads on, or reads no
  number for 60 seconds
- **THEN** the 128 supersedes the 50, and no restore goes out in between
- Proof: `tests/test_wled_levels.py`.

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

### Requirement: A master restore lights no board

A master level restore SHALL light no board: a board that is dark then SHALL get the level with an explicit off,
and the look that wins lights it.

Met by: whoever changes the engine.

#### Scenario: A restore before a preset to a dark board

- **WHEN** the atelier's board owes master 50, is dark, and a preset without a level wins
- **THEN** the board gets master 50 with off explicit before the preset, and the restore does not light it
- Proof: `tests/test_wled_levels.py`.

### Requirement: A step can carry the caller's amount

A step MAY carry the caller's amount, a percent of full brightness from 1 to 100. It SHALL then go out as a relative
step, `brightness_step_pct` with the amount, negative on the way down, which Home Assistant works out from what each
light shows; its row SHALL say only which lamps a step up reaches. Only a step SHALL take an amount.

Met by: a person at home; a home's rules.

#### Scenario: A knob turned in a partly lit room

- **WHEN** only the library's ceiling is lit and a knob hands a step of 3 % down, then up with the knob's row, then up
  with the quarter's row
- **THEN** the ceiling alone gets -3 by name, the library's group gets 3, and the ceiling alone gets 3
- Proof: `tests/test_commands.py`.

### Requirement: A step by the caller's amount is a hand's step

A step with an amount SHALL keep to its source's rank, reach only the lit lamps on its way down, and supersede a
pending level restore on each lamp it reached, as a step by its row's amount does. A lamp it leaves without brightness
SHALL count as switched off by the engine.

Met by: a person at home; whoever changes the engine.

#### Scenario: A turn supersedes a pending restore

- **WHEN** the atelier's board owes its kept level 200 and a turn steps it up by 10 %
- **THEN** the board gets the relative step, owes nothing, and a preset that wins then goes out without the 200
- Proof: `tests/test_commands.py`.

#### Scenario: A turn down to nothing in a room with a hand_off

- **WHEN** the library names a hand_off and a turn of 3 % down leaves its lamps without brightness
- **THEN** they go off and no hold starts, while after a turn that leaves them lit an app's off takes the hold
- Proof: `tests/test_commands.py`.

### Requirement: A room can name its group

A room's row MAY name its group, the light entity that holds its lamps, such as a bridge's room or a light group. The
tables SHALL refuse a group that is a lamp, the group of another room, or no light.

Met by: whoever writes a home's tables.

#### Scenario: A group that is a lamp

- **WHEN** a room names a lamp of the stairs, or the library's group, as its group
- **THEN** the tables are refused with the reason
- Proof: `tests/test_tables.py`.

### Requirement: A command reaches a whole room through its group

A toggle, or a step with an amount, whose address is a room with a group SHALL go to the group in one call where the
group answers and reports exactly the room's lamps as its members, no higher slot holds a lamp of the room, and the
call reaches each lamp of the room that Home Assistant can reach. Otherwise it SHALL go to the lamps by name. In a
room in shadow the group's call SHALL be recorded and not sent.

Met by: whoever changes the engine; whoever writes a home's tables.

#### Scenario: A knob turned in a lit room

- **WHEN** the library's three lamps are lit and a knob hands a step of 3 % up and then down
- **THEN** the library's group gets `brightness_step_pct` 3 and then -3, each in one call
- Proof: `tests/test_commands.py`.

#### Scenario: A group of other lamps

- **WHEN** the library's group reports two of the library's lamps, or does not answer, and a knob turns the lit
  library
- **THEN** the step goes to the library's lamps by name
- Proof: `tests/test_commands.py`.

#### Scenario: A toggle beside the alarm

- **WHEN** the alarm holds the reading lamp and the wall dimmer toggles the dark library
- **THEN** the ceiling and the shelf go on by name, and the group gets nothing
- Proof: `tests/test_commands.py`.

#### Scenario: The library in shadow

- **WHEN** the library is in shadow and a knob turns it
- **THEN** the call to its group is recorded and nothing is sent
- Proof: `tests/test_commands.py`.

### Requirement: A toggle of a group is Home Assistant's toggle

A toggle that goes to a room's group SHALL be Home Assistant's `light.toggle` of the group, which switches it off
while a lamp of it is lit and on otherwise. While a lamp of the room is lit, it SHALL count as the engine's off of the
room's lamps.

Met by: whoever changes the engine; a person at home.

#### Scenario: A toggle of the whole library

- **WHEN** the reading lamp is lit and the wall dimmer toggles the library twice
- **THEN** the library's group gets `light.toggle` twice: the library goes off, then on
- Proof: `tests/test_commands.py`.

#### Scenario: A toggle off in a room with a hand_off

- **WHEN** the library names a hand_off, two of its lamps are lit and the wall dimmer toggles it
- **THEN** the group gets `light.toggle`, the library goes off, and no hold starts
- Proof: `tests/test_commands.py`.

### Requirement: A kept level is stored before the override

A wish that keeps the level SHALL store each lamp's level before its look's first call. A call that is refused, gets no
answer or is cut by a kill SHALL NOT change the stored level, and the brightness it named SHALL NOT count as a hand's.

Met by: whoever changes the engine; a person at home.

#### Scenario: An override that goes out in part

- **WHEN** the atelier's board runs at master 50 and a look of two calls that keeps the level lifts it to 255, while the
  second call is refused, the answer comes too late, or Home Assistant is killed between the two
- **THEN** the board gets master 50 when that wish ends, before or after a retry
- Proof: `tests/test_faults.py`.

### Requirement: No look counts as shown after a call without its answer

After a look that was refused or got no answer, and does not count as sent, no look SHALL count as shown on its lamps. When
its wish ends, the look that wins then SHALL go out.

Met by: whoever changes the engine; a person at home.

#### Scenario: A hand that let go of a late look

- **WHEN** a hand's red reaches the reading lamp, gets no answer in time, and the hand's wish ends
- **THEN** the rule's look goes out to the reading lamp again
- Proof: `tests/test_faults.py`.

### Requirement: A send takes all its targets or none

A send to several targets SHALL start once all of them are free, and SHALL hold none of them while it waits. No two
sends SHALL run on one target at a time.

Met by: whoever changes the engine; a person at home.

#### Scenario: A look that waits for a silent board

- **WHEN** a look over the library's shelf and the atelier's board waits for the silent board and the reading lamp is
  toggled
- **THEN** the toggle goes out at once, and the look when the board is free
- Proof: `tests/test_faults.py`.

### Requirement: Commands for a lamp keep their order

A command SHALL wait for each older command that names one of its lamps, whichever targets the two go to.

Met by: a person at home.

#### Scenario: An off behind two looks

- **WHEN** a look over the shelf and the board is recalled twice and the reading corner is then recalled off
- **THEN** the off goes out last
- Proof: `tests/test_faults.py`.

### Requirement: A command outwaits silent calls

A command that names no time limit SHALL wait longer than two calls without an answer take: 30 seconds.

Met by: a home's rules.

#### Scenario: An off behind a silent bridge

- **WHEN** the stairs' off is handed in while two calls without an answer run on their network
- **THEN** its time limit has not passed when they end
- Proof: `tests/test_faults.py`.

### Requirement: A boot level counts as the boot's in either order

When a lamp's uptime falls before the lamp has reported, the next level it reports that the engine does not expect,
within 60 seconds, SHALL count as its boot level. So SHALL the level a lamp comes back from unavailable with. A kept or
pending level SHALL stay.

Met by: whoever changes the engine.

#### Scenario: The uptime falls first

- **WHEN** a wish that kept master 50 holds the atelier's board, its uptime falls, its light then reports 128 and its
  uptime reads on
- **THEN** the board gets master 50 when the wish ends, while a hand's level after the 128 supersedes the 50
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

### Requirement: A room's rule row lights it at a start

A room MAY name a `follow` row. When one of its `starts` turns on, the engine SHALL time the room and hand a dark room
it can reach the row's wish for the look the row gave last; neither where that look is none, `unless` reads on or a
higher slot holds a lamp of the room. With `arrive` a look that comes after none SHALL be a start where someone is
read. Tables whose row does not fit SHALL be refused with the reason.

Met by: whoever writes a home's tables; a person at home.

#### Scenario: A walk onto the dark stairs

- **WHEN** the stairs are dark and their motion sensor, or in a second run their door, turns on
- **THEN** the stairs get the row's look as a wish of the row's source and have an end
- Proof: `tests/test_follow.py`.

#### Scenario: The stairs are lit already

- **WHEN** the stairs were lit by hand and their motion sensor turns on
- **THEN** no lamp gets a call, the row has no wish, and the stairs go dark at their end
- Proof: `tests/test_follow.py`.

#### Scenario: A hold or a show has the stairs

- **WHEN** a hand's wish holds the stairs, or in a second run `unless` reads on over stairs a show lit, and someone
  walks through
- **THEN** no lamp gets a call, no wish of the row waits, and the stairs have no end
- Proof: `tests/test_follow.py`.

#### Scenario: The look comes while someone is read

- **WHEN** the row's look reads none, someone walks onto the stairs, and the look then names a look
- **THEN** the walk lights and times nothing and the look's coming lights the stairs; with nobody read it lights nothing
- Proof: `tests/test_follow.py`.

#### Scenario: A row that does not fit

- **WHEN** a row names a source that may not wish in its slot, a look or an off that is none, a template as its off, or
  a source another row has
- **THEN** the tables are refused with the reason and the last good tables stay
- Proof: `tests/test_tables.py`.

### Requirement: A room with a rule row has one stored end

A start SHALL time a room, and so SHALL a start of Home Assistant that finds no end to come and the room lit or without
a reading. A lamp a hand lights, a signal's blink, and lamps that lose their reading or get it back SHALL time none.
While a room is timed, each turn on or off of a sensor of the row SHALL count the time anew. A start of Home Assistant
SHALL keep an end to come. A dark room without the row's wish SHALL be timed no longer.

Met by: a home's rules; a person at home.

#### Scenario: The sensors move the end

- **WHEN** the stairs are lit and timed, and their door opens and shuts, and they read someone and then nobody
- **THEN** each of the four moves the end
- Proof: `tests/test_follow.py`.

#### Scenario: A sensor loses its reading for a moment

- **WHEN** the stairs are timed and a sensor of the row is unavailable and then off again
- **THEN** the end stays where it was
- Proof: `tests/test_follow.py`.

#### Scenario: A lamp lit with nobody there

- **WHEN** an app lights the stairs, and then a sensor of the row turns on and off without a start, a sensor loses its
  reading and gets it back, the open door shuts, and one lamp drops out and comes back
- **THEN** the stairs have no end and stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: A start of Home Assistant

- **WHEN** Home Assistant starts with an end to come, with an end that passed while it was down, and with lit stairs
  that have none
- **THEN** the first is kept and switches the stairs off at its time; the other two count the row's time from the start
- Proof: `tests/test_follow.py`.

#### Scenario: The wish ends on dark stairs

- **WHEN** no lamp took the row's look, and the wish then ends by its look, by a hand or by a reload of the tables
- **THEN** the stairs have no end, and stairs lit by hand after it stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: A start with dark stairs

- **WHEN** Home Assistant starts with a stored end to come and the stairs' lamps off
- **THEN** the stairs have no end
- Proof: `tests/test_follow.py`.

#### Scenario: A lamp lit by hand after the lamps came back dark

- **WHEN** both lamps of the stairs lose their reading, one comes back dark and the other stays away, and the one
  that is back is then lit by hand
- **THEN** the stairs have no end and stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: A signal's blink

- **WHEN** one lamp of the stairs is off and the other away, and a signal blinks the stairs; and in a second run they
  are lit by hand
- **THEN** the stairs have no end
- Proof: `tests/test_follow.py`.

#### Scenario: One lamp comes back beside a lamp that kept its reading

- **WHEN** one lamp of the stairs drops out and comes back lit while the other kept its reading, lit or dark
- **THEN** the stairs have no end
- Proof: `tests/test_follow.py`.

#### Scenario: The lamps come back lit

- **WHEN** stairs lit by hand lose every lamp's reading and the lamps come back lit, one after the other; and in a
  second run come back dark, in the other order
- **THEN** the stairs have no end and take no hold; lit by hand after it they stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: The dark lamp comes back first

- **WHEN** both lamps of the dark stairs lose their reading, and one comes back dark before the other comes back lit
- **THEN** the stairs have no end and stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: A lamp drops out just after the lamps came back

- **WHEN** both lamps of the stairs come back dark, a hand lights the stairs, and one lamp drops out and comes back
- **THEN** the stairs have no end and stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: Lamps drop out one after the other

- **WHEN** in stairs lit by hand first one lamp drops out and comes back, then the other
- **THEN** the stairs have no end and stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: A start in the turn of the room's off

- **WHEN** a rule's off switches the lit stairs off, and in the same turn someone walks in, a look comes where
  someone is read, or a rule hands the row's wish
- **THEN** the stairs get the look, the row's wish and an end, and go dark at it
- Proof: `tests/test_follow.py`.

#### Scenario: A start whose wish is refused

- **WHEN** a start in the dark stairs asks for a look the engine refuses for them
- **THEN** no lamp gets a call, the row has no wish and the stairs have no end
- Proof: `tests/test_follow.py`.

#### Scenario: A walk while no lamp has a reading

- **WHEN** someone walks over the stairs while their lamps are unavailable, or in a second run unknown, and the
  lamps come back lit
- **THEN** the walk times the stairs and makes no wish, and the stairs go dark at that end
- Proof: `tests/test_follow.py`.

#### Scenario: No lamp has a reading at a start

- **WHEN** Home Assistant starts with no end stored and the stairs' lamps unavailable, and they come back lit, or
  in a second run dark
- **THEN** the stairs are timed at the start; lit, they go dark at that end; dark, the end is gone when it comes
- Proof: `tests/test_follow.py`.

### Requirement: At the room's end the engine recalls the row's off

At a room's end the engine SHALL read the row's presence. Where it reads on or has no reading the time SHALL count
again; a time that cannot be read SHALL be the one read last, or a minute. Where it reads off the row's wish SHALL be
over and the engine SHALL recall the row's `off` where a lamp is lit, taking no hold. Where no lamp has a reading it
SHALL send no off and the time SHALL count again; else the room SHALL be timed no longer.

Met by: a home's rules; a person at home.

#### Scenario: The stairs after a walk

- **WHEN** someone walked over the stairs and they read nobody at their end
- **THEN** the stairs get the off, the row's wish is over and no hold stands
- Proof: `tests/test_follow.py`.

#### Scenario: Someone is read at the end, or nothing is

- **WHEN** at the stairs' end their presence reads on, unavailable or unknown, or Home Assistant does not have it
- **THEN** no lamp gets a call and the stairs have an end again; once it reads off they go dark at the end that runs
- Proof: `tests/test_follow.py`.

#### Scenario: The time cannot be read

- **WHEN** Home Assistant started anew, someone is read at the stairs' end, and the row's time is unavailable
- **THEN** no lamp gets a call, the row's wish stands and the stairs have an end again
- Proof: `tests/test_follow.py`.

#### Scenario: No lamp has a reading at the end

- **WHEN** the row lit the stairs, their lamps are unavailable, or in a second run unknown, at their end with nobody
  there, and come back lit after a second end
- **THEN** at the first end the row's wish is over, no lamp gets a call and the stairs have an end again; so at the
  second; back lit, the stairs go dark at the end that runs
- Proof: `tests/test_follow.py`.

#### Scenario: The lamps come back dark after the end waited

- **WHEN** the stairs' end came while their lamps were unavailable, and the lamps come back dark
- **THEN** no lamp gets a call, and the end is gone when it comes
- Proof: `tests/test_follow.py`.

### Requirement: The row's wish ends by an off, a hand, its look or the room's end

The row's wish SHALL end when a lamp is switched off and no lamp that has a reading is lit, when a control under
`hands` has a new event, when the row's look reads none, and at the room's end. Its end SHALL send nothing and SHALL
leave a running end. A lamp without a reading SHALL neither keep nor end it; one that was unavailable and comes back
SHALL get the look again. A wish handed with the row's source in the row's slot SHALL be the row's wish.

Met by: a home's rules; a person at home.

#### Scenario: An off from outside

- **WHEN** the row lit the stairs and an app switches them off
- **THEN** the row's wish is over, the stairs have no end, and a lamp that comes back is not lit
- Proof: `tests/test_follow.py`.

#### Scenario: A press of a hand

- **WHEN** the row lit the stairs and the knob named under `hands` is turned
- **THEN** the row's wish is over, no lamp gets a call, and the stairs still go dark at their end
- Proof: `tests/test_follow.py`.

#### Scenario: The look is gone

- **WHEN** the row lit the stairs, its look then reads none, and names a look again before the stairs' end
- **THEN** the row's wish is over, no lamp gets a call, and the stairs go dark at the end that ran on
- Proof: `tests/test_follow.py`.

#### Scenario: No lamp took the look

- **WHEN** the stairs' lamps refuse the look and the stairs read nobody at their end
- **THEN** the row's wish is over and no off is sent
- Proof: `tests/test_follow.py`.

#### Scenario: A rule renews the look

- **WHEN** the row lit the stairs and a rule hands a wish for another look with the row's source in the row's slot
- **THEN** the stairs get that look, and at their end the off
- Proof: `tests/test_follow.py`.

#### Scenario: A lit lamp drops out

- **WHEN** the row lit the stairs, one lamp is off, and the lit one becomes unavailable and comes back dark
- **THEN** the row's wish stands and that lamp gets the look again
- Proof: `tests/test_follow.py`.

#### Scenario: The lamps come back one by one

- **WHEN** all lamps of the lit stairs were unavailable and the first to come back reports off
- **THEN** the row's wish stands; it ends once the lit lamps are switched off
- Proof: `tests/test_follow.py`.

#### Scenario: Home Assistant starts while the row rests

- **WHEN** Home Assistant starts with a stored wish of the row, a look that reads none and lamps that are unavailable
- **THEN** the wish is over before a lamp comes back, and no lamp gets a call; with a look, an end to come and no lamp
  back yet the wish stands
- Proof: `tests/test_follow.py`.

#### Scenario: An off beside a lamp without a reading

- **WHEN** the row lit the stairs, one lamp becomes unavailable, or in a second run unknown, and the other is switched
  off
- **THEN** the row's wish is over and the stairs have no end; the lamp that comes back dark is not lit, nor are the
  stairs once a hold on them is over
- Proof: `tests/test_follow.py`.

#### Scenario: A dark lamp drops out before the off

- **WHEN** the row lit the stairs, one lamp is switched off and becomes unavailable, and the lit one is switched off
- **THEN** the row's wish is over and the stairs have no end
- Proof: `tests/test_follow.py`.

#### Scenario: A start after the room's end

- **WHEN** the stairs' end passes while Home Assistant is down, and it starts while their lamps are unavailable
- **THEN** the row's wish is over at the start and the stairs are timed; the lamps that come back dark get no call,
  and the end is gone when it comes
- Proof: `tests/test_follow.py`.

#### Scenario: A lamp without a reading at a start

- **WHEN** Home Assistant starts with a stored wish of the row, one lamp off and the other unavailable
- **THEN** the wish is over and the stairs have no end
- Proof: `tests/test_follow.py`.

#### Scenario: Lamps swap in one turn

- **WHEN** the row lit the stairs, one lamp is off, and a rule's look lights that one and switches the lit one off,
  the off reported first
- **THEN** the row's wish is over at the off and the stairs have no end; they stay lit until the next start
- Proof: `tests/test_follow.py`.

#### Scenario: A hand pressed while Home Assistant was down

- **WHEN** Home Assistant starts with a stored wish of the row, lit stairs, and the knob showing an event newer than
  the wish
- **THEN** the wish is over, no lamp gets a call, and the stairs still have an end
- Proof: `tests/test_follow.py`.

### Requirement: A hand_off may end once its room is lit

A room's `hand_off` MAY say `until_lit: true`: when a lamp of its lamps that was off reports on, every hold on these
lamps SHALL end. A lamp that comes back lit from unavailable SHALL end none, nor SHALL a signal's blink. Without the
key a hold SHALL go on.

Met by: whoever writes a home's tables; a person at home.

#### Scenario: A lamp lit during a hold

- **WHEN** an off from outside holds the stairs and an app lights one of their lamps
- **THEN** with `until_lit` the hold is over; without it the hold stands
- Proof: `tests/test_follow.py`.

#### Scenario: A lamp comes back lit during a hold

- **WHEN** an off from outside holds the stairs, and one of their lamps drops out and comes back lit
- **THEN** the hold stands and that lamp gets the hold's off
- Proof: `tests/test_follow.py`.

#### Scenario: A signal blinks a held room

- **WHEN** an off from outside holds the stairs and a signal blinks their lamps
- **THEN** the hold stands
- Proof: `tests/test_follow.py`.

### Requirement: A look that cannot be read changes nothing

While the template of a row's look fails, or an entity it reads is unavailable or unknown, the engine SHALL keep the
look the row gave last: no wish SHALL end for it, no end SHALL move, and its return SHALL be no start.

Met by: a home's rules; whoever writes a home's tables.

#### Scenario: A home reloads its templates

- **WHEN** the row lit the stairs, they are timed, and the entity the look reads is unavailable, then unknown, then
  back
- **THEN** the row's wish stands and the end stays where it was; in dark stairs that read someone its return lights
  nothing
- Proof: `tests/test_follow.py`.

### Requirement: A reload of the tables reads each row again

After a reload a row that went, or that has another source, SHALL take its wish and its end with it. A row whose look
reads none SHALL have no wish. A row that came SHALL take a standing wish of its source as its own and SHALL time its
room. A row that cannot be read SHALL keep its last look only where the tables still have it. A dark room without the
row's wish SHALL have no end after it.

Met by: whoever writes a home's tables.

#### Scenario: A row goes

- **WHEN** the row lit the stairs and a reload brings tables without the row
- **THEN** the wish is over, the stairs have no end, and no lamp gets a call
- Proof: `tests/test_follow.py`.

#### Scenario: A row's look is none after the reload

- **WHEN** the row lit the stairs and a reload brings a look that reads none
- **THEN** the row has no wish
- Proof: `tests/test_follow.py`.

#### Scenario: A row comes

- **WHEN** a wish of a source stands on a lit lamp, a reload brings a row of that source, and the lamp is switched off
- **THEN** the stairs have an end after the reload, and the wish is over after the off
- Proof: `tests/test_follow.py`.

#### Scenario: A row's presence reads someone after the reload

- **WHEN** the stairs are timed and a reload names a presence sensor that reads on
- **THEN** at the end no lamp gets a call
- Proof: `tests/test_follow.py`.

#### Scenario: A row gets another source over dark stairs

- **WHEN** no lamp took the row's look, and a reload gives the row another source
- **THEN** the wish is over and the stairs have no end; lit by hand after it, they stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: A look the tables no longer have

- **WHEN** the row's look cannot be read, a reload brings tables without the look the row gave last, and someone
  walks over the stairs
- **THEN** no lamp gets a call and the stairs have no end; lit by hand after it, they stay lit
- Proof: `tests/test_follow.py`.

### Requirement: The row's wish always has an end

A wish handed with the row's source in the row's slot SHALL time a room that is not timed, and SHALL be refused with
the reason while the row rests. At a start of Home Assistant a wish whose room's end passed while it was down SHALL
end where no lamp of the room is lit.

Met by: a home's rules; whoever changes the engine.

#### Scenario: A rule's wish for a room that is not timed

- **WHEN** the stairs were lit by hand and have no end, and a rule hands a wish with the row's source in the row's slot
- **THEN** the stairs have an end, and at it the off
- Proof: `tests/test_follow.py`.

#### Scenario: A rule's wish while the row rests

- **WHEN** the row's look reads none and a rule hands a wish with the row's source in the row's slot
- **THEN** the wish is refused with the reason and no lamp gets a call
- Proof: `tests/test_follow.py`.

#### Scenario: The end passed while Home Assistant was down

- **WHEN** the stairs' end passes while Home Assistant is down, and it starts with their lamps unavailable, and in a
  second run lit
- **THEN** in the first the wish is over; in the second it stands and the stairs' time counts from the start
- Proof: `tests/test_follow.py`.

### Requirement: A rule row's state is whole after any order of events

In whatever order things happen to rooms with a rule row: a wish of a row SHALL have an end, an end its timer, and
a row that rests no wish. A dark room without the wish SHALL have no end but one that stands since a lamp lost its
reading or got it back. The store SHALL hold what the engine holds. No end and no call SHALL be without its reason,
and a start in a dark room that nothing holds SHALL make the row's wish.

Met by: whoever changes the engine.

#### Scenario: A walk through the row's events

- **WHEN** in two rooms with a row the lamps and sensors turn on and off and lose their reading, alone or two in one
  turn; one lamp or all lose their reading and come back, as they were, changed or all but one; a room goes dark, by
  a rule's off or a hand's, with a walk in the same turn; the look and the time go and come; a hand is pressed, away
  and given back; a rule hands a row's wish; a look is refused; a signal blinks; a higher slot takes a room; holds
  are released; the tables reload, also with another source, look or presence, without the row, or without a look
  while the row cannot be read; and Home Assistant stops or is killed and starts at once, past a room's end or in a
  changed home, with the lamps there, late or one left behind, in orders drawn from seeds
- **THEN** after each step each row's state is whole, no call or end is without its reason, no step that only
  changes a lamp's reading has changed a wish or an end, and each start in a dark room made the wish; after the last
  a walk through each dark room lights it and it goes dark at its end
- Proof: `tests/test_follow.py`.

### Requirement: A lamp that loses its reading or gets it back switches nothing

A lamp of a room with a rule row that loses its reading, or gets one back, SHALL be neither an on nor an off. It
SHALL change neither the row's wish nor the room's end nor a hold, alone or with every lamp of the room, in any
order, whether the room is dark, lit by the row, lit by hand or held. A lamp that was unavailable SHALL get the look
that wins on it again.

Met by: a home's rules; a person at home.

#### Scenario: Lamps lose their reading

- **WHEN** one lamp of the stairs, or every lamp, becomes unavailable or unknown, in each of the four rooms
- **THEN** the wish, the end and the holds stay and no lamp gets a call
- Proof: `tests/test_follow.py`, `TableTests`.

#### Scenario: One lamp comes back

- **WHEN** one lamp that was away comes back, lit or dark, beside a lamp that kept its reading
- **THEN** the wish, the end and the holds stay; where the row's wish stands a lamp that was unavailable gets its
  look again, and in a held room the hold's off
- Proof: `tests/test_follow.py`, `TableTests`.

#### Scenario: Every lamp comes back

- **WHEN** every lamp was away and they come back one after the other, as they were or changed, in either order
- **THEN** the wish, the end and the holds stay: dark stairs that come back lit and stairs lit by hand have no end,
  and stairs the row lit that come back dark keep the wish until their end
- Proof: `tests/test_follow.py`, `TableTests`.

#### Scenario: A start of Home Assistant

- **WHEN** Home Assistant starts with the lamps there, with the lamps late, and with one lamp that stays away
- **THEN** with the lamps there dark stairs have no end and lit ones have one; with no lamp read at the start the
  stairs are timed, the lamps that come back change nothing, and the end reads the stairs when it comes
- Proof: `tests/test_follow.py`, `TableTests`.
