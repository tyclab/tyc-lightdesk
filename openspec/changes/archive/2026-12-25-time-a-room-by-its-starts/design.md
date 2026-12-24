# Design

## Context

Release 0.4.0 kept a room's end by the row's presence: set at each change of a sensor while nobody was read, gone
while someone was. The rules it replaces in a home run a timer: started at a walk in, started again at each edge of
the room's sensors and at its end while someone is read, and otherwise left alone.

## Decisions

**D1. The room is timed, as by the timer.** Three things time it: a start, a start of Home Assistant with the room
lit, lamps that come back lit after none could be reached. Edges move the end of a timed room. At the end the presence
decides: the time again, or the off. 0.4.0's rule gave a hand-lit room an end at any change of a sensor and took the end
of a room whose look went none; both are the reviewed faults.

**D2. A reading that goes is no edge.** A sensor that is unavailable for a moment leaves the end. At the end no
reading counts as someone: unavailable, unknown, no entity.

**D3. A look is read only where its entities read.** The engine asks the template which entities it reads; while one
of them is unavailable or unknown the look says nothing. A name that is no look then is `none`, a home's own word for
"nothing lights now", and not a reload's `unavailable`.

**D4. The wish ends by the lamps it saw lit.** A report from on to off ends it once every lamp it saw lit reads off.
A lamp that cannot be reached is not off, and a lamp that comes back dark gets the look that wins on it, as every lamp
that comes back does. At a start the lamps that are lit or cannot be reached stand for the ones it saw lit; a room
whose lamps are all off frees the wish.

**D5. A row that rests keeps a running end.** The look that is none ends the wish and starts nothing. A room still
lit at its end goes dark, where no higher slot holds its lamps: the off is a command of the row's source.

## Risks / Trade-offs

- While someone is read the engine sets a timer every row's time; it costs one template read each.
- A lamp that stays unreachable after the row's wish saw it lit keeps the wish until the room's end.
