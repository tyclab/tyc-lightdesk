# room-lighting Specification Delta

## ADDED Requirements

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

## MODIFIED Requirements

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

### Requirement: A reservation can give darkened lamps back

A reservation MAY ask that the lamps outside it that it darkens show again at its release what they showed before.
The engine SHALL keep that picture in its own store across scene reloads, and a re-arm from `keep: false` to
`keep: true` SHALL not take the earlier arm's darkness as that picture.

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

#### Scenario: A re-arm from unkept darkness to kept picture

- **WHEN** the show first darkens lit stairs without keeping their picture, then re-arms darkening the stairs with
  the picture kept, and stops while a rule wishes the stairs lit
- **THEN** the stairs get the rule's lit look and do not stay dark
- Proof: `tests/test_streams.py`.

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
the control table or a room's `hand_off` row says so.

Met by: a person at home; whoever writes a home's tables.

#### Scenario: An app dims a lamp a rule lit

- **WHEN** a rule's wish lit the library and an app dims the reading lamp
- **THEN** the engine sends nothing back to the reading lamp
- Proof: `tests/test_holds.py`.

#### Scenario: An app switches off a room with a hand_off row

- **WHEN** the stairs carry a `hand_off` row, a rule's wish lit them and an app switches their lamps off without a
  button event
- **THEN** the configured off hold starts and keeps a fresh motion wish dark until the stairs were clear for their
  time, while an automation-originated off or an off within 10 seconds of an engine, shadow or rule off starts no
  hold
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
