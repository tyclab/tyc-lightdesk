# Design: kept levels through a lit reboot, a hand beside a waiting send, a dark board and a first refusal

## Decisions

### 1. An outside level waits for the lamp's uptime (M1)

- **Choice:** Where an uptime row watches the lamp and its sensor has read a number, an outside level waits in
  `pending_outside`. The sensor's next reading that does not fall confirms it as a hand's. A reading that falls drops it
  as the boot level and sends the winner's look again with the owed restore. Without a reading, a timer confirms it
  after `UPTIME_WAIT` (60 s). A lamp no uptime row watches is confirmed on the next turn of the loop, as before.
  `_schedule_level`, `_deliver_wled_level` and `_send_level_now` send no restore to a lamp while its level waits,
  so a restore cannot write over the hand before the hand is known.
- **Why 60 s:** an uptime sensor in seconds changes at every poll. The cap only applies when the sensor reads
  nothing, such as during a reboot while its polls fail. It lies above Home Assistant's default REST poll (15 s)
  plus its request timeout (10 s).
- **Alternative considered:** a fixed delay for every lamp. Rejected: a fixed delay slows lamps that cannot reboot
  unseen, and it still guesses the poll interval.

### 2. Only a call on its way explains a report (M3)

- **Choice:** `sending` counts the engine's calls on their way to each lamp, from `_stamp_before_send` until the
  call answers. It replaces the per-lamp in-flight brightness set and the test for any queued send. A report during
  such a call belongs to the call. A report while a send only waits in the queue is read like any other report.
- **Left as it is:** a hand's change that lands while an engine call without a level is on its way to the same
  lamp is read as that call's. That window lasts as long as the call takes.

### 3. A master write keeps a dark board dark (N13)

- **Choice:** `_deliver_wled_level` sends `{"on": false, "bri": n}` for an off target or when the board's coordinator
  reads it dark. WLED then keeps the board dark and stores n as the level to light at. A lit board gets `{"bri": n}`
  as before.
- **Not changed:** the engine does not read a preset's content, so a preset that turns the board off still counts as
  a look without a level. With this choice the restore before it no longer lights a dark board.

### 4. A first refusal is tried again by itself (N16)

- **Choice:** `_note_failure` arms the retry timer at `RETRY_BASE` (5 s) on a first refusal, without a backoff
  deadline. The next decision may try again at once, as before.

## Recorded, not changed

- **M2:** a home's own rule that writes a board past the engine (for example a `rest_command`) reaches it with no
  context the engine can trace. While the board's room is in shadow, such a write reads as a hand's. It cancels a
  waiting shadow restore and can be captured as the level before an override. This matters only while a home's
  own rules write the boards beside the engine in shadow. Outside shadow, a write past the engine is a change
  from outside and supersedes a kept level as a hand's does. A home that compares restores in shadow must
  route those writes through the engine or leave them out of the comparison.
- **N14:** resolved in `0.2.0`. A restore goes before a look on another target.
- **N15:** a scene without a registry entry whose look sets `dynamic` still goes to `hue.activate_scene` where
  Hue's action exists. Unchanged.
- **N17:** a refused level restore backs off from its first refusal (5 s, then doubling up to 60 s). Its timer
  retries it, and a new wish on the lamp clears the backoff. Unchanged and intended: a restore has no look to
  carry it.
- **Kept levels stored by `0.1.0`:** these hold Home Assistant's scaled brightness, not a WLED master. `0.2.x`
  restores them as given, without migrating the store. Unchanged.
