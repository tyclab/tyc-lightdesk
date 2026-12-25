# room-lighting Specification Delta

## MODIFIED Requirements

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

A start, a start of Home Assistant that finds the room lit, and lamps that come back lit after none of the room could
be reached SHALL time a room: its end is the row's time away. While it is timed, each turn on or off of one of the
row's sensors SHALL count the time anew; a reading that goes or comes back SHALL not. A start of Home Assistant SHALL
keep an end to come. A dark room without the row's wish SHALL be timed no longer.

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

#### Scenario: The lamps come back lit

- **WHEN** the stairs' lamps were unavailable at their end and come back lit with nobody there
- **THEN** the stairs get an end and go dark at it
- Proof: `tests/test_follow.py`.

### Requirement: At the room's end the engine recalls the row's off

At a room's end the engine SHALL read the row's presence. Where it reads on, is unavailable or unknown, or is no
entity, the time SHALL count again. Where it reads off the engine SHALL recall the row's `off` on the room, as a
command of the row's source, where a lamp of the room is lit, and the room SHALL be timed no longer. That off SHALL
take no hold.

Met by: a home's rules; a person at home.

#### Scenario: The stairs after a walk

- **WHEN** someone walked over the stairs and they read nobody at their end
- **THEN** the stairs get the off, the row's wish is over and no hold stands
- Proof: `tests/test_follow.py`.

#### Scenario: Someone is read at the end, or nothing is

- **WHEN** at the stairs' end their presence reads on, unavailable or unknown, or Home Assistant does not have it
- **THEN** no lamp gets a call and the stairs have an end again; once it reads off they go dark at the end that runs
- Proof: `tests/test_follow.py`.

### Requirement: The row's wish ends by an off, a hand, its look or the room's end

The row's wish SHALL end when the lamps it saw lit are switched off, when a control under `hands` has a new event,
when the row's look reads none, and at the room's end. Its end SHALL send nothing and SHALL leave a running end. A
lamp that cannot be reached SHALL end none, and one that comes back dark SHALL get the look again. A wish handed with
the row's source in the row's slot SHALL be the row's wish.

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
- **THEN** the row's wish stands; it ends once the lamps it saw lit are switched off
- Proof: `tests/test_follow.py`.

#### Scenario: Home Assistant starts while the row rests

- **WHEN** Home Assistant starts with a stored wish of the row, a look that reads none and lamps that are unavailable
- **THEN** the wish is over before a lamp comes back, and no lamp gets a call; with a look and lamps not yet back the
  wish stands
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

## ADDED Requirements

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
reads none SHALL have no wish. A row that came SHALL take a standing wish of its source as its own.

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
- **THEN** the wish is over
- Proof: `tests/test_follow.py`.

#### Scenario: A row's presence reads someone after the reload

- **WHEN** the stairs are timed and a reload names a presence sensor that reads on
- **THEN** at the end no lamp gets a call
- Proof: `tests/test_follow.py`.
