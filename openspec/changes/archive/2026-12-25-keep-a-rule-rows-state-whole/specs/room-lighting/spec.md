# room-lighting Specification Delta

## MODIFIED Requirements

### Requirement: A room with a rule row has one stored end

A start, a start of Home Assistant that finds the room lit, and lamps that come back lit after none of the room had a
reading SHALL time a room: its end is the row's time away. While it is timed, each turn on or off of a sensor of the
row SHALL count the time anew; a reading that goes or comes back SHALL not. A start of Home Assistant SHALL keep an
end to come. A dark room without the row's wish SHALL be timed no longer.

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

- **WHEN** the stairs' lamps were unavailable, or in a second run unknown, at their end and come back lit with nobody
  there
- **THEN** the stairs get an end and go dark at it
- Proof: `tests/test_follow.py`.

#### Scenario: The wish ends on dark stairs

- **WHEN** no lamp took the row's look, and the wish then ends by its look, by a hand or by a reload of the tables
- **THEN** the stairs have no end, and stairs lit by hand after it stay lit
- Proof: `tests/test_follow.py`.

#### Scenario: A start with dark stairs

- **WHEN** Home Assistant starts with a stored end to come and the stairs' lamps off
- **THEN** the stairs have no end
- Proof: `tests/test_follow.py`.

### Requirement: At the room's end the engine recalls the row's off

At a room's end the engine SHALL read the row's presence. Where it reads on, is unavailable or unknown, or is no
entity, the time SHALL count again: a time that cannot be read SHALL be the one read last, or a minute. Where it reads
off the engine SHALL recall the row's `off` on the room, as a command of the row's source, where a lamp of the room is
lit, and the room SHALL be timed no longer. That off SHALL take no hold.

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

### Requirement: The row's wish ends by an off, a hand, its look or the room's end

The row's wish SHALL end when a lamp is switched off and no lamp that has a reading is lit, when a control under
`hands` has a new event, when the row's look reads none, and at the room's end. Its end SHALL send nothing and SHALL
leave a running end. A lamp without a reading SHALL neither keep nor end it; one that comes back dark SHALL get the
look again. A wish handed with the row's source in the row's slot SHALL be the row's wish.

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
- **THEN** the row's wish is over at the start, and the lamps that come back dark get no call
- Proof: `tests/test_follow.py`.

#### Scenario: A lamp without a reading at a start

- **WHEN** Home Assistant starts with a stored wish of the row, one lamp off and the other unavailable
- **THEN** the wish is over and the stairs have no end
- Proof: `tests/test_follow.py`.

#### Scenario: A hand pressed while Home Assistant was down

- **WHEN** Home Assistant starts with a stored wish of the row, lit stairs, and the knob showing an event newer than
  the wish
- **THEN** the wish is over, no lamp gets a call, and the stairs still have an end
- Proof: `tests/test_follow.py`.

### Requirement: A reload of the tables reads each row again

After a reload a row that went, or that has another source, SHALL take its wish and its end with it. A row whose look
reads none SHALL have no wish. A row that came SHALL take a standing wish of its source as its own and SHALL time its
room.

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

## ADDED Requirements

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

Whatever happens to a room with a rule row, and in whatever order: a wish of the row SHALL have an end, an end SHALL
have its timer, a row that rests SHALL have no wish, a room whose lamps all read off and that has no wish SHALL have
no end, a room none of whose lamps has a reading SHALL count as away, and the store SHALL hold the ends and the wishes
the engine holds.

Met by: whoever changes the engine.

#### Scenario: A walk through the row's events

- **WHEN** the stairs' lamps and sensors turn on and off and lose their reading, the look and the time go and come,
  a hand is pressed, a rule hands the row's wish, holds are released, the tables reload, and Home Assistant stops or
  is killed and starts with the lamps there or late, in orders drawn from seeds
- **THEN** after each step the row's state is whole, and after the last a walk over the dark stairs lights them and
  they go dark at their end
- Proof: `tests/test_follow.py`.
