# ADR-0024: The household can hide a produced pane from the configurator

**Status:** Accepted (2026-12-04). Builds on
[ADR-0011](0011-rubric-settings-on-the-share.md) (household settings on the
share) and [ADR-0018](0018-standing-slots-are-household-settings.md) (standing
slots); consistent with
[ADR-0020](0020-only-the-rubric-and-the-remote-change-the-wall.md) (only the
rubric and the remote change the wall).

## Context

Standing slots let the household add a web page to the wall, but a produced
pane (the PRs board, the family panes, a session's claim) could only be
stopped at its producer, from a shell. The household wants to take a pane off
the wall, and bring it back, from the configurator.

## Decision

- **Each hidden pane is one household setting, `hide.<pane-id>`**, in the
  rubric's settings channel. `set` with `1` hides it; `undo` shows it. Each
  change is a logged line, like every other setting.
- **The compositor leaves a hidden pane out of the ranking.** The board lists
  it as `hidden`; the line-up and the remote's peek omit it, so Left/Right
  does not land on it. Its producer is untouched and keeps renewing it.
- **An `alert` pane is never hidden.** A hide setting outlives the pane
  that prompted it, and a standing suppression of an id must not silence a
  later alert that reuses it.
- **Only `alert` is exempt.** An `attention` pane can be hidden: it is
  household information, not a safety signal, and a household that finds one
  noisy should be able to quiet it. Show reverses it.
- **The configurator lists every live pane** with a Hide or Show
  button, and keeps a hidden pane that is no longer live listed so it can be
  shown. Adding a page remains the standing-slots form.

## Consequences

- A hide is by pane id, so it holds across the producer's renewals and
  restarts, and applies to a returning pane of the same id.
- Rubric priority is unchanged; hiding is a rubric setting, so ADR-0020's
  rule that only the rubric and the remote change the wall still holds.
- Anyone on the LAN can hide a pane, the same trust as the rest of the
  configurator; the board history names the change and `undo` reverses it.

## Alternatives considered

- **Retire the pane at its producer.** Needs a shell and a per-producer
  mechanism; the household asked for a page.
- **Lower a pane's rung instead of hiding it.** Still shows when nothing
  outranks it, which is not what hiding means.
