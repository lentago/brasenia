# ADR-0025: The remote can tick the homework checklist; the home producer makes one narrow write

**Status:** Proposed (2026-12-05). Amends
[ADR-0012](0012-the-remote-peeks-it-never-decides.md) (the remote peeks; it
never decides): OK opens a checklist that changes a list, not the wall.
Amends [ADR-0014](0014-home-and-fleet-feed-resting-panes.md) (the home
producer makes only read calls): one write call, on one list. Consistent with
[ADR-0020](0020-only-the-rubric-and-the-remote-change-the-wall.md) (only the
rubric and the remote change the wall) and
[ADR-0011](0011-rubric-settings-on-the-share.md) (writes go through
pub-signals).

## Context

The `homework` pane is a kid-facing checklist, built to give a lot of
feedback: a color per item, a progress bar that fills, a gold card when the
list is done. It reads a Home Assistant to-do list, so items are added from
the HA app or by voice and ticked there.

Chris asked for the list to be ticked with the Roku remote too. Two things
stand in the way:

- **The wall is slow.** The stream runs at 5 fps and sits 10-20 s behind
  live (ADR-0015). A tick that only showed once the pane was re-rendered
  would arrive long after the press, which is the opposite of feedback.
- **Nothing on pub writes to Home Assistant.** ADR-0014 limits the home
  producer to read calls, and the Roku has no Home Assistant token and should
  not get one: the HA token can unlock doors.

## Decision

- **OK opens the checklist on the Roku's own UI plane**, over the live
  video, when a `homework` pane is in the line-up (otherwise a caption says
  there is none). It is drawn by the app, not streamed, so a tick shows at
  once: the check pops in, the row flashes the item's color, the progress
  bar fills a segment, and a chime plays, rising a note with each item. The
  last item brings a fanfare and an "All done!" card. Up/Down moves a
  pulsing highlight; OK ticks or unticks; Back closes; five idle minutes
  close it. Left/Right do nothing while it is open.
- **The checklist reads `items.json`**, which the home producer writes
  beside the pane (the item ids, names, colors and done flags), every 4 s
  while open. A tick it has made holds on screen until the list agrees, or
  for 30 s.
- **A tick is a pub-signals line**: `POST /api/signals/homework` with
  `{"id": <item uid>, "action": "done" | "undo", "label": <item name>}`. A
  post that fails is taken back on screen with a warning, so the checklist
  never shows a tick that wasn't recorded.
- **The home producer applies ticks with one write call,
  `todo.update_item`, on the homework list only.** It polls the signal log
  every 3 s (when `--homework` is set), applies only lines from the last
  10 minutes, only for uids on the list now, and only to set `completed` or
  `needs_action`; then it rereads the list and rewrites the pane. It never
  adds, renames or removes items. A call that fails is retried on the next
  poll. With `--homework` unset, nothing is read, polled or written.

## Consequences

- The remote changes something for the first time: a to-do item's status.
  It still never changes what the wall shows, which stays the rubric's and
  Left/Right's (ADR-0020).
- The home producer's token is used for a write. The token's Home Assistant
  user can already write anything; the narrowness is in the producer's
  code, which the tests hold to: one service, one entity, two statuses,
  known uids.
- Anyone on the LAN can tick an item, the same trust as the rest of
  pub-signals. Every tick is a logged line with its time and client address.
- The log is replayed only for 10 minutes, so a restart doesn't re-apply
  old ticks over later changes made in Home Assistant.
- The pub-signals allowlists need `homework` as a namespace and `done` as an
  action, and the home unit needs `--homework`; both live in kalmia, and
  merging them there is what turns this on.
- Sound plays on the device the checklist is used on. `soundsOn()` in
  `Checklist.xml` turns it off.

## Alternatives considered

- **Give the Roku a Home Assistant token.** It would put a credential that
  can unlock doors on a TV stick, readable from a sideloaded package.
- **A Home Assistant webhook automation.** Webhooks need no token, so anyone
  on the LAN could send any payload to an automation; pub-signals already
  logs and allowlists, and keeps the HA side free of glue.
- **Tick on the stream (render the highlight into the pane).** Every press
  would wait 10-20 s for the video to catch up.
- **Number keys or a phone page.** The Roku remote has no number keys, and a
  phone page is what the HA app already is.
