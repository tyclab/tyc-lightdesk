# Design

## Context

A hold already has an end that follows a presence sensor and is stored (`Wish.presence`, `Wish.clear`). A rule's wish
has a time or a condition, and its end sends nothing.

## Decisions

**D1. The rule is a row of the room, not a parameter of the `wish` action.** With a parameter a home still writes the
rule that hands the wish at a start and the one that sends the off.

**D2. The end belongs to the room, not to the wish.** A room lit by hand goes dark after a walk through it as well, and
there no wish of the row stands. The row's wish is not a hold: it has no `presence`, so the holder's `holds` stay the
hands' holds.

**D3. Only sensors, a start and returning lamps give a room an end.** A lamp lit from an app with nobody read stays
lit until someone walks through: the homes that moved their rules here behave so.

**D4. A start hands the wish only where it would win.** A wish that waits under a hold would light a room minutes
after the walk, when the hold ends.

**D5. The row rests where its look is none.** A home's "nothing lights here now" (away, a show) is one value of the
template it already has; the row needs no second condition.

**D6. A hold's end by a lit lamp is the `hand_off` row's choice.** A home may hold a room's other lamps while one is
lit; `until_lit` is off unless the row says so.

## Risks / Trade-offs

- The row's times and look are templates read by the engine: a template that cannot be read gives no look and no new
  end, and says so in the log.
- A sensor that goes from on to off by a fault sets the end like a person leaving.
