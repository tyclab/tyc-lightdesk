# room-lighting Specification Delta

## ADDED Requirements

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

A look that a device refuses once SHALL be tried again at the next decision or, without one, after 5 seconds.

Met by: whoever changes the engine.

#### Scenario: A first refusal and nothing else to decide

- **WHEN** the atelier's board refuses its preset once and nothing else is decided
- **THEN** the preset goes out again by itself after 5 seconds
- Proof: `tests/test_sending.py`.

### Requirement: A master restore lights no board

A master level restore SHALL light no board: a board that is dark then SHALL get the level with an explicit off,
and the look that wins lights it.

Met by: whoever changes the engine.

#### Scenario: A restore before a preset to a dark board

- **WHEN** the atelier's board owes master 50, is dark, and a preset without a level wins
- **THEN** the board gets master 50 with off explicit before the preset, and the restore does not light it
- Proof: `tests/test_wled_levels.py`.
