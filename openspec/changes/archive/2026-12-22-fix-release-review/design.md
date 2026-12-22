# Design: what a refused, late or lost answer leaves

## Decisions

### 1. The kept level is taken before the first call

- **Choice:** a wish that keeps the level takes over each lamp's level and stores it before its look's first call. After
  the store's write the engine checks once more that the wish still wins.
- **Why:** a call that is refused, late or cut by a kill may have written the lamp. A lamp the look did not reach gets
  its own level back at the end, which changes nothing.
- **Also:** the brightness a refused or unanswered call names counts as expected, so that the lamp's late report of it is
  no hand's.

### 2. Retries end

- **Choice:** five retries, over about 80 seconds, then none by itself. The look goes out again when a lamp of its target
  or its scene or select comes back, its scene or select changes, its board reboots, another look went out to its lamps
  meanwhile, or the tables are reloaded. A kept level has no limit: it is owed, and its write changes nothing else.
- **A look that may not go again** counts as sent when its last call gets no answer: its calls may have done their work.
  Where an earlier call gets none, the calls behind it were never made, and the look is tried again as any other.
- **A change from outside** to a lamp of the look (on, off or its brightness), and a command the engine sent to one, ends
  the retries: the lamps then count as showing the look, as if the change had come after it. This state is stored, so a
  restart does not send the look either.
- **What the calls themselves brought about** is no change from outside: for 5 seconds after a look that got no answer, or
  a look of action calls that was refused, a report counts only where a person's change through Home Assistant caused it.
- **A scene's own change** clears the wait of the looks that name it only, and not while the look is on its way. Before,
  each try of a look whose first call recalled a scene set its count back.

### 3. All targets or none

- **Choice:** the engine starts what is due whenever a target becomes free: per queue its next item, commands first, then
  in the order they were handed in, each only if all its targets are free. No send to one target runs beside another.
- **Why:** a turn taken and held while waiting for a silent board is an outage of the bridge.
- **Cost:** a send over several targets starts when all are free at one moment; single sends may go before it meanwhile.

### 4. Order between commands is per lamp

- **Choice:** a command waits for an older one that shares a lamp with it, on whichever targets.
- **Alternative considered:** an older one that shares a target. Rejected: a command over all bridges and boards that waits
  for a silent board would again hold every bridge up.

### 5. The boot level in either order

- **Choice:** when the uptime falls before the lamp has reported, the next unexpected level within 60 seconds is the boot
  level, unless an engine call has set the lamp's level since. A level a lamp comes back from unavailable with is its own.
- **Cost:** a hand's level in those 60 seconds, where the boot level was not reported or set over, is taken for it.

### 6. A command waits 30 seconds

- **Choice:** the default `limit` covers two calls without an answer and the send behind them.
- **Alternative considered:** 60 seconds. Rejected: a step or toggle that comes a minute late surprises; a home may set it.

### 7. A picture is owed until it went out

- **Choice:** the pictures are stored. Where the winner's look may go again, a refused picture still gives way to it; where
  it may not, or nothing wins, the picture is tried again as a look is, and waits for a lamp that is unavailable.

## Recorded, not changed

- A level restore that is tried again after its winner's look went out carries an explicit off where the board's
  coordinator reads off. If that reading is old, the restore switches a lit board off. Without the off the restore would
  light a board that is dark, which "A master restore lights no board" forbids; the engine cannot tell the two apart.
- A silent board's restore before a look over several boards still delays that look by the call's limit.
