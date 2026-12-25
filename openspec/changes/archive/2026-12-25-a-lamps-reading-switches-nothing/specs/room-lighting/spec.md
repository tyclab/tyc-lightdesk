## MODIFIED Requirements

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

## ADDED Requirements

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

## REMOVED Requirements

### Requirement: An off is read once the reports of its turn are in

**Reason**: The turn of waiting let the off end a wish that began after it: a walk in the turn of the room's off got
no light.

**Migration**: None. An off is read when it is reported, as before release 0.4.3; that a look which lights other
lamps than the look before it ends the row's wish is named in the README.
