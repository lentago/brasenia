"""The shopping pane: what is on the household's shopping list, big enough to read across the room.

The list is a Home Assistant ``todo`` entity, read with ``todo.get_items``
(an answer-only service, like ``weather.get_forecasts``). The household's list
is the Alexa one (``todo.alexa_shopping_list``, from the Alexa Devices
integration): Amazon pushes list changes to Home Assistant, so an item added
by voice reaches the pane on the producer's next cycle.

Only open items show (``needs_action``), in the list's own order. They fill
up to three columns of fixed-height rows, using only as many columns as the
list needs; a list longer than that ends in "+N more" rather than running
off the band.
"""

import html

from .style import clock, page

TITLE = "Shopping"
DEFAULT_ENTITY = "todo.alexa_shopping_list"
BAND, BAND_TEXT = "#1f3a2a", "#cde8d4"
COLUMNS, ROWS = 3, 12
ROW_H = 63

CSS = """
.list { margin-top: 24px; height: 819px; display: grid; gap: 0 24px; align-content: start; }
.col { background: #172025; border-radius: 15px; padding: 12px 24px; box-sizing: border-box;
  height: 819px; overflow: hidden; }
.item { height: %(row)dpx; line-height: %(row)dpx; font-size: 42px; white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis; }
.item::before { content: "\\25A2"; color: #66bb6a; margin-right: 18px; font-size: 36px; }
.more { height: %(row)dpx; line-height: %(row)dpx; color: #9fb0b8; font-style: italic; }
.empty { margin-top: 24px; height: 819px; display: flex; align-items: center; justify-content: center;
  font-size: 54px; color: #73858e; font-style: italic; background: #172025; border-radius: 15px; }
""" % {"row": ROW_H}


def open_items(items):
    """The summaries of the items still to buy, in the list's order, blanks dropped."""
    out = []
    for item in items or ():
        if not isinstance(item, dict) or item.get("status", "needs_action") != "needs_action":
            continue
        summary = str(item.get("summary") or "").strip()
        if summary:
            out.append(summary)
    return out


def layout(names, columns=COLUMNS, rows=ROWS):
    """Split ``names`` into at most ``columns`` columns of ``rows`` rows each.

    Returns ``(columns of names, hidden count)``. When the list is longer than
    the band holds, the last row of the last column becomes "+N more", so the
    count always covers every item not shown.
    """
    room = columns * rows
    if len(names) <= room:
        shown, hidden = names, 0
    else:
        shown, hidden = names[:room - 1], len(names) - (room - 1)
    cols = [shown[i:i + rows] for i in range(0, len(shown), rows)]
    return cols, hidden


def render_shopping(name, items, now, tz):
    """The whole pane page for the list called ``name`` holding ``items`` (todo.get_items items)."""
    e = html.escape
    names = open_items(items)
    count = len(names)
    summary = "Nothing to buy" if not count else ("1 item" if count == 1 else "%d items" % count)
    if not names:
        body = '<div class="empty">The shopping list is empty</div>'
    else:
        cols, hidden = layout(names)
        parts = []
        for i, col in enumerate(cols):
            rows = "".join('<div class="item">%s</div>' % e(n) for n in col)
            if hidden and i == len(cols) - 1:
                rows += '<div class="more">+%d more</div>' % hidden
            parts.append('<div class="col">%s</div>' % rows)
        # As many columns as the list fills, each a share of the width, so a
        # short list reads as one wide card rather than a narrow strip.
        body = '<div class="list" style="grid-template-columns: repeat(%d, 1fr)">%s</div>' % (
            len(cols), "".join(parts))
    foot = "%s · updated %s" % (name, clock(now, tz))
    return page(TITLE, BAND, BAND_TEXT, CSS, e(TITLE), e(summary), body, foot)
