# room-lighting Specification Delta

## MODIFIED Requirements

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
