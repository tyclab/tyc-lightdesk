# Design: a hold on a part of the lamps, and who holds a room since when

## Decisions

### 1. `lamps` and `held` stand side by side

- **Choice:** in `hand_off` both are optional: `lamps` is the room unless set, `held` is `lamps` unless set. A control
  row has `lamps` already; its `held` stands beside it, not under `hold`, so that both tables read the same: what is
  switched and what of it is held.
- **Checks at load:** each names an address of the tables, `hand_off.lamps` stays in its room, `held` stays in `lamps`,
  a control row with `held` has a `hold`, and its look can go to that part alone: a scene that goes out whole cannot be
  held in part.
- **Alternative considered:** a room of its own for the accents. Rejected: it splits the holder and the light state of
  one room in two.

### 2. Where the engine took the room or the row's lamps for the hold's

- **What starts it:** only an off of one of the row's `lamps` asks for the check. Otherwise the accents' off would
  start a hold in a room whose other lamps are dark for hours.
- **What keeps it back:** a press that waits for its report keeps the fallback back only where it names one of the
  row's `lamps`.
- **What stands already:** a hold of the row is found by its `held` address, and goes on while it wins on the held
  lamps among those that report off.
- **What it covers:** the wish's address and the lamps that count as showing it are those of `held`, also when a reload
  changed the set between the report and the hold.
- **Unchanged:** a press switches and is confirmed by the row's `lamps`.

### 3. The start is the id's

- **Choice:** the first 48 bits of a ULID are its time in milliseconds. The engine makes a wish's id from
  `dt_util.utcnow()` and reads the start from it. No field is stored.
- **Alternative considered:** a stored `started`. Rejected: holds from before the release would have none.
- **Cost:** a wish that renews another has its own start.

### 4. The holder names its sources and holds first

- **Choice:** `sources` and `holds` are never shortened. The rest takes what the two leave of the recorder's 16 KB
  (`MAX_STATE_ATTRS_BYTES` in Home Assistant's `recorder/db_schema.py`). Within 8 KB, as in `0.2.3`, a room of 38
  lamps would lose its `lamps` as soon as a hand holds it, and rules read them.
- **What it proves on:** the engine measures with `json.dumps`, whose text is never shorter than what the recorder
  stores (orjson, without spaces and escapes). A test hands a holder of 400 lamps, 80 sources and 80 holds to the
  recorder's own function.
- **Bound:** a source and its hold take about 180 bytes together. More than about eighty at once in one room pass the
  recorder's limit by themselves; the entity's state still has them, the recorder drops them.
- **Holds, not winners:** a hold that waits under a higher slot is named too, so that a rule can act when it begins.

### 5. A script's off is known by its call, not by the lamp

- **Choice:** Home Assistant runs a script on the context it was called with, so its `light.turn_off` is a service call
  without a user. The engine already counts such a call by a rule as no hand's; it now counts its own contexts' too.
- **Why not the lamp's context:** a bridge reports a lamp without the call's context, or later than the 5 seconds a
  lamp keeps it.
- **Why the light domain only:** the engine's other calls (a board's REST command) name no lamp; the engine finds their
  lamps by the looks that use the same action, and would take an app's off in another room for its own. For the same
  reason a light call of its own counts for the lamps it names and for no look's; one that names none counts for none.
- **A fade** reports off at its end, so the 10 seconds count from there. The engine's next call that does not switch
  the lamp off ends the fade, and so does a refused call. One of the lamps whose off starts the hold that comes on or
  gets brighter, which no fade to off does by itself, ends the fades of all of them; another lamp of the room ends none.
  An off after that is a hand's. A call without an answer may have reached the lamps: its fade stands.
- **A person's call** of the same script has a user and stays a person's.
- **Not covered:** a script that switches a lamp off otherwise (`light.toggle`, a brightness of 0, a REST command of its
  own), and one whose off names no lamp the engine can work out (`entity_id: all`, a label, a floor). The engine keeps
  the contexts of its last 256 calls: an off that a script sends later still counts as a rule's does, without its
  transition. A script's off that a bridge refuses still counts, since only the script learns of it.

### 6. Out whole is out for all

- **Choice:** when a look that goes out whole was sent, or was given up because a person changed one of its lamps, it
  counts as sent for every lamp of its wish. In shadow it still counts for the lamps in shadow only.
- **Why:** a part of it cannot be sent, so what "not again" forbids is the whole look.
- **A level owed beneath it:** a kept level goes out after the winner's look. Where that look went out once and is not
  sent again, the lamp does not count as showing it, and the level goes out all the same. Where that look set a level
  of its own, the level kept over it stays owed until the next look that sets none. A level owed from before such a look
  is over once the look went out, for every lamp it counts for. So is one owed to a lamp that is dark when its turn
  comes, as after any look, unless a picture a stream kept lights the lamp first.
