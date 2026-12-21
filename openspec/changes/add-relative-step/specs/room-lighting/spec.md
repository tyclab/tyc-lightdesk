# room-lighting Specification Delta

## ADDED Requirements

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
