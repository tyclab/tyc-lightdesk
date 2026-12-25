"""The tables: loaded from one folder, checked whole, reloaded by the engine's own action, the last good ones kept."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

import probatio
from homeassistant import auth
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.template import Template

from custom_components.tyc_lightdesk import DATA
from custom_components.tyc_lightdesk.tables import check, read_folder
from harness import DOMAIN, EngineCase

EXAMPLE = Path(__file__).parent / "homes" / "example"


# Each mistake: the file it is written to (replacing the example's file of that name, or a new one), its text, and
# a part of the reason the engine must give.
def control(**change: str | None) -> str:
    """more.yaml with one row of the control table: a second button of the stairs' dimmer, with `change`; None leaves
    a key out."""
    row = {
        "event": "event.stairs_dimmer_button_2",
        "press": "short_release",
        "look": '"off"',
        "lamps": "stairs",
        "source": "wall_dimmer",
        "slot": "hand",
        "by": "bridge",
        "hold": "{presence: binary_sensor.stairs_presence, clear: 60}",
    } | change
    return "controls:\n  stairs_up:\n" + "".join(
        f"    {key}: {value}\n" for key, value in row.items() if value is not None
    )


def cellar(*keys: str) -> str:
    """more.yaml with a cellar of three lamps, two of its sets, one that leaves it, and a hand_off with `keys`."""
    return (
        "rooms:\n  cellar:\n    lamps: [light.cellar_left, light.cellar_right, light.cellar_door]\n"
        "    hand_off: {slot: hand, source: wall_dimmer, look: 'off', presence: binary_sensor.cellar_presence, "
        f"{', '.join(('clear: 60', *keys))}}}\n"
        "sets:\n  cellar_left: [light.cellar_left]\n  cellar_pair: [light.cellar_left, light.cellar_right]\n"
        "  cellar_and_board: [light.cellar_left, light.atelier_board]\n"
    )


def attic(**change: str | None) -> str:
    """more.yaml with an attic of one lamp and its rule row, with `change`; None leaves a key out."""
    row = {
        "slot": "rule",
        "source": "dusk_rule",
        "starts": "[binary_sensor.attic_motion]",
        "presence": "binary_sensor.attic_presence",
        "look": "warm_low",
        "clear": "60",
        '"off"': '"off"',
    } | change
    return "rooms:\n  attic:\n    lamps: [light.attic]\n    follow:\n" + "".join(
        f"      {key}: {value}\n" for key, value in row.items() if value is not None
    )


MISTAKES = {
    "a rule row whose source is none": (
        "more.yaml",
        attic(source="nobody"),
        "more.yaml: rooms.attic.follow.source: 'nobody' is no source",
    ),
    "a rule row whose source may not wish in its slot": (
        "more.yaml",
        attic(slot="hand"),
        "more.yaml: rooms.attic.follow: source dusk_rule may not wish in slot hand",
    ),
    "a rule row whose look is none": (
        "more.yaml",
        attic(look="candle"),
        "more.yaml: rooms.attic.follow.look: 'candle' is no look",
    ),
    "a rule row whose off is none": (
        "more.yaml",
        attic(**{'"off"': "dark"}),
        "more.yaml: rooms.attic.follow.off: 'dark' is no look",
    ),
    "a rule row whose off is a template": (
        "more.yaml",
        attic(**{'"off"': "\"{{ 'off' }}\""}),
        "more.yaml: rooms.attic.follow.off: the off is a look's name, not a template",
    ),
    "a rule row whose look changes other lamps": (
        "more.yaml",
        attic(look="library_dusk"),
        "more.yaml: rooms.attic.follow.look: look library_dusk changes library, which does not hold all of attic",
    ),
    "a rule row without a time": (
        "more.yaml",
        attic(clear="0"),
        "more.yaml: rooms.attic.follow.clear: a room's clear time is above zero",
    ),
    "a rule row started by a lamp": (
        "more.yaml",
        attic(starts="[light.attic]"),
        "more.yaml: rooms.attic.follow.starts",
    ),
    "two rule rows of one source": (
        "more.yaml",
        attic() + "  cellar:\n    lamps: [light.cellar]\n    follow:\n      slot: rule\n      source: dusk_rule\n"
        "      starts: [binary_sensor.cellar_motion]\n      presence: binary_sensor.cellar_presence\n"
        '      look: warm_low\n      clear: 60\n      "off": "off"\n',
        "more.yaml: rooms.cellar.follow: source dusk_rule follows rooms.attic in slot rule already",
    ),
    "a look names no address": (
        "looks.yaml",
        "looks:\n  dusk:\n    lamps: nowhere\n    scene: scene.library_dusk\n",
        "looks.yaml: looks.dusk.lamps: no room or set is named 'nowhere'",
    ),
    "a single lamp's entity is no address": (
        "looks.yaml",
        "looks:\n  glow:\n    lamps: light.atelier_bench\n    scene: scene.atelier_glow\n",
        "looks.yaml: looks.glow.lamps: 'light.atelier_bench' is a lamp's entity, no address: name a set that holds it",
    ),
    "values on without a colour": (
        "looks.yaml",
        "looks:\n  dim:\n    values: {state: on, brightness: 20}\n",
        "looks.yaml: looks.dim.values: values that are on need exactly one colour",
    ),
    "values on with two colours": (
        "looks.yaml",
        "looks:\n  dim:\n    values: {state: on, brightness: 20, rgb_color: [1, 2, 3], color_temp_kelvin: 2700}\n",
        "looks.dim.values: values that are on need exactly one colour",
    ),
    "values on without a brightness": (
        "looks.yaml",
        "looks:\n  dim:\n    values: {state: on, rgb_color: [1, 2, 3]}\n",
        "looks.dim.values: values that are on need a brightness",
    ),
    "values off with a brightness": (
        "looks.yaml",
        "looks:\n  dark:\n    values: {state: off, brightness: 20}\n",
        "looks.dark.values: values that are off take no brightness and no colour",
    ),
    "a brightness out of range": (
        "looks.yaml",
        "looks:\n  dim:\n    values: {state: on, brightness: 300, rgb_color: [1, 2, 3]}\n",
        "looks.dim.values.brightness:",
    ),
    "two kinds in one look": (
        "looks.yaml",
        "looks:\n  both:\n    lamps: library\n    scene: scene.library_dusk\n    values: {state: off}\n",
        "looks.both: a look is one of scene, preset, values and actions",
    ),
    "a look of no kind": (
        "looks.yaml",
        "looks:\n  empty:\n    lamps: library\n",
        "looks.empty: a look is one of scene, preset, values and actions",
    ),
    "a scene without its lamps": (
        "looks.yaml",
        "looks:\n  dusk:\n    scene: scene.library_dusk\n",
        "looks.dusk: a look of scene names its lamps",
    ),
    "a scene that is no scene entity": (
        "looks.yaml",
        "looks:\n  dusk:\n    lamps: library\n    scene: light.library_ceiling\n",
        "looks.dusk.scene:",
    ),
    "a preset without its option": (
        "looks.yaml",
        "looks:\n  tide:\n    lamps: board\n    preset: {select: select.atelier_board_preset}\n",
        "looks.tide.preset.option:",
    ),
    "dynamic on values": (
        "looks.yaml",
        "looks:\n  dark:\n    values: {state: off}\n    dynamic: true\n",
        "looks.dark.dynamic: only a scene is dynamic",
    ),
    "a transition on a preset": (
        "looks.yaml",
        "looks:\n  tide:\n    lamps: board\n    transition: 2\n"
        "    preset: {select: select.atelier_board_preset, option: Tide}\n",
        "looks.tide.transition: only a scene or values take a transition",
    ),
    "action calls sent lamp by lamp": (
        "looks.yaml",
        "looks:\n  wave:\n    lamps: atelier\n    split: true\n    actions:\n      - action: rest_command.board\n",
        "looks.wave.split: action calls cannot be sent lamp by lamp",
    ),
    "an action call that is no action": (
        "looks.yaml",
        "looks:\n  wave:\n    lamps: atelier\n    actions:\n      - action: not an action\n",
        "looks.wave.actions.0.action:",
    ),
    "an action named by a template": (
        "looks.yaml",
        "looks:\n  wave:\n    lamps: atelier\n    actions:\n"
        "      - action: \"rest_command.{{ states('input_text.b') }}\"\n",
        "looks.wave.actions.0: an action call names its action under action, not by a template",
    ),
    "an action under service_template": (
        "looks.yaml",
        "looks:\n  wave:\n    lamps: atelier\n    actions:\n      - service_template: rest_command.board\n",
        "looks.wave.actions.0: an action call names its action under action, not by a template",
    ),
    "a template that does not compile": (
        "looks.yaml",
        "looks:\n  wave:\n    lamps: atelier\n    actions:\n      - action: rest_command.board\n"
        "        data: {body: '{{ states( }}'}\n",
        "looks.wave.actions.0.data",
    ),
    "a group that is a lamp": (
        "more.yaml",
        "rooms:\n  porch:\n    lamps: [light.porch]\n    group: light.stairs_upper\n",
        "more.yaml: rooms.porch.group: light.stairs_upper is a lamp of rooms.stairs; a group holds a room's lamps",
    ),
    "a group of two rooms": (
        "more.yaml",
        "rooms:\n  porch:\n    lamps: [light.porch]\n    group: light.library\n",
        # The files are read in name order: more.yaml's porch names it first.
        "rooms.yaml: rooms.library.group: light.library is the group of rooms.porch already",
    ),
    "a group that is no light": (
        "more.yaml",
        "rooms:\n  porch:\n    lamps: [light.porch]\n    group: scene.porch\n",
        "more.yaml: rooms.porch.group:",
    ),
    "a lamp in two rooms": (
        "more.yaml",
        "rooms:\n  porch:\n    lamps: [light.stairs_upper]\n",
        "more.yaml: rooms.porch and rooms.yaml: rooms.stairs: light.stairs_upper stands in both",
    ),
    "a lamp twice in a room": (
        "more.yaml",
        "rooms:\n  porch:\n    lamps: [light.porch, light.porch]\n",
        "more.yaml: rooms.porch: light.porch stands twice",
    ),
    "a lamp that is no light": (
        "more.yaml",
        "rooms:\n  porch:\n    lamps: [switch.porch]\n",
        "more.yaml: rooms.porch.lamps.0:",
    ),
    "a room without lamps": (
        "more.yaml",
        "rooms:\n  porch: {}\n",
        "more.yaml: rooms.porch.lamps: required key not provided",
    ),
    "a set's lamp in no room": (
        "more.yaml",
        "sets:\n  porch: [light.porch]\n",
        "more.yaml: sets.porch: light.porch stands in no room",
    ),
    "a set named as a room": (
        "more.yaml",
        "sets:\n  library: [light.library_shelf]\n",
        "more.yaml: sets.library: a room has this name",
    ),
    "a source's slot that is no slot": (
        "more.yaml",
        "sources:\n  doorbell: {slots: [visitor]}\n",
        "more.yaml: sources.doorbell: visitor is no slot",
    ),
    "a slot twice": (
        "slots.yaml",
        "slots: [alarm, rule, alarm]\n",
        "slots.yaml: slots: alarm stands twice",
    ),
    "slots in two files": (
        "more.yaml",
        "slots: [rule]\n",
        "slots.yaml: slots stand in more.yaml already",
    ),
    "a section twice in one file": (
        "more.yaml",
        "looks:\n  dark:\n    values: {state: off}\nlooks:\n  dim:\n    values: {state: off}\n",
        "more.yaml: line 4: looks stands twice",
    ),
    "a look written twice in one file": (
        "more.yaml",
        "looks:\n  dark:\n    values: {state: off}\n  dark:\n    values: {state: on}\n",
        "more.yaml: line 4: dark stands twice",
    ),
    "a name in two files": (
        "more.yaml",
        "looks:\n  warm_low:\n    values: {state: off}\n",
        "more.yaml: looks.warm_low stands in looks.yaml already",
    ),
    "a name that is not lower case": (
        "more.yaml",
        "looks:\n  WarmLow:\n    values: {state: off}\n",
        "looks.WarmLow: 'WarmLow' is no name",
    ),
    "a name YAML reads as false": (
        "more.yaml",
        "looks:\n  off:\n    values: {state: off}\n",
        "looks.False: False is no name: YAML reads on, off, yes and no as true or false; quote the name",
    ),
    "an unknown section": (
        "more.yaml",
        "scenes:\n  dusk: {}\n",
        "more.yaml: 'scenes' is no section",
    ),
    "an unknown key in a look": (
        "more.yaml",
        "looks:\n  dark:\n    values: {state: off}\n    speed: 3\n",
        "more.yaml: looks.dark.speed: not a valid option",
    ),
    "a step amount that is no amount": (
        "more.yaml",
        "steps:\n  half:\n    amount: 50 percent\n",
        "more.yaml: steps.half.amount: '50 percent' is no amount: a brightness of 1 to 255, or a percent of 1% to 100%",
    ),
    "a step amount for a technology that is no name": (
        "more.yaml",
        "steps:\n  half:\n    amount: {Hue: 50%}\n",
        "more.yaml: steps.half.amount: 'Hue' is no name",
    ),
    "a step amount that names no technology": (
        "more.yaml",
        "steps:\n  half:\n    amount: {}\n",
        "more.yaml: steps.half.amount: names no amount",
    ),
    "a step up that reaches neither lit nor all lamps": (
        "more.yaml",
        "steps:\n  half:\n    amount: 50%\n    up: dark\n",
        "more.yaml: steps.half.up:",
    ),
    "an uptime for no address": (
        "more.yaml",
        "uptimes:\n  cellar: sensor.cellar_uptime\n",
        "more.yaml: uptimes.cellar: no room or set is named 'cellar'",
    ),
    "an uptime that is no sensor": (
        "more.yaml",
        "uptimes:\n  stairs: binary_sensor.stairs_up\n",
        "more.yaml: uptimes.stairs:",
    ),
    "a control that is a sensor": (
        "more.yaml",
        control(event="binary_sensor.stairs_presence"),
        "more.yaml: controls.stairs_up.event: binary_sensor.stairs_presence is no event entity: "
        "a control is an event entity, and a sensor is never a hand",
    ),
    "a press in two rows": (
        "more.yaml",
        control(event="event.stairs_dimmer_button_1"),
        "more.yaml: controls.stairs_up: press short_release of event.stairs_dimmer_button_1 "
        "stands in controls.stairs_off already",
    ),
    "a control's row for no address": (
        "more.yaml",
        control(lamps="cellar"),
        "more.yaml: controls.stairs_up: no room or set is named 'cellar'",
    ),
    "a control's row whose source may not use its slot": (
        "more.yaml",
        control(slot="rule"),
        "more.yaml: controls.stairs_up: source wall_dimmer may not wish in slot rule",
    ),
    "a control's row that no one carries out": (
        "more.yaml",
        control(by="hand"),
        "more.yaml: controls.stairs_up.by: value must be one of ['bridge', 'engine']",
    ),
    "a hold whose room is read by no binary sensor": (
        "more.yaml",
        control(hold="{presence: sensor.stairs_presence, clear: 60}"),
        "more.yaml: controls.stairs_up.hold.presence: Entity ID 'sensor.stairs_presence' does not belong to domain "
        "'binary_sensor'",
    ),
    "a press that YAML reads as true or false": (
        "more.yaml",
        control(press="off"),
        "more.yaml: controls.stairs_up.press: False is no text: YAML reads on, off, yes and no as true or false; "
        "quote it",
    ),
    "a hold whose room is clear at once": (
        "more.yaml",
        control(hold="{presence: binary_sensor.stairs_presence, clear: 0}"),
        "more.yaml: controls.stairs_up.hold.clear: a room's clear time is above zero",
    ),
    "a file that is no mapping": (
        "more.yaml",
        "- rooms\n",
        "more.yaml: a table file is a mapping of sections",
    ),
    "a file that is no YAML": (
        "more.yaml",
        "rooms: [unclosed\n",
        "more.yaml: while parsing",
    ),
    "a command of a source that is no command": (
        "more.yaml",
        "sources:\n  doorbell: {slots: [hand], regardless: [ring]}\n",
        "more.yaml: sources.doorbell.regardless.0: value must be one of ['recall', 'signal', 'step', 'toggle']",
    ),
    "a look over a stream that is no look": (
        "more.yaml",
        "sources:\n  doorbell: {slots: [hand], over_stream: [dark]}\n",
        "more.yaml: sources.doorbell.over_stream: dark is no look",
    ),
    "a technology beside a stream that is no name": (
        "more.yaml",
        "sources:\n  doorbell: {slots: [stream], beside: [Hue Bridge]}\n",
        "more.yaml: sources.doorbell.beside.0: 'Hue Bridge' is no name",
    ),
    "a light state that stands twice": (
        "more.yaml",
        "rooms:\n  cellar:\n    lamps: [light.cellar]\n    states: [{state: free}, {state: free}]\n",
        "more.yaml: rooms.cellar.states: free stands twice",
    ),
    "a light state of a slot that is no slot": (
        "more.yaml",
        "rooms:\n  cellar:\n    lamps: [light.cellar]\n    states: [{state: busy, slot: visitor}]\n",
        "more.yaml: rooms.cellar.states.busy: visitor is no slot",
    ),
    "a light state whose condition is no template": (
        "more.yaml",
        "rooms:\n  cellar:\n    lamps: [light.cellar]\n    states: [{state: busy, while: '{{ is_state( }}'}]\n",
        "more.yaml: rooms.cellar.states.0.while: invalid template",
    ),
    "a list as a key": (
        "more.yaml",
        "rooms:\n  ? [a, b]\n  : [light.cellar]\n",
        'more.yaml", line 2, column 3\nfound unhashable key',
    ),
    "a room hand_off whose look is lit values": (
        "more.yaml",
        "rooms:\n  cellar:\n    lamps: [light.cellar]\n"
        "    hand_off: {slot: hand, source: wall_dimmer, look: warm_low, "
        "presence: binary_sensor.cellar_presence, clear: 60}\n",
        "more.yaml: rooms.cellar.hand_off.look: warm_low is no off look of values",
    ),
    "a room hand_off whose source may not use its slot": (
        "more.yaml",
        "rooms:\n  cellar:\n    lamps: [light.cellar]\n"
        '    hand_off: {slot: rule, source: wall_dimmer, look: "off", '
        "presence: binary_sensor.cellar_presence, clear: 60}\n",
        "more.yaml: rooms.cellar.hand_off: source wall_dimmer may not wish in slot rule",
    ),
    "a room hand_off whose presence is no binary_sensor": (
        "more.yaml",
        "rooms:\n  cellar:\n    lamps: [light.cellar]\n"
        '    hand_off: {slot: hand, source: wall_dimmer, look: "off", '
        "presence: sensor.cellar_presence, clear: 60}\n",
        "more.yaml: rooms.cellar.hand_off.presence: Entity ID 'sensor.cellar_presence' does not belong to domain "
        "'binary_sensor'",
    ),
    "a room hand_off whose clear time is zero": (
        "more.yaml",
        "rooms:\n  cellar:\n    lamps: [light.cellar]\n"
        '    hand_off: {slot: hand, source: wall_dimmer, look: "off", '
        "presence: binary_sensor.cellar_presence, clear: 0}\n",
        "more.yaml: rooms.cellar.hand_off.clear: a room's clear time is above zero",
    ),
    "a room hand_off whose lamps are no address": (
        "more.yaml",
        cellar("lamps: attic"),
        "more.yaml: rooms.cellar.hand_off.lamps: no room or set is named 'attic'",
    ),
    "a room hand_off that holds no address": (
        "more.yaml",
        cellar("held: attic"),
        "more.yaml: rooms.cellar.hand_off.held: no room or set is named 'attic'",
    ),
    "a room hand_off whose lamps reach out of its room": (
        "more.yaml",
        cellar("lamps: cellar_and_board"),
        "more.yaml: rooms.cellar.hand_off.lamps: light.atelier_board is no lamp of cellar",
    ),
    "a room hand_off that holds more than its lamps": (
        "more.yaml",
        cellar("lamps: cellar_left", "held: cellar_pair"),
        "more.yaml: rooms.cellar.hand_off.held: light.cellar_right is no lamp of cellar_left",
    ),
    "a room hand_off that holds more than its room": (
        "more.yaml",
        cellar("held: cellar_and_board"),
        "more.yaml: rooms.cellar.hand_off.held: light.atelier_board is no lamp of cellar",
    ),
    "a control row that holds no address": (
        "more.yaml",
        control(held="attic"),
        "more.yaml: controls.stairs_up.held: no room or set is named 'attic'",
    ),
    "a control row that holds more than its lamps": (
        "more.yaml",
        control(lamps="reading_lamp", held="reading_corner"),
        "more.yaml: controls.stairs_up.held: light.library_shelf is no lamp of reading_lamp",
    ),
    "a control row that names what it holds and takes no hold": (
        "more.yaml",
        control(lamps="library", held="reading_corner", hold=None),
        "more.yaml: controls.stairs_up.held: the row takes no hold",
    ),
    "a control row that holds a part of a look that goes out whole": (
        "more.yaml",
        control(lamps="library", held="reading_corner", look="library_dusk"),
        "more.yaml: controls.stairs_up.held: look library_dusk goes out whole: its address is all of library",
    ),
}


class TablesCase(EngineCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.folder = self.config_dir / "lightdesk"
        shutil.copytree(EXAMPLE, self.folder)

    def write(self, file: str, text: str) -> None:
        (self.folder / file).write_text(text, encoding="utf-8")

    async def reload(self) -> None:
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True)


class ExampleHomeTests(TablesCase):
    async def test_the_example_home_loads(self) -> None:
        self.assertTrue(await self.setup_engine())
        tables = self.hass.data[DATA].tables
        self.assertEqual(set(tables.rooms), {"library", "atelier", "stairs"})
        self.assertEqual(tables.rooms["atelier"], ("light.atelier_board", "light.atelier_bench"))
        self.assertEqual(tables.groups, {"library": "light.library"})
        self.assertEqual(tables.slots, ("alarm", "away", "stream", "hand", "rule"))
        self.assertEqual(tables.sources["wall_dimmer"], ("hand",))
        self.assertEqual(
            set(tables.looks),
            {"library_dusk", "library_bright", "atelier_tide", "atelier_wave", "warm_low", "alarm_red", "off"},
        )

    async def test_each_kind_of_look(self) -> None:
        await self.setup_engine()
        looks = self.hass.data[DATA].tables.looks
        dusk = looks["library_dusk"]
        self.assertEqual(
            (dusk.kind, dusk.body, dusk.lamps, dusk.dynamic), ("scene", "scene.library_dusk", "library", True)
        )
        self.assertEqual(looks["library_bright"].transition, 2.0)
        self.assertEqual(looks["atelier_tide"].body, {"select": "select.atelier_board_preset", "option": "Tide"})
        self.assertEqual(looks["alarm_red"].body, {"state": True, "brightness": 255, "rgb_color": (255, 0, 0)})
        self.assertEqual(looks["off"].body, {"state": False})
        self.assertIsNone(looks["off"].lamps)

    async def test_steps(self) -> None:
        await self.setup_engine()
        steps = self.hass.data[DATA].tables.steps
        self.assertEqual(
            (steps["quarter"].amount, steps["quarter"].up, steps["quarter"].floor), ({"default": 64}, "lit", 1)
        )
        self.assertEqual(
            (steps["knob"].amount, steps["knob"].up, steps["knob"].floor),
            ({"hue": 20, "wled": 51, "default": 26}, "all", 0),
        )

    async def test_split_and_again(self) -> None:
        await self.setup_engine()
        looks = self.hass.data[DATA].tables.looks
        self.assertEqual(
            {name: (look.split, look.again) for name, look in looks.items()},
            {
                "library_dusk": (False, True),
                "library_bright": (False, True),
                "atelier_tide": (False, True),
                "atelier_wave": (False, False),
                "warm_low": (True, True),
                "alarm_red": (True, True),
                "off": (True, True),
            },
        )

    async def test_what_a_hold_covers(self) -> None:
        """A row without the keys holds its lamps, a room's hand_off its room."""
        self.write("more.yaml", cellar() + control(held="stairs"))
        await self.setup_engine()
        tables = self.hass.data[DATA].tables
        self.assertEqual(
            {name: (row.lamps, row.held) for name, row in tables.controls.items()},
            {
                "stairs_off": ("stairs", "stairs"),
                "library_off": ("library", "library"),
                "library_most": ("library", "reading_lamp"),
                "stairs_up": ("stairs", "stairs"),
            },
        )
        parts = {
            (): ("cellar", "cellar"),
            ("lamps: cellar_pair",): ("cellar_pair", "cellar_pair"),
            ("held: cellar_left",): ("cellar", "cellar_left"),
            ("lamps: cellar_pair", "held: cellar_left"): ("cellar_pair", "cellar_left"),
        }
        for keys, expected in parts.items():
            with self.subTest(keys):
                self.write("more.yaml", cellar(*keys))
                await self.reload()
                hand_off = self.hass.data[DATA].tables.hand_offs["cellar"]
                self.assertEqual((hand_off.lamps, hand_off.held), expected)

    async def test_action_data_is_kept_for_the_send(self) -> None:
        """Data is worked out at send time: the tables keep the template, not a value."""
        await self.setup_engine()
        call = self.hass.data[DATA].tables.looks["atelier_wave"].body[0]
        self.assertEqual(call["action"], "rest_command.atelier_board")
        self.assertIsInstance(call["data"]["body"], Template)
        self.hass.states.async_set("input_number.atelier_level", "40")
        self.assertEqual(call["data"]["body"].async_render(parse_result=False)[:23], '{"on": true, "bri": 40,')

    async def test_addresses(self) -> None:
        await self.setup_engine()
        tables = self.hass.data[DATA].tables
        self.assertEqual(tables.lamps("stairs"), ("light.stairs_upper", "light.stairs_lower"))
        self.assertEqual(tables.lamps("reading_corner"), ("light.library_reading", "light.library_shelf"))
        self.assertEqual(tables.lamps("board"), ("light.atelier_board",))
        self.assertIsNone(tables.lamps("light.atelier_bench"))
        self.assertIsNone(tables.lamps("cellar"))

    async def test_the_readme_example_loads(self) -> None:
        """The README shows the example home's tables; they load as the example's files do."""
        readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
        block = readme.split("## Tables", 1)[1].split("```yaml\n", 1)[1].split("```", 1)[0]
        for path in self.folder.iterdir():
            path.unlink()
        self.write("home.yaml", block)
        self.assertTrue(await self.setup_engine())
        shown = self.hass.data[DATA].tables
        self.assertEqual(shown, check(await self.hass.async_add_executor_job(read_folder, EXAMPLE)))

    async def test_entities_are_not_looked_up(self) -> None:
        """Whether a scene exists changes at run time; the tables load without it."""
        await self.setup_engine()
        self.assertIsNone(self.hass.states.get("scene.library_dusk"))
        self.assertIn("library_dusk", self.hass.data[DATA].tables.looks)

    async def test_one_file_holds_the_same(self) -> None:
        whole = "".join((EXAMPLE / name).read_text(encoding="utf-8") for name in ("rooms.yaml", "slots.yaml"))
        whole += (EXAMPLE / "looks.yaml").read_text(encoding="utf-8")
        for path in self.folder.iterdir():
            path.unlink()
        self.write("home.yaml", whole)
        self.assertTrue(await self.setup_engine())
        self.assertEqual(len(self.hass.data[DATA].tables.looks), 7)

    async def test_other_files_are_not_read(self) -> None:
        self.write("notes.txt", "not a table")
        self.write("old.yaml.bak", "rooms: [broken\n")
        (self.folder / "drafts").mkdir()
        (self.folder / "drafts" / "draft.yaml").write_text("rooms: [broken\n", encoding="utf-8")
        self.assertTrue(await self.setup_engine())

    async def test_an_empty_file_is_allowed(self) -> None:
        self.write("empty.yaml", "# nothing yet\n")
        self.assertTrue(await self.setup_engine())


class RefusedTests(TablesCase):
    async def test_each_mistake_is_refused_with_its_reason(self) -> None:
        self.assertTrue(await self.setup_engine())
        desk = self.hass.data[DATA]
        good = desk.tables
        originals = {path.name: path.read_text(encoding="utf-8") for path in self.folder.iterdir()}
        for mistake, (file, text, reason) in MISTAKES.items():
            with self.subTest(mistake):
                self.write(file, text)
                with self.assertRaises(HomeAssistantError) as raised:
                    await self.reload()
                self.assertIn(reason, str(raised.exception))
                self.assertIn("the last good tables stay", str(raised.exception))
                self.assertIs(desk.tables, good)
                (self.folder / file).unlink()
                for name, content in originals.items():
                    self.write(name, content)

    async def test_every_reason_is_given(self) -> None:
        await self.setup_engine()
        self.write("more.yaml", "sets:\n  porch: [light.porch]\nsources:\n  doorbell: {slots: [visitor]}\n")
        with self.assertRaises(HomeAssistantError) as raised:
            await self.reload()
        self.assertIn("sets.porch: light.porch stands in no room", str(raised.exception))
        self.assertIn("sources.doorbell: visitor is no slot", str(raised.exception))

    async def test_no_slots_and_no_rooms(self) -> None:
        await self.setup_engine()
        (self.folder / "rooms.yaml").unlink()
        (self.folder / "slots.yaml").unlink()
        self.write("looks.yaml", "looks: {}\n")
        with self.assertRaises(HomeAssistantError) as raised:
            await self.reload()
        self.assertIn("slots: none given", str(raised.exception))
        self.assertIn("rooms: none given", str(raised.exception))

    async def test_broken_tables_at_setup(self) -> None:
        self.write("looks.yaml", "looks:\n  dusk:\n    lamps: nowhere\n    scene: scene.library_dusk\n")
        with self.assertLogs("custom_components.tyc_lightdesk", logging.ERROR) as logs:
            self.assertFalse(await self.setup_engine())
        self.assertIn("the engine does not start: looks.yaml: looks.dusk.lamps: no room or set", logs.output[0])
        self.assertNotIn(DATA, self.hass.data)
        issue = ir.async_get(self.hass).async_get_issue(DOMAIN, "tables_refused")
        self.assertEqual(issue.severity, ir.IssueSeverity.ERROR)
        self.assertEqual(issue.translation_placeholders["folder"], str(self.folder))
        self.assertIn("looks.dusk.lamps: no room or set is named 'nowhere'", issue.translation_placeholders["reasons"])

    async def test_a_good_start_clears_the_issue(self) -> None:
        ir.async_create_issue(
            self.hass, DOMAIN, "tables_refused", is_fixable=False, severity=ir.IssueSeverity.ERROR, translation_key="x"
        )
        self.assertTrue(await self.setup_engine())
        self.assertIsNone(ir.async_get(self.hass).async_get_issue(DOMAIN, "tables_refused"))

    async def test_the_folder_option_is_gone(self) -> None:
        with self.assertLogs("homeassistant.helpers.config_validation", logging.ERROR) as logs:
            await self.setup_engine(f"{DOMAIN}:\n  tables: elsewhere\n")
        self.assertIn("does not support any configuration parameters, got tables", logs.output[0])
        self.assertEqual(self.hass.data[DATA].folder, self.config_dir / "lightdesk")

    async def test_slots_in_two_files_bring_no_other_reason(self) -> None:
        await self.setup_engine()
        self.write("more.yaml", "slots: [rule]\n")
        with self.assertRaises(HomeAssistantError) as raised:
            await self.reload()
        self.assertNotIn("is no slot", str(raised.exception))

    async def test_no_folder_at_setup(self) -> None:
        shutil.rmtree(self.folder)
        with self.assertLogs("custom_components.tyc_lightdesk", logging.ERROR) as logs:
            self.assertFalse(await self.setup_engine())
        self.assertIn("lightdesk: no such folder", logs.output[0])

    async def test_a_folder_without_tables(self) -> None:
        for path in self.folder.iterdir():
            path.unlink()
        with self.assertLogs("custom_components.tyc_lightdesk", logging.ERROR) as logs:
            self.assertFalse(await self.setup_engine())
        self.assertIn("lightdesk: no *.yaml file", logs.output[0])


class ReloadTests(TablesCase):
    async def test_the_reload_takes_no_data(self) -> None:
        await self.setup_engine()
        with self.assertRaises(probatio.Invalid):
            await self.hass.services.async_call(DOMAIN, "reload", {"folder": "elsewhere"}, blocking=True)

    async def test_the_reload_is_an_admins(self) -> None:
        await self.setup_engine()
        self.hass.auth = await auth.auth_manager_from_config(self.hass, [], [])
        # The first user Home Assistant creates is its owner.
        owner = await self.hass.auth.async_create_user("owner", group_ids=[auth.const.GROUP_ID_ADMIN])
        user = await self.hass.auth.async_create_user("guest", group_ids=[auth.const.GROUP_ID_USER])
        with self.assertRaises(Unauthorized):
            await self.hass.services.async_call(DOMAIN, "reload", blocking=True, context=Context(user_id=user.id))
        await self.hass.services.async_call(DOMAIN, "reload", blocking=True, context=Context(user_id=owner.id))

    async def test_a_reload_takes_good_tables_without_a_restart(self) -> None:
        await self.setup_engine()
        desk = self.hass.data[DATA]
        self.write(
            "more.yaml",
            "looks:\n  stairs_dim:\n    lamps: stairs\n    values: {state: on, brightness: 9, xy_color: [0.5, 0.4]}\n",
        )
        await self.reload()
        self.assertIn("stairs_dim", desk.tables.looks)
        self.assertEqual(desk.tables.looks["stairs_dim"].body["xy_color"], (0.5, 0.4))

    async def test_after_a_refused_reload_a_good_one_is_taken(self) -> None:
        await self.setup_engine()
        desk = self.hass.data[DATA]
        self.write("more.yaml", "sources:\n  doorbell: {slots: [visitor]}\n")
        with self.assertRaises(HomeAssistantError):
            await self.reload()
        self.assertNotIn("doorbell", desk.tables.sources)
        issue = ir.async_get(self.hass).async_get_issue(DOMAIN, "tables_refused")
        self.assertIsNotNone(issue)
        self.assertIn("sources.doorbell: visitor is no slot", issue.translation_placeholders["reasons"])
        self.write("more.yaml", "sources:\n  doorbell: {slots: [rule]}\n")
        await self.reload()
        self.assertEqual(desk.tables.sources["doorbell"], ("rule",))
        self.assertIsNone(ir.async_get(self.hass).async_get_issue(DOMAIN, "tables_refused"))
