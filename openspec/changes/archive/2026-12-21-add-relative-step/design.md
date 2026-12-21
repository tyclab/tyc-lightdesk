# Design: a step by the caller's amount, and a room's group

## Decisions

### 1. An amount on `step`, not a new command

- **Choice:** `tyc_lightdesk.command` takes an optional `amount` (a whole percent from 1 to 100) with `action: step`.
  With it, the step goes out as `light.turn_on` with `brightness_step_pct`, the amount, negative for `down`. Only a
  step takes an amount; any other command with one is refused.
- **Why:** a turn by a hand is a step. It keeps the step's rank, its `regardless: [step]`, its `lit` check by
  default, its reach (the lit lamps on the way down, the row's `up` on the way up), and its hand semantics: a pending
  level restore is superseded on each lamp it reached, as after a step by the row's amount.
- **Alternative considered:** a new command, such as `nudge`. Rejected: a second name for a step, with its own
  `regardless` entry and its own rules to keep the same.

### 2. The row gives the reach, not the amount or the floor

- **Choice:** a step with an amount still names its row; the row's `up` says which lamps a step up reaches. The row's
  amounts and floor do not apply: Home Assistant works the level out from what the called light shows, and switches a
  light off where the step leaves it no brightness.
- **Why:** the call must carry the caller's amount relative, as the knob's own call did. Home Assistant works a group's
  step out from the group's level, not each lamp's, so the engine cannot keep a floor without replacing the relative
  call with absolute levels lamp by lamp.
- **Alternative considered:** send the floor absolutely to each lamp the step would take below it. Rejected for the
  same reason: it changes the caller's call and splits a group's call.

### 3. The group is a field of the room

- **Choice:** a room's row may name `group`, a `light` entity. The tables refuse a group that is a lamp of a room or
  the group of another room. Only a toggle and a step with an amount use it: a step by the row's amount gives each lamp
  its own level, a recall's look names its own calls, a signal blinks lamp by lamp.
- **Why:** a group holds the lamps of a room, not of a step row, and a toggle has no row.

### 4. The group's call only where it reaches exactly the room

- **Choice:** the call goes to the group where the address is the room itself, the group is reachable and its
  `entity_id` attribute names exactly the room's lamps, no lamp of the room is held by a higher slot, and the call
  reaches each lamp of the room that Home Assistant can reach (on the way down, the lit ones: so all of them must be
  lit). Otherwise it goes to the lamps by name, as before. The members are read at each send, as a scene's existence
  is: a bridge's room can change while Home Assistant runs.
- **Why:** a call to the group reaches every member. Where a higher slot holds a lamp, or a lamp is dark on the way
  down, or the group holds other lamps, the group's call would reach a lamp the command may not change: a step of a
  partly lit group gives its dark lamps the group's level.
- **Queue:** such a command is one part, on the targets of the group and of the room's lamps together, so that it
  can go to the group in one call and waits for each of those targets, as a look of action calls does.
- **Shadow:** the group's call goes out whole: in a room in shadow it is recorded and not sent.

### 5. A toggle of the group is Home Assistant's `light.toggle`

- **Choice:** where it reaches the whole room, a toggle goes out as `light.toggle` of the group. Home Assistant
  switches the group off while it reports on, which a bridge's room and a light group do while a member is on, and on
  otherwise: the engine's own rule (the lit lamps go off; if none is lit, all go on). The engine still decides once
  whether a lamp of the room is lit, to know whether the toggle is an off.

### 6. An off by the engine's step or toggle is the engine's

- **Choice:** a toggle of the group while a lamp is lit counts as the engine's off of the room's lamps. A step down
  with an amount counts as the engine's off of each lamp it leaves without brightness: the engine works that out from
  the called light's level as Home Assistant does (`process_turn_on_params`, `homeassistant/components/light/helper.py`
  in 2026.12.2), from the group's level for the group's call. A room's `hand_off` therefore takes no hold for them, as
  for a step's or a toggle's off by name.
- **Alternative considered:** count every step down as an off. Rejected: an app's off right after a turn that left
  light would then take no hold.

## Recorded, not changed

- **The level a step with an amount leaves** is Home Assistant's to work out; the engine knows it from the lamp's
  report. A report while the call is on its way is the call's. A report after the call answered is read as any
  report: a hand's, which supersedes a kept level of a wish that still wins. A step by the row's amount knows its level
  and does not.
- **A hand's hold after a turn** is the home's, not the engine's: a command takes no hold (README, Commands).
