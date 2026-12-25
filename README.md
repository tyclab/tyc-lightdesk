# Lightdesk

A light engine for Home Assistant. A home's rules hand it wishes; it decides per lamp which wish wins, sends it, and
says what it decided, what waits and what it sent. It knows no home: the rooms, lamps, slots, sources and looks are
the home's own tables, a folder of YAML files.

Release `0.4.4`. This version loads and checks its tables, takes wishes and commands (a step by its row's amount or by
the caller's, a toggle through a room's group where it reaches the whole room), sends each lamp's winner through one
queue per bridge or board, reading each send's answer, restores WLED master brightness across overrides without
clobbering segment trim or waking dark boards, holds lamps a hand or an outside off switched, lights a room while
someone is read in it and ends that light itself, hands lamps to a stream and back, says per room what it decided and
sent, and keeps a room in shadow with observed outside service calls. What the engine does is written in [`openspec/specs/room-lighting/spec.md`](openspec/specs/room-lighting/spec.md).

## Install

1. Copy `custom_components/tyc_lightdesk/` of this repository into the `custom_components/` folder next to your
   `configuration.yaml`.
2. Add the engine to `configuration.yaml`. There is no config flow.

   ```yaml
   tyc_lightdesk:
   ```

3. Put your tables into the folder `lightdesk/` next to `configuration.yaml`, then restart Home Assistant.

If the tables fail a check at a start, the engine does not start: it says why in Home Assistant's log and as a
repair issue under Settings > System > Repairs. Correct the tables and restart.

After a change to the tables, an administrator calls the action `tyc_lightdesk.reload`: no restart is needed. The
action takes no data.

To update, copy the folder of the new release over the old one and restart Home Assistant. Update from `0.2.3` while no
stream runs: a look that goes out whole with `again: false`, handed in beside a running stream, goes out once more when
that stream ends, since `0.2.3` did not count it as sent for the stream's lamps.

## Tables

The engine reads every `*.yaml` file directly in its folder, in name order. Each file holds one or more of eight
sections. A section may be split over several files, but a name may stand in only one; `slots` stands in one file.

The example below is the made-up home of the tests.

```yaml
# Rooms and their lamps. A lamp is a `light` entity and stands in one room.
rooms:
  library:
    lamps: [light.library_ceiling, light.library_reading, light.library_shelf]
    group: light.library # the bridge's room over these lamps
    # Its light states, the first that holds first: where a slot holds one of its lamps, a condition renders true,
    # or both; a row with neither always holds.
    states:
      - {state: alarm, slot: alarm}
      - {state: away, while: "{{ is_state('input_boolean.away', 'on') }}"}
      - {state: show, slot: stream}
      - {state: quiet, slot: hand, while: "{{ is_state('input_boolean.quiet_hours', 'on') }}"}
      - {state: free}
  atelier:
    lamps: [light.atelier_board, light.atelier_bench]
  stairs:
    lamps: [light.stairs_upper, light.stairs_lower]
    # shadow: true would decide and record the stairs, and send them nothing

# Further sets of lamps, across rooms if need be.
sets:
  reading_corner: [light.library_reading, light.library_shelf]
  show_area: [light.library_shelf, light.atelier_board]
  board: [light.atelier_board] # a set may hold one lamp
  reading_lamp: [light.library_reading]

# The slots, highest first. On a lamp, a wish of a higher slot wins.
slots: [alarm, away, stream, hand, rule]

# Who may wish, and in which slots. A source's looks under over_stream win on a lamp a stream holds; a stream's
# source names under beside the technologies whose lamps, while it runs on them, let a look that goes out whole pass.
sources:
  smoke_alarm: {slots: [alarm]}
  away_mode: {slots: [away]}
  show_player: {slots: [stream], beside: [hue]}
  wall_dimmer: {slots: [hand]}
  library_remote: {slots: [hand], over_stream: ["off"]} # a hand's off writes over a stream
  stairs_motion: {slots: [rule]}
  dusk_rule: {slots: [rule]}

# What a wish can show.
looks:
  library_dusk:
    lamps: library
    scene: scene.library_dusk
    dynamic: true
  library_bright:
    lamps: library
    scene: scene.library_bright
    transition: 2
  atelier_tide:
    lamps: board
    preset: {select: select.atelier_board_preset, option: Tide}
  atelier_wave:
    lamps: board
    again: false
    actions:
      - action: rest_command.atelier_board
        data:
          body: >-
            {"on": true, "bri": {{ states('input_number.atelier_level') | int(128) }}, "seg": [{"fx": 9}]}
  warm_low:
    values: {state: on, brightness: 60, color_temp_kelvin: 2400}
  alarm_red:
    values: {state: on, brightness: 255, rgb_color: [255, 0, 0]}
  "off":
    values: {state: off}

# Brightness steps: how much a step changes per technology, which lamps a step up reaches, how low a step down goes.
steps:
  quarter:
    amount: 25%
  knob:
    amount: {hue: 8%, wled: 51, default: 10%}
    up: all
    floor: 0

# Lamps that can reboot without Home Assistant seeing them unavailable: per address, a sensor of their uptime in
# seconds. When it falls, the lamps get the looks that win on them again.
uptimes:
  board: sensor.atelier_board_uptime

# The control table: per row a control (an event entity; a sensor is never a hand) and its kind of press, what the
# press causes on which lamps, who carries it out, whether a card asks the same, and whether it takes a hold.
controls:
  stairs_off:
    event: event.stairs_dimmer_button_1
    press: short_release
    look: "off"
    lamps: stairs
    source: wall_dimmer
    slot: hand
    by: bridge # the dimmer's bridge carries the press out itself
    card: true # a card asks the same press: tyc_lightdesk.press
    hold:
      presence: binary_sensor.stairs_presence
      clear: {minutes: 10} # after the stairs read nobody
  library_off:
    event: event.library_remote
    press: "off"
    look: "off"
    lamps: library
    source: library_remote
    slot: hand
    by: engine # the remote reaches Home Assistant only
    hold:
      presence: binary_sensor.library_presence
      clear: {minutes: 10}
  library_most:
    event: event.library_remote
    press: long_release
    look: "off"
    lamps: library
    held: reading_lamp # the hold leaves the other lamps to the rules; without held it covers the row's lamps
    source: library_remote
    slot: hand
    by: engine
    hold:
      presence: binary_sensor.library_presence
      clear: {minutes: 10}
```

An address is a room or a set, never a single lamp's entity: to address one lamp, name a set that holds it. Names
are lower-case letters, digits and underscores, starting with a letter.

A look is one of four kinds:

| Kind      | Fields                                              | What it sets                                         |
| --------- | --------------------------------------------------- | ---------------------------------------------------- |
| `scene`   | a `scene` entity; `dynamic` (true or false) for a scene that moves | what the scene sets |
| `preset`  | `select`, a `select` entity, and its `option`       | what the board's preset sets                         |
| `values`  | `state`; when on, `brightness` (1 to 255) and exactly one colour: `color_temp_kelvin`, `hs_color`, `rgb_color`, `rgbw_color`, `rgbww_color` or `xy_color` | the whole lamp, so that nothing of an earlier look stays |
| `actions` | a list of action calls; templates in their data are worked out when the look is sent | what the calls set |

A room row names its `lamps`. It may name its light `states`, the first that holds first: a row holds where its
`slot` holds one of the room's lamps and its `while` template renders true, and a row with neither always holds. Under
`hand_off` (`slot`, `source`, `look`, `presence`, `clear`, where `look` is an off `values` look, and optionally `lamps`
and `held`) it may name a fallback hold started when its lit lamps report turning off from outside; see
[Hands and holds](#hands-and-holds). Under `group` it may name the light entity that holds its lamps, a bridge's room or
zone or a light group: a toggle or a step with an amount that reaches the whole room goes to it in one call; see
[Commands](#commands). With `shadow: true` the room is decided and recorded and sent nothing; see [Shadow](#shadow).

Every look names its `lamps`, the address it changes; a look of values may leave them out and then sets the lamps
its wish names. More fields, all optional:

- `transition`: seconds, for a scene or values.
- `split`: whether the look may be sent lamp by lamp. True for values, false for the others; never true for action
  calls. This version sends a scene or a preset whole even where its table says it may be split.
- `again`: whether the look may be sent again, for example to a lamp that comes back. True unless set false. A look
  that goes out whole and may not go again is sent once for all its lamps, also those Home Assistant could not reach
  and those of a stream it passed beside. Where it wins again without being sent, a level the engine still owes a lamp
  (`keep_level`) goes out all the same.

A source row names the `slots` the source may wish in and, optionally, under `regardless`, the commands of the
source that act on a lamp whatever slot holds it (`step`, `toggle`, `recall`, `signal`), a stream's included; see
[Commands](#commands). Under `over_stream` it names the looks of its wishes that win on a lamp a stream holds, and a
stream's source names under `beside` the technologies whose lamps let a look that goes out whole pass while its
stream runs on them; see [Streams](#streams).

A step row names its `amount`: a brightness of 1 to 255 or a percent of full brightness, either for every lamp or
per technology, the integration that provides the lamp (`hue`, `wled`, ...), with `default` for the rest. A step down
reaches the lit lamps of its address; a step up reaches the lit lamps, or all of them with `up: all`. A step down
leaves at least the `floor`, 1 unless set; 0 lets it go off.

An uptime row names, for a room or a set, a `sensor` whose state is its lamps' uptime in seconds, for lamps that can
reboot while Home Assistant keeps them available. Name a sensor that reads the device itself: an integration's own
boot time can move without a reboot.

A control row names a press: the control's `event` entity and the kind of `press`, its event type. It names what the
press causes, a `look` on `lamps`, with the `source` and `slot` of the hold it takes; who carries it out, the
control's own `bridge` or the `engine`; whether a `card` asks the same press; and, under `hold`, the room's
`presence` sensor and the time the room must read nobody, `clear`, before the hold ends. A row without `hold` takes
none. The hold covers the row's `lamps`, or the part of them that `held` names. See [Hands and holds](#hands-and-holds).

YAML reads `on`, `off`, `yes` and `no` as true or false: quote a name such as `"off"`.

### Checks

The engine checks the tables whole when it sets up and at each reload. If any check fails, it refuses them with
every reason, each naming the file and the entry: at setup the engine does not start; at a reload the action fails
and the last good tables stay. Among the checks:

- no key stands twice in one mapping of a file;
- every section is one of the eight, every name is a name, and a name stands in one file only;
- a lamp is a `light` entity in one room; a set's lamps stand in rooms; no set has a room's name;
- a room's group is a `light` entity, no lamp, and the group of one room only;
- a room's light state stands once, its slot is a slot and its `while` a template;
- a `hand_off`'s `lamps` are lamps of its room, and what it or a control row holds under `held` are lamps of its
  `lamps`; a control row with `held` takes a hold, and its look can go to that part alone;
- every slot stands once, and every slot a source names is a slot; a source's `regardless` names commands, its
  `over_stream` looks and its `beside` technologies by their names;
- a look is exactly one kind, with that kind's fields; its `lamps` is a room or a set, not a lamp's entity; values
  set a whole lamp;
- an action call names its action under `action`, not by a template, and its templates compile;
- a step names at least one amount, its amounts are amounts and its technologies names;
- an uptime row's address is a room or a set, and its sensor a `sensor` entity;
- a control is an `event` entity, never a sensor; a press is text, not true or false, and stands in one row; a
  row's look, lamps, source and slot could be a wish, and its hold's presence is a `binary_sensor` and its clear time
  above zero.

Whether a scene, a select or an action exists in Home Assistant is not checked when the tables load: that can change
while Home Assistant runs. It is checked at each send (see [Sending](#sending)).

## Wishes

A rule hands the engine a wish with the action `tyc_lightdesk.wish` and gets its id back:

```yaml
action: tyc_lightdesk.wish
data:
  slot: rule
  look: warm_low
  address: stairs
  source: stairs_motion
  while: "{% raw %}{{ is_state('binary_sensor.stairs_occupied', 'on') }}{% endraw %}" # or until: a time; or neither
response_variable: wish # wish.id
```

A script or an automation renders the templates in its action's data before the engine sees them: hand `while` inside
`{% raw %}` and `{% endraw %}`, so that the engine gets the template and not its value. A `while` without a
template in it is refused.

The engine refuses a wish its tables cannot take and says why: a slot, a source or a look it does not know, a slot
the source may not use, an address that is no room or set (a single lamp's entity among them), an address the look
does not change, a part of a look that goes out whole, an end that has passed. `tyc_lightdesk.release` with the id
ends the wish; an id the engine does not hold answers `unknown id`.

On each lamp the wish of the highest slot wins. Inside a slot a standing wish beats a background one, and the newer
wish beats the older. A source holds one wish per slot: its next wish there replaces the last. A wish that loses on a
lamp waits there and shows again when the winners above it end, as long as its own end has not come. A look that
goes out whole is sent only when its wish wins on all its lamps.

The engine sends a lamp the look of its winner when the winner changes. When the last wish on a lamp ends, the lamp
gets nothing: it goes off only by a wish for off. Each send waits in its target's queue and is checked when it leaves
it: it goes only to the lamps on which its wish still wins.

A wish may keep the level (`keep_level: true`): before its look's first call, the engine stores the lamp's
brightness (on a WLED board, its coordinator's master brightness whether lit or dark, otherwise a lit lamp's
attribute), and gives it back as a persisted pending restore when the wish ends and a look without an explicit level
wins, surviving stream reservations, restarts, refused writes and winner changes, and waiting while no wish wins. On a
WLED board the restore writes master brightness directly (with explicit off for an off target or a board that is
dark then, so that the restore lights no board, keeping segment brightness and playlists intact); on any other lamp
it goes only while the lamp is on then, not to a lamp that is off then (after a wish for off, a lamp that a scene
lights and that reports lit only later keeps the scene's level). An explicit brightness in a winning look, action,
step or hand (during or after the wish) supersedes it. A level a lamp reports from outside is a hand's unless an
engine call to the lamp is on its way then; a send that only waits in its queue has sent nothing. On a lamp an
uptime row watches, it counts as a hand's at that sensor's next reading that does not fall, or after 60 seconds
without one: a board that reboots lit may report its boot level before its uptime falls, and keeps what it owes. No
restore goes to the lamp meanwhile. Where the uptime falls first, the next unexpected level within 60 seconds is the
boot level; and a level a lamp comes back from unavailable with is its own, not a hand's.

The wishes are stored at every change. After a restart the same wishes win and no lamp gets a call; a wish whose
time passed meanwhile, or whose condition no longer holds once Home Assistant has started, ends then. A reload of
the tables drops the wishes they no longer take and sends only where a winner changed.

## Commands

A step, a toggle, a recall or a signal is a command, not a wish: it is sent once, and nothing holds the lamps after it.

```yaml
action: tyc_lightdesk.command
data:
  action: step # step, toggle, recall or signal
  step: quarter # a row of the steps table
  direction: down
  amount: 3 # optional: the caller's percent, sent relative
  address: library
  source: wall_dimmer
```

The engine answers with the command's id, `{"result": "queued", "id": ...}`, and logs what became of it under that
id: sent, dropped with the reason, or expired.

A command is split by target and waits in the targets' queues, ahead of the wishes' sends there, and is checked when
it leaves a queue. It expires when it has waited longer than its `limit` (30 seconds unless set). It is dropped when
its address, look or step row is no longer in the tables, or, with `check: lit`, when no lamp of its address is lit
then; `lit` is a step's default. A command waits for each older command that names one of its lamps, on whichever
targets. A command is not stored: after a restart it is not sent.

A command acts only on the lamps of its address where no wish of a slot above its source's highest slot wins; it is
dropped when that leaves none, and a recall of a look that goes out whole is dropped when a higher slot holds part
of it. A command that the source's row names under `regardless` acts on every lamp of its address.

- `step`: each lamp's brightness changes by its row's amount for the lamp's technology. With an `amount` (1 to 100),
  the caller's percent of full brightness goes out instead as a relative step, `brightness_step_pct`, and Home
  Assistant works each level out from what the light shows; the row then says only which lamps a step up reaches, its
  amounts and floor do not apply, and a light the step leaves without brightness goes off. A knob that knows how far
  it was turned hands its turn so.
- `toggle`: the lit lamps of the address go off; if none is lit, all of them go on. Which of the two is decided once,
  when its first part leaves its queue.

A toggle, or a step with an amount, whose address is a room that names its `group` goes to the group in one call where
it reaches the whole room: no lamp of the room is held by a higher slot, the call reaches each lamp of it that Home
Assistant can reach (a step down reaches the lit ones, so all of them must be lit), and the group reports exactly the
room's lamps as its members (its `entity_id` attribute, as a bridge's room and a light group give it). A toggle then
goes out as Home Assistant's `light.toggle` of the group, which switches the group off while a lamp of it is lit and
on otherwise; a step as `light.turn_on` of the group with `brightness_step_pct`, which Home Assistant works out from
the group's level. Otherwise the command goes to the lamps by name, as above. Such a command waits on the targets of
the group and of the room's lamps together.
- `recall`: sends its `look` once.
- `signal`: each lamp blinks `blinks` times (3 unless set) of `period` seconds (1 unless set) against what it shows,
  then shows what it showed. A higher slot that takes one of its lamps meanwhile ends the blinking.

## Sending

Every send waits on a target: the integration entry its entity belongs to, such as a Hue bridge, a WLED board or a
Zigbee network, or the entity itself where it belongs to none. Each target has its own queue, worked off one send at
a time, so that a target that does not answer costs no other target its call. A command goes ahead of the sends that
wait on its target, so that a press is not kept behind a run of sends to many lamps.

- Values go out lamp by lamp, each lamp in its target's queue. A scene, a preset or a look of action calls goes out
  whole, in the queue of its scene's or select's target, or of its lamps' targets together: such a send starts
  once all of those targets are free, and holds none of them up while it waits.
- A Hue scene that its look marks `dynamic` (`true` or `false`) is recalled with Hue's action `hue.activate_scene` and
  that `dynamic` boolean, and without a speed; any other scene (or a non-Hue scene) with `scene.turn_on`. A preset is
  selected by its option.
- Each send's answer is read: a call that raises is refused, a call whose action answers with a `status` of 400 or
  more (such as `rest_command`) is refused, and a call that takes longer than 10 seconds has no answer and is
  stopped. A look that calls a longer script starts it with `script.turn_on`, which answers at once. A lamp
  counts as shown only when its send was answered as sent, or its look may not go again and its last call got no answer. Otherwise
  no look counts as shown on it, and it gets the look at the engine's next decision, or by itself 5 seconds later.
  Repeated refusals back off, and after five retries (about 80 seconds) the look is not tried again until a lamp of its
  target or its scene or select comes back or changes, another look went out to its lamps, or the tables are reloaded.
  A lamp of it that is changed from outside or by a command ends the retries at once: the change stays. The engine keeps each target's last send, its time and its answer. A look's action calls stop at the
  first that is refused, and a template in their data that cannot be worked out at the send refuses it; a command's
  calls are each made, so that a lamp that refuses keeps no other from it.
- A scene or a select that Home Assistant no longer has, a preset's option the select no longer offers, or an action
  it no longer has: the look is gone. Nothing is sent for it, the engine names it, and the lamps keep what they show.
  When the scene or the select comes back, or the select offers the option again, the look goes out.
- A lamp that Home Assistant cannot reach is not sent to, and no look is sent again for it meanwhile. When it comes
  back from unavailable, also by way of unknown, or when its uptime falls, it gets the look that wins on it then:
  alone where the look goes out lamp by lamp, and a look that goes out whole again whole. Not a look that may not be
  sent again, and never a command. A lamp whose integration only
  starts, its state restored from before, does not count as come back; a look that won on it meanwhile goes out. An
  uptime sensor that reads no number keeps its last reading, also over a reload.
- A command is dropped where its look is gone, or where Home Assistant cannot reach its lamps or its scene or select.

## Hands and holds

A hand is a row of the control table. A press is a new event of the row's control and kind. No press is: the state
an event entity gets when Home Assistant starts, an event given back after the control was unavailable, an event from
before the engine watched the control (a control a reload adds is watched from the reload), and the same event again,
also across a reload. The first new event after the control was unavailable is a press. An event's time without a
time zone is read in Home Assistant's.
A sensor is never a hand, and neither is a lamp that an app or a slider changes.

At a press the engine sends the row's look as a recall where the row says `by: engine`; where the control's bridge
carries the press out itself, the engine sends nothing. When the row takes a hold, the engine waits up to 5 seconds for
the lamps' report: when every lamp it can reach reports off for a look of values that switch off, or on for any other
look, the hold starts. Where the bridge carries the press out, only a report after the press counts, also one of what a
lamp showed already: what the lamps showed before the press confirms nothing. Where the engine does, it waits until its
recall ran on every target, and a recall that was dropped, expired or not sent everywhere takes no hold. A target none
of whose lamps Home Assistant can reach is left out, as its lamps are left out of the report: the hold starts once the
other lamps confirm the press, and covers the lamps that are away too, which get its look when they come back. A recall
of which no part went out takes no hold. A lamp that stays silent after the engine's recall, such as one that follows
another box's stream, does not undo the press: after the 5 seconds the hold starts if at least one lamp shows what the
row causes and nobody turned a lamp to something else since. Where the bridge carries the press out, a silent lamp costs
the hold, unless a running stream drives it: a lamp of a reservation's own address, not one the reservation only
darkens, once its player answered that the stream runs. Such a lamp only delays the hold to the end of the 5 seconds,
and a lamp that shows what the row causes must have reported after the press. What a running stream does to a lamp it
drives meanwhile is nobody's turn, also where the lamp reported what the row causes and its stream lights it again. In a
room in `shadow` nothing went out, so a silent lamp keeps the hold away. The wait does not know a look's `transition`:
keep it below 5 seconds in a row that takes a hold. A hold is a wish of the row's source in the row's slot, for the
row's look on the row's lamps; the lamps that reported it count as showing it where the hold wins on them, so nothing is
sent to them. A press that the lamps do not confirm in time, such as a short press with which the bridge steps to its
next scene, takes no hold. A reload meanwhile ends the wait: such a press takes no hold.

A row's press is a recall of its look. A row cannot yet step or toggle, and a look that is no values counts as one
that lights its lamps.

A card asks a row's press with `tyc_lightdesk.press`, where the row says `card: true`. It counts as a press of the
control: the engine sends the row's look, and the press takes the same hold.

```yaml
action: tyc_lightdesk.press
data:
  control: stairs_off
```

A hold may cover a part of the lamps: `held` names it, in a control row or in a room's `hand_off`. The press switches
all of the row's `lamps`, and all of them confirm it; the hold is a wish on the lamps of `held` alone, so a rule may
light the others again.

A room's `hand_off` starts a hold where no control was pressed: an app or a voice assistant switched the lamps off. It
starts when a lamp of its `lamps` (the room unless set) reports off and every one of them that Home Assistant can reach
is off then, whatever the room's other lamps show. A hold of the row that stands on its lamps goes on, and none starts
while a press that names one of its `lamps` waits for its report. Nor does one start while a stream's reservation holds
one of its `lamps` dark: that lamp is dark for the stream, so no hand switched the room off, whoever switched the last
lit lamp off, a person in Home Assistant too. An off at a control still takes its row's hold.

```yaml
rooms:
  library:
    lamps: [light.library_ceiling, light.library_reading, light.library_shelf]
    hand_off:
      lamps: reading_corner # optional: the lamps whose off counts, here also while the ceiling is lit
      held: reading_lamp # optional: the part of them that the hold covers
      slot: hand
      source: wall_dimmer
      look: "off"
      presence: binary_sensor.library_presence
      clear: {minutes: 10}
```

No hand's off is one that an automation's context names, unless a person called it, nor one that comes within 10 seconds
of an off call to the same lamp by the engine, by a rule or, in shadow, one the engine would have made. The lamp that
reports off last decides: after a rule's off of one lamp, an app's off of the others starts the hold; after an app's off
of some lamps, a rule's off of the last lit one starts none. Nor is the off of a stream's lamp within 10 seconds of that
stream's end a hand's: a bridge ends its stream by switching the lamps off itself, with no sender. A `light.turn_off`
that a look's script sends is the engine's own too, at once or minutes later, however the look starts the script; a
person's own call of the same script stays a person's. The engine knows such an off where it names the lamps, a group or
a bridge's room that holds them, their device or their area. It does not know `entity_id: all`, `label_id` or
`floor_id`, nor a script that calls `light.toggle` or sets a brightness of 0: there the lamps' report may start a hold.

For an off of the engine or of a look's script with a `transition`, the 10 seconds count from the end of the
transition, or from the engine's next call that lights the lamp. Once one of the lamps whose off starts the hold comes
on or gets brighter, or where the call is refused, they count from the call, as they always do for a rule's own off. So
they do for an off that a script sends after 256 further calls of the engine: by then the engine no longer knows the
script for its own.

A hold's end is a time, stored with it. While the room's presence sensor reads someone, the hold has none; when it
reads nobody, the end is `clear` from then; when it reads someone again, the end goes. Another reading, such as
unavailable, changes nothing. At a start, a hold whose end passed is over, and every other hold reads the room:
someone, and it has no end; nobody, and a hold whose end is to come keeps it, while a hold without an end ends `clear`
after the start.

A room's `hand_off` with `until_lit: true` ends once the room is lit again: when a lamp of its `lamps` that was off
reports on, whoever lit it, every hold on these lamps is over. A lamp that comes back lit from unavailable ends none: it
gets the hold's look, as every lamp that comes back gets the look that wins on it. Nor does the blink of a `signal`.

## A room that follows presence

A room's `follow` row is its rule: the room is lit while someone is read in it, and goes dark its time after.

```yaml
rooms:
  stairs:
    lamps: [light.stairs_upper, light.stairs_lower]
    follow:
      slot: rule
      source: stairs_motion
      starts: [binary_sensor.stairs_motion, binary_sensor.stairs_door] # turning on, each lights the dark stairs
      presence: binary_sensor.stairs_presence # who is read on them
      look: "{{ states('input_select.stairs_tier') }}" # a look's name, or a template that gives one
      clear: "{{ 60 if is_state('input_select.stairs_tier', 'night') else 195 }}" # seconds, or a time such as {minutes: 3}
      "off": "off" # the look the engine recalls at the stairs' end
      hands: [event.stairs_knob] # optional: controls whose press hands the stairs back
      unless: binary_sensor.stairs_show # optional: while on, no start lights the stairs
      arrive: true # optional: the look's coming is a start where the stairs read someone
```

A start is one of the `starts` sensors going from off to on. It times the room, and in a dark room that the engine can
reach it hands the row's wish, of the row's source in the row's slot, for the look the row gave last. A lit room keeps
what it shows. A start does neither where the look is none, `unless` reads on or a higher slot holds a lamp of the
room: nothing is timed, and no wish waits under a hold or a stream. With `arrive`, a look that comes after none is a
start where `presence` reads on.

A `look` that names no look for the room, such as `none`, lets the row rest: no start lights or times the room, and
the row's wish ends. A template that cannot be read says nothing: while it fails, or an entity it reads is unavailable
or unknown, as when a home reloads its templates, the row keeps the look it gave last. No wish ends for it, no end
moves, and its return is no start.

A timed room has one end, a time that is stored: `clear` after the start, read then. Two things time a room: a start,
and a start of Home Assistant that finds no end to come and the room lit, or none of its lamps with a reading yet. A
lamp has a reading while it is on or off; unavailable and unknown are none. A lamp that loses its reading, or gets one
back, is neither switched on nor off, whatever it reads then: it times nothing, ends nothing and untimes nothing, alone
or with every lamp of the room, as when a bridge is away and comes back. Nor does a lamp lit from an app or at the wall
time a room, a signal's blink, or a sensor that only changes. While a room is timed, each turn on or off of one of the
row's sensors counts its time anew; a sensor that loses its reading, or gets one back, moves nothing. A `clear` that
cannot be read is the time read last, and a minute where none was read since Home Assistant started: timing a room
always sets an end.

A dark room without the row's wish is timed no longer: nothing is left to switch off, and what a hand lights there
later is not the end's. A room is dark where every lamp that has a reading is off. The engine reads this when a lamp of
the room is switched off, when the row's wish ends or a start's wish is refused, at a start of Home Assistant and after
a reload of the tables. Lamps that lose their reading or come back dark untime nothing: an end that stands then reads
the room when it comes, and is gone where the room is dark.

At the end the engine reads `presence`. Where it reads on, is unavailable or unknown, or is no entity of Home
Assistant, the time counts again. Where it reads off, the row's wish is over, and the engine recalls the row's `off` on
the room, as a command of the row's source, where a lamp is lit; the room is timed no longer. Where none of the room's
lamps has a reading the off would find no lamp: the time counts again, so a room that comes back lit goes dark at the
end that runs, within the row's time. It is the engine's own off, so the room's `hand_off` takes no hold. A row that
rests keeps a running end: a room still lit at it goes dark.

The row's wish ends when a lamp of the room is switched off and no lamp that has a reading is lit, whoever switched it;
when a control under `hands` has a new event; when the look reads none; and at the room's end, also where no lamp took
the look. Its end sends nothing. A lamp without a reading neither keeps the wish nor ends it: lamps that only drop out
end none, an off beside a lamp that is away ends it, and a lamp that was unavailable and comes back while the wish
stands gets the look again, lit or dark. The engine reads each lamp's report as it comes: a look that lights other
lamps than the look before it may leave every lamp off for a moment, and that moment ends the wish and is an off for
the room's `hand_off`. The `off` is a look's name, not a template.

The row's wish always has an end. A wish that a rule hands with the row's source in the row's slot is the row's wish
and ends the same way: a rule may renew the look that way while the room is lit. Handed for a room that is not timed,
it times the room; handed while the row rests, it is refused.

At a start of Home Assistant the engine reads each row again. The row's wish is over where the row rests; where the
room is dark; where a control under `hands` shows an event newer than the wish, a press while Home Assistant started;
and where the room's end passed while Home Assistant was down and no lamp is lit. A wish whose end is to come stays
while no lamp has a reading yet. A start makes the row's wish for a room that is dark; one none of whose lamps has a
reading is timed and gets no wish.

After a reload of the tables the row's wish is over where the row rests and where a hand was pressed since the wish
began. A row that went, or that has another source, takes its wish and its end with it, and a row that came takes a
standing wish of its source as its own and times its room. A row whose look cannot be read at the reload keeps the look
it gave last only where the tables still have it for the room.

The room's holder names the row under `follow`: its source, the look it gave last and the room's end.

## Streams

A stream drives its lamps itself, frame by frame. Its player reserves them before its first frame, for one session
and one arm, and gets the reservation's id back, with the lamps a higher slot holds:

```yaml
action: tyc_lightdesk.reserve
data:
  source: show_player
  session: "2041"
  arm: "7"
  address: show_area
  darken: library # optional: the lamps outside the stream that go dark meanwhile
  keep: true # optional: what the darkened lamps show now is given back at the release
response_variable: reserved # result: reserved, id, and waits: the lamps a higher slot holds, and by whom
```

The reservation holds its lamps in its source's highest slot, as a wish does, and the engine sends them nothing: no
automatic send and no command, unless the source's row names the command under `regardless`. The lamps it darkens get an
off and stay reserved; an off that is refused or gets no answer is tried again by itself, as often and as late as a look
is (see [Sending](#sending)), also where the lamp is changed from outside meanwhile, and a darkened lamp Home Assistant
cannot reach gets it when it comes back. A wish of a look that the source's row names under `over_stream` wins on them
all the same, and a recall of such a look, a press's included, reaches them too. A new arm of the same source replaces
the reservation of the arm before; the lamps of that arm stay reserved until an answer for the new arm settles it. The
reservation is stored and kept over a restart, and over a reload whose tables still take its source and its addresses.

The player's answers for that session and arm come with `tyc_lightdesk.released`:

```yaml
action: tyc_lightdesk.released
data:
  source: show_player
  session: "2041"
  arm: "7"
  armed: false # the stream stopped
```

- `armed: false`: the stream stopped. Each of its lamps gets the look that wins on it then, once, unless the look may
  not be sent again; no picture of before the stream is given back. A darkened lamp whose picture the reservation kept
  gets that picture back instead, while the reservation's off went out to it and the wish that won on it at the reserve
  wins again. It gets the picture back too where no wish won at the reserve, or that wish ended meanwhile and its look
  may not go again, as long as nothing came for the lamp since: no wish, no command, no off at a control, and it is
  still dark. A change of the lamp from an app is none of these: a darkened lamp that someone lit and switched off
  again meanwhile gets its picture back. Another stream's reservation that held the lamp at the reserve is no wish: the
  picture comes back where that stream has let go by then. Where it still holds the lamp then, the picture is dropped,
  and does not come back when it lets go later. Where that wish's look goes out whole to other lamps, the picture
  follows it; a picture the lamp refuses gives way to that look. Where that look may not go again, or nothing wins, a
  refused picture is tried again as a look is, and an unavailable lamp gets it when it comes back; the pictures are
  stored until then. A stored picture that lost its state is dropped at a start, with a line in the log.
  `restore: false` declines them.
- `armed: true`: the stream runs; the lamps of the arm before come back.
- No `armed`, or one that is not true or false: unknown, never stopped. The lamps stay reserved, and the engine says
  for each wish which lamps wait for the stream and why.
- An answer for another session or arm than the reservation's changes nothing, also one that arrives late.

A look that goes out whole waits while a stream holds one of its lamps. While a stream runs, its lamps of a
technology its row names under `beside` (the integration that provides the lamp) do not hold such a look back: the
device ignores the look there, so the look goes out to its other lamps. The same holds for a command's recall. When
the stream stops, its lamps get such a look like any other, and the look goes out whole again; one that may not go
again does not.

## What the engine says

Each room of the tables has three entities, made at setup and again at each reload:

- `sensor.<room>_light_state`: the first of the room's light states that holds, the one value a rule reads; unknown
  where none holds or the room names none.
- `sensor.<room>_light_holder`: the sources that win on the room's lamps, in the order of the lamps. Its attributes
  give per lamp the winning wish's or reservation's id, slot and source (plus a winning wish's look, stored `until`
  end, `presence` and `clear`); per wish that waits on a lamp of the room, its source, its look and per lamp why; the
  looks that are gone; whether the room is in shadow; under `sources`, per source that wins on a lamp of the room, the
  number of its `lamps` and its `looks` (a stream has none); and under `holds` each hold on a lamp of the room, also
  one that a higher slot keeps waiting, with its `source`, its `start` and its `end` (none while the room reads
  someone). `sources` and `holds` are always whole. The rest says less only where it would pass what the recorder's
  limit of 16 KB leaves beside them: first the number of lamps a wish waits on, then no `lamps`, then the number of
  waits and gone looks. Only sources and holds that pass 16 KB by themselves, more than eighty of each at once in one
  room, would keep the recorder from storing the attributes.
- `sensor.<room>_light_sent`: the time of the last send to the room's lamps. Its attributes give per target (by the
  title of its integration entry, and its id where two share a title) the last send to the room's lamps: its time,
  its calls, its answer, why, and what it was for. Where they would grow past 8 KB, they keep the latest sends.

The engine keeps a record of its own of the last 2000 sends, calls not sent in shadow, observed outside service calls
targeting shadow rooms and deduplicated reports of lamps in shadow, with the count of evicted entries and active
wishes; a send's entry gives each call's data and the look it was for, and a wish's entry when it `started`, by Home
Assistant's clock. A wish keeps its start over a restart; a source's next wish in the slot has its own.
The action `tyc_lightdesk.record` gives it (and clears it when `clear: true` is passed), and with a `room` that room's
entries, its whole holder and its sent record:

```yaml
action: tyc_lightdesk.record
data:
  room: library
response_variable: record
```

## Shadow

A room in shadow is decided as any other: its winners, its waits, its holds and its light state are worked out, and
its entities show them. Nothing is sent to its lamps: the engine records each call it would have sent, with its
time, its target and what it was for, and beside it what the room's lamps report. A call to lamps by name goes to
the lamps of other rooms without those in shadow. A look that goes out whole (a scene, a preset, action calls) and
reaches a lamp in shadow goes to none of its lamps, and is recorded for all of them. What the engine would have sent
counts as shown in the room in shadow, so that a room that leaves shadow by a reload gets no call until a winner
changes; a look held back whole goes out to all its lamps once none of them is in shadow.

A press of a control row in shadow takes its hold as anywhere, with one exception: where a lamp reports what the
engine would have sent it for a wish within the last 5 seconds while its room is in shadow, the report confirms no
press. A recall the engine
carries out for a press and records in shadow counts as sent.

Shadow is a field of the room's row, so a reload moves a room into shadow or out of it.

## Requirements and tests

The requirements are in [`openspec/`](openspec/). The tests start a Home Assistant of their own for each case, in Home
Assistant's image, offline. Run the pipeline's jobs from the repository root as the workflow runs them:

```sh
uvx ruff@0.17.7 check . && uvx ruff@0.17.7 format --check .
npx --yes @fission-ai/openspec@2.4.1 validate --all --strict
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$PWD:/repo:ro" -w /repo \
  --entrypoint python ghcr.io/home-assistant/home-assistant:2026.12.2 -m unittest discover -s tests -v
```

## Licence

Apache 2.0, see [`LICENSE`](LICENSE).
