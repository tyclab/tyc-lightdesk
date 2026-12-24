# room-lighting Specification Delta

## ADDED Requirements

### Requirement: A room's rule row lights it at a start

A room MAY name a `follow` row. When one of the row's `starts` turns on, the engine SHALL hand the row's wish for the
look the row gives then, only in a dark room it can reach, where `unless` does not read on and no higher slot holds a
lamp of the room. A look that is none SHALL let the row rest; with `arrive` its coming SHALL be a start where the
room reads someone. Tables whose row does not fit SHALL be refused with the reason.

Met by: whoever writes a home's tables; a person at home.

#### Scenario: A walk onto the dark stairs

- **WHEN** the stairs are dark and their motion sensor, or in a second run their door, turns on
- **THEN** the stairs get the row's look as a wish of the row's source
- Proof: `tests/test_follow.py`.

#### Scenario: The stairs are lit already

- **WHEN** the stairs were lit by hand and their motion sensor turns on
- **THEN** no lamp gets a call and the row has no wish
- Proof: `tests/test_follow.py`.

#### Scenario: A hold or a show has the stairs

- **WHEN** a hand's wish holds the stairs, or in a second run `unless` reads on, and their motion sensor turns on
- **THEN** no lamp gets a call and no wish of the row waits
- Proof: `tests/test_follow.py`.

#### Scenario: The look comes while someone is read

- **WHEN** the row's look reads none, someone walks onto the stairs, and the look then names a look
- **THEN** the walk lights nothing and the look's coming lights the stairs; with nobody read it lights nothing
- Proof: `tests/test_follow.py`.

#### Scenario: A row that does not fit

- **WHEN** a row names a source that may not wish in its slot, a look or an off that is none, or a source another row has
- **THEN** the tables are refused with the reason and the last good tables stay
- Proof: `tests/test_tables.py`.

### Requirement: A room with a rule row has one stored end

While the room is lit or the row's wish stands, and the row's presence reads off, the room's end SHALL be the row's
time after the last change of one of the row's sensors. While the presence reads on or has no reading the room SHALL
have no end. Only a sensor's change, a start of Home Assistant and lamps that come back lit SHALL give a room an end.
A start SHALL keep an end to come.

Met by: a home's rules; a person at home.

#### Scenario: The sensors move the end

- **WHEN** the stairs are lit, read nobody, and their door opens; then they read someone; then nobody
- **THEN** the end moves at the door, goes while someone is read, the sensor is unavailable or Home Assistant does
  not have it, and is set anew
- Proof: `tests/test_follow.py`.

#### Scenario: A lamp lit with nobody there

- **WHEN** an app lights the stairs while no sensor of the row changes
- **THEN** the stairs have no end and stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: A start of Home Assistant

- **WHEN** Home Assistant starts with an end to come, with an end that passed while it was down, and with lit stairs
  that have none
- **THEN** the first is kept; the other two count the row's time from the start
- Proof: `tests/test_follow.py`.

#### Scenario: The lamps come back lit

- **WHEN** the stairs' lamps were unavailable at their end and come back lit with nobody there
- **THEN** the stairs get an end and go dark at it
- Proof: `tests/test_follow.py`.

### Requirement: At the room's end the engine recalls the row's off

At a room's end the engine SHALL recall the row's `off` on the room, as a command of the row's source, where a lamp of
the room is lit. That off SHALL take no hold.

Met by: a home's rules; a person at home.

#### Scenario: The stairs after a walk

- **WHEN** someone walked over the stairs and they read nobody for the row's time
- **THEN** the stairs get the off, the row's wish is over and no hold stands
- Proof: `tests/test_follow.py`.

### Requirement: The row's wish ends by an off, a hand, its look or the room's end

The row's wish SHALL end when the room's lamps are off after one was lit, when a control under `hands` has a new
event, when the row's look is gone, and at the room's end. Its end SHALL send nothing. A wish handed with the row's
source in the row's slot SHALL be the row's wish.

Met by: a home's rules; a person at home.

#### Scenario: An off from outside

- **WHEN** the row lit the stairs and an app switches them off
- **THEN** the row's wish is over and a lamp that comes back is not lit
- Proof: `tests/test_follow.py`.

#### Scenario: A press of a hand

- **WHEN** the row lit the stairs and the knob named under `hands` is turned
- **THEN** the row's wish is over, no lamp gets a call, and the stairs still go dark at their end
- Proof: `tests/test_follow.py`.

#### Scenario: The look is gone

- **WHEN** the row lit the stairs and its look then reads none
- **THEN** the row's wish and the stairs' end are over and no lamp gets a call
- Proof: `tests/test_follow.py`.

#### Scenario: No lamp took the look

- **WHEN** the stairs' lamps refuse the look and the stairs read nobody for the row's time
- **THEN** the row's wish is over and no off is sent
- Proof: `tests/test_follow.py`.

#### Scenario: A rule renews the look

- **WHEN** the row lit the stairs and a rule hands a wish for another look with the row's source in the row's slot
- **THEN** the stairs get that look, and at their end the off
- Proof: `tests/test_follow.py`.

### Requirement: A hand_off may end once its room is lit

A room's `hand_off` MAY say `until_lit: true`: when a lamp of its lamps that was off reports on, every hold on these
lamps SHALL end. A lamp that comes back lit from unavailable SHALL end none. Without the key a hold SHALL go on.

Met by: whoever writes a home's tables; a person at home.

#### Scenario: A lamp lit during a hold

- **WHEN** an off from outside holds the stairs and an app lights one of their lamps
- **THEN** with `until_lit` the hold is over; without it the hold stands
- Proof: `tests/test_follow.py`.

#### Scenario: A lamp comes back lit during a hold

- **WHEN** an off from outside holds the stairs, and one of their lamps drops out and comes back lit
- **THEN** the hold stands and that lamp gets the hold's off
- Proof: `tests/test_follow.py`.
