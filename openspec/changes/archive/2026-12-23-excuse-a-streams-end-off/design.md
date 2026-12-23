# Design: the off of a stream's lamp right after the stream is no hand's

## Context

A `hand_off` hold starts when the last lit lamp of the row reports off without a user. An off of the engine or of a
rule, an off that waits to go out and an off the engine would have sent in shadow keep it from starting; since release
`0.3.1` each is read on the reporting lamp. A stream's lamps get no call of the engine when
the stream ends and their winning look was already sent, so they carry no such stamp. Their bridge switches them off
by itself about three seconds after the player lets go. The home that uses the engine has a test for that: after a
show in a room whose other lamps are dark, the rule lights the room again. It passed on `0.3.0` because the show's end
had just switched another lamp of the room off, and failed on `0.3.1`.

## Decisions

### 1. A stream's end stamps the stream's lamps

- **Choice:** when a reservation ends, each lamp the stream drove gets the time of that end. The check reads that stamp
  beside the off stamps of the engine and of a rule, on the reporting lamp, for the same 10 seconds.
- **Why:** the bridge's off is the stream's end. It belongs to the lamps the stream drove and to the seconds after it,
  and to nothing else. The room-wide reading of `0.3.0` covered it by chance.
- **The lamps a reservation darkened** get no stamp: the engine sends their look itself and stamps that call.
- **Where the stamp is taken:** at the player's answer that the stream stopped, for every lamp it drove; where a
  reload or a start ends a reservation; and for the lamps a new arm no longer drives, at that arm and again at the
  answer that it runs, because the bridge may switch them off before that answer or after it.
- **A new arm over the same lamps** stamps nothing: the stream goes on, and an off of such a lamp is a hand's.
- **Alternative considered:** the 10 seconds for the whole room again. Rejected: it brings back the fault `0.3.1`
  fixed, an app's off of another lamp right after a rule's off.

## Risks

- A person who switches a stream's lamp off in an app within 10 seconds of the stream's end gets no hold. Before
  `0.3.1` that was so wherever the stream's end had switched another lamp off.
- A bridge that switches its lamps off later than 10 seconds after the answer that the stream stopped starts a hold.
  The stamp is taken when the answer arrives, which follows the player's stop.
- The stamps are kept in memory: a stream that ends right before a restart leaves none.
- An answer that the stream stopped right after the reserve stamps although nothing ran, and so does a reservation
  that a reload ends while its player still streams: for 10 seconds an off of those lamps starts no hold.
