# room-lighting Specification Delta

## ADDED Requirements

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

Met by: whoever changes the engine; a person at home.

#### Scenario: A picture that does not go out

- **WHEN** a stream that darkened the stairs ends and their pictures are refused, a stairs lamp is unavailable, or Home
  Assistant is killed first
- **THEN** each stairs lamp gets its picture later, and not over what a hand set meanwhile
- Proof: `tests/test_faults.py`.

## MODIFIED Requirements

### Requirement: A refused look is tried again by itself

A look that is refused or gets no answer SHALL be tried again at the next decision or, without one, after 5 seconds, and
at most five times by itself. A look that may not go again SHALL count as sent when its last call gets no answer. A change
from outside or a command to one of its lamps SHALL end its retries.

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
