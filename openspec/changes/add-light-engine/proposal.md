# Proposal: add the light engine

## Why

In a home with many rules, several of them write the same lamps, and each tests the home's modes by itself. The
projects found arbitrate one lamp's values; none takes a bridge's scene, a board's preset or a stream as a look,
and none loads its tables from files that live in git.

## What Changes

- A Home Assistant integration, set up from `configuration.yaml`, with no config flow.
- Inside Home Assistant every source hands the engine a wish; the engine decides per lamp, sends and says what it
  decided, what waits and what it sent.
- A home's rooms, lamps, slots, sources and looks are its tables: a folder of YAML files, checked whole when they
  are loaded and reloaded by the engine's own action.
- A wish names a whole look; a step, a toggle and a button's recall are commands that are checked when they leave
  the queue.
- A stream reserves its lamps before its first frame.

## Capabilities

### New Capabilities

- `room-lighting`: who changes a room's lamps, how the winner is decided per lamp, what a stream, a hand, a restart
  and a silent lamp do.

### Modified Capabilities

None.

## Impact

New repository. Its tests run a made-up example home on Home Assistant 2026.12.2.
