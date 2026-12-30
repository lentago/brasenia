# ADR-0027: A web page shows every pane, and only looks

**Status:** Accepted (2026-12-30; #182). Adds a reader beside
[ADR-0012](0012-the-remote-peeks-it-never-decides.md)'s peek, and settles what
hiding a pane ([ADR-0024](0024-the-household-can-hide-a-produced-pane.md)) means
away from the wall.

## Context

The wall shows one pane. The remote can step through the others, but only on
the wall and only while standing at it. From a laptop or a phone,
`http://pub.lan/viewport/` was a directory listing, and each pane had to be
opened by its file path.

## Decision

- **The compositor writes `viewport/index.html`, the gallery**: every live pane
  at once, each the pane's own `pane.html` in a sandboxed frame, scaled from the
  canvas it declares. It replaces the directory listing at `/viewport/`; the raw
  files are still listed at `/viewport/panes/`.
- **It only looks.** It takes no part in the decision, posts no signal, and says
  which pane is on the wall. ADR-0020 is unaffected.
- **Hidden panes are in it, and labelled.** Hiding takes a pane off the wall. It
  was never a way to keep one private: every pane is already readable by path on
  the LAN. A pane that must not be read on the LAN must not be on the bus.
- **Expired and unreadable panes are not in it.** The rubric board lists them
  and says why.
- **A link pane is a link**, because most sites refuse to be framed.

## Alternatives

- **A static page that reads `lineup.json`.** The lineup leaves hidden panes
  out, because it is what the remote may step through.
- **Screenshots from the renderer.** The renderer only draws the lineup, so
  hidden panes would be missing there too, and it would do more work for no gain.

## Consequences

- A pane still laid out at 1280×720 is framed correctly here without the canvas
  tag, so moving producers to the new canvas (#113) needs no change in it.
- A pane that ever needs a script would not work here, because the frames are
  sandboxed. The pane contract already forbids scripts.
