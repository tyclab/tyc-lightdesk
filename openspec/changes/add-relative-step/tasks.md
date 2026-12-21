# Tasks

## 1. A step by the caller's amount

- [x] 1.1 `amount` (1 to 100) on `tyc_lightdesk.command`, only with a step; it goes out as `light.turn_on` with
      `brightness_step_pct`, negative on the way down, to the lamps the row reaches; verify: `tests/test_commands.py`
      `RelativeStepTests` and `test_refusals`.
- [x] 1.2 A pending restore superseded on the lamps it reached, the group's included; verify: `RelativeStepTests`
      `test_a_turn_supersedes_a_pending_restore`, `test_a_turn_of_the_group_supersedes_the_restores_of_its_lamps`.
- [x] 1.3 A lamp it leaves without brightness counts as the engine's off, and only such a lamp; verify:
      `test_a_turn_down_to_nothing_is_the_engines_off` and `test_a_turn_down_that_leaves_light_is_no_off` fail
      without it and pass with it.

## 2. A room's group

- [x] 2.1 `group` on a room's row, refused where it is a lamp, another room's group or no light; verify:
      `tests/test_tables.py` `RefusedTests` and `test_the_example_home_loads`.
- [x] 2.2 A toggle and a step with an amount go to the group where they reach exactly the whole room, otherwise by
      name; verify: `RelativeStepTests` and `GroupToggleTests` (beside the alarm, a group of other lamps, a group that
      does not answer).
- [x] 2.3 The group's call is recorded, not sent, in shadow; verify: `test_a_turn_of_a_room_in_shadow_is_recorded`
      fails with the call sent by name and passes whole.
- [x] 2.4 A toggle of the group is `light.toggle` and, while a lamp is lit, the engine's off; verify:
      `GroupToggleTests` `test_a_toggle_of_the_whole_room`, `test_a_toggle_off_is_the_engines_off`.

## 3. Release

- [x] 3.1 The README, `services.yaml` and the example home describe the amount and the group.
- [x] 3.2 Run `ruff check .`, `ruff format --check .`, `openspec validate --all --strict` and the full offline
      Home Assistant 2026.12.2 suite.
- [ ] 3.3 Version `0.2.2` in `manifest.json` and `README.md`.
