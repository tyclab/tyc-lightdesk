# Lightdesk

A light engine for Home Assistant. A home's rules hand it wishes; it decides per lamp which wish wins, sends it, and
says what it decided, what waits and what it sent. It knows no home: the rooms, lamps, slots, sources and looks are
the home's own tables, a folder of YAML files.

Status: under construction. This version loads and checks its tables; it takes no wish and sends nothing yet. What
the engine shall do is written in [`openspec/changes/add-light-engine/`](openspec/changes/add-light-engine/).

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

## Tables

The engine reads every `*.yaml` file directly in its folder, in name order. Each file holds one or more of five
sections. A section may be split over several files, but a name may stand in only one; `slots` stands in one file.

The example below is the made-up home of the tests.

```yaml
# Rooms and their lamps. A lamp is a `light` entity and stands in one room.
rooms:
  library:
    lamps: [light.library_ceiling, light.library_reading, light.library_shelf]
  atelier:
    lamps: [light.atelier_board, light.atelier_bench]
  stairs:
    lamps: [light.stairs_upper, light.stairs_lower]

# Further sets of lamps, across rooms if need be.
sets:
  reading_corner: [light.library_reading, light.library_shelf]
  show_area: [light.library_shelf, light.atelier_board]
  board: [light.atelier_board] # a set may hold one lamp
  reading_lamp: [light.library_reading]

# The slots, highest first. On a lamp, a wish of a higher slot wins.
slots: [alarm, away, stream, hand, rule]

# Who may wish, and in which slots.
sources:
  smoke_alarm: {slots: [alarm]}
  away_mode: {slots: [away]}
  show_player: {slots: [stream]}
  wall_dimmer: {slots: [hand]}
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

Every look names its `lamps`, the address it changes; a look of values may leave them out and then sets the lamps
its wish names. More fields, all optional:

- `transition`: seconds, for a scene or values.
- `split`: whether the look may be sent lamp by lamp. True for values, false for the others; never true for action
  calls.
- `again`: whether the look may be sent again, for example to a lamp that comes back. True unless set false.

YAML reads `on`, `off`, `yes` and `no` as true or false: quote a name such as `"off"`.

### Checks

The engine checks the tables whole when it sets up and at each reload. If any check fails, it refuses them with
every reason, each naming the file and the entry: at setup the engine does not start; at a reload the action fails
and the last good tables stay. Among the checks:

- no key stands twice in one mapping of a file;
- every section is one of the five, every name is a name, and a name stands in one file only;
- a lamp is a `light` entity in one room; a set's lamps stand in rooms; no set has a room's name;
- every slot stands once, and every slot a source names is a slot;
- a look is exactly one kind, with that kind's fields; its `lamps` is a room or a set, not a lamp's entity; values
  set a whole lamp;
- an action call is an action, and its templates compile.

Whether a scene, a select or an action exists in Home Assistant is not checked when the tables load: that can change
while Home Assistant runs.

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
