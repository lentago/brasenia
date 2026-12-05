"""The homework pane: a kid-facing checklist that shows progress loudly, from across the room.

The list is a Home Assistant ``todo`` entity (a Local To-do list, say
``todo.homework``), read with ``todo.get_items`` for both open
(``needs_action``) and finished (``completed``) items. A parent adds items in
Home Assistant; whoever does the homework ticks them off there, or on a
touch screen that writes to the same list. The wall can't be touched (the
Roku remote peeks, it never decides: ADR-0012), so this pane is the
scoreboard, not the checkbox: it shows what is done as boldly as what is
left, and turns into a celebration when everything is ticked.

High-feedback on purpose:

- every item has its own bright color, kept from its place in the list, and
  a finished item is drawn *brighter* (a filled check), not greyed out;
- a segmented progress bar under the header fills one colored segment per
  finished item, so progress reads at a glance with no words;
- the header counts "3 of 5 done", and when the last item is ticked the band
  goes gold and the list gives way to an "All done!" card.

Items stay in the list's own order, so nothing jumps when one is ticked. Up
to ``ROWS`` items fill one column, up to twice that two columns; a longer
list ends in "+N more". Clearing finished items for the next day is the list
owner's job in Home Assistant (``todo.remove_completed_items`` on a schedule),
not this producer's: the pane only reads.

The page is static, like every pane: the wall is a 5 fps video of a rendered
frame, so there is no animation or sound here. The instant, satisfying moment
of ticking an item belongs to the Roku app's checklist (ADR-0025): OK on the
remote opens it over the video, it draws and sounds each tick at once, and
posts the tick to pub-signals (``signals/homework.jsonl``). This module reads
those signals back for the producer to apply, and writes ``items.json``, the
list the app draws from, beside ``pane.html``.
"""

import html
import json
from datetime import datetime, timedelta, timezone

from .style import clock, page

TITLE = "Homework"
HINT = "OK on the remote to tick"
NAMESPACE = "homework"       # pub-signals namespace the Roku app posts to
ACTIONS = {"done": "completed", "undo": "needs_action"}
STALE = timedelta(minutes=10)  # an older tick is not replayed after a restart
DEFAULT_ENTITY = ""  # off unless the household names a list (--homework todo.homework)
STATUSES = ("needs_action", "completed")

BAND, BAND_TEXT = "#3b2a6b", "#e6dcff"          # violet while there is work left
DONE_BAND, DONE_BAND_TEXT = "#8a6400", "#fff3c4"  # gold when it is all done
EMPTY_BAND, EMPTY_BAND_TEXT = "#1f3a3a", "#cde8e8"

# Bright, distinct, readable on the dark background; item i gets PALETTE[i % len].
PALETTE = ("#ff5c8a", "#ffb020", "#ffe14d", "#4cd97b", "#3ec7f5", "#7b8cff", "#c77dff")

COLUMNS, ROWS = 2, 7
ROW_H, ROW_GAP = 84, 12
BAR_H = 60

CSS = """
.bar { margin-top: 24px; height: %(bar)dpx; display: flex; gap: 9px; }
.seg { flex: 1; border-radius: 12px; border: 4px solid var(--c); box-sizing: border-box;
  background: #172025; }
.seg.done { background: var(--c); }
.list { margin-top: 24px; display: grid; gap: 0 24px; align-content: start; }
.col { display: flex; flex-direction: column; gap: %(gap)dpx; }
.item { height: %(row)dpx; display: flex; align-items: center; gap: 24px; padding: 0 24px;
  border-radius: 15px; background: #172025; border-left: 12px solid var(--c); box-sizing: border-box; }
.box { flex: none; width: 54px; height: 54px; border-radius: 12px; border: 6px solid var(--c);
  box-sizing: border-box; display: flex; align-items: center; justify-content: center;
  font-size: 39px; line-height: 39px; font-weight: bold; color: #0f1518; }
.item.done .box { background: var(--c); }
.name { font-size: 48px; line-height: %(row)dpx; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis; }
.item.done .name { color: var(--c); font-weight: bold; }
.more { height: %(row)dpx; line-height: %(row)dpx; padding-left: 36px; color: #9fb0b8;
  font-style: italic; font-size: 39px; }
.cheer { margin-top: 24px; height: 711px; border-radius: 15px; box-sizing: border-box;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 30px;
  background: #241d06; border: 6px solid #ffd54a; }
.cheer .big { font-size: 150px; line-height: 165px; font-weight: bold; color: #ffd54a; }
.cheer .stars { font-size: 84px; line-height: 90px; letter-spacing: 24px; }
.cheer .small { font-size: 42px; line-height: 51px; color: #fff3c4; }
.empty { margin-top: 24px; height: 795px; display: flex; align-items: center; justify-content: center;
  font-size: 54px; color: #73858e; font-style: italic; background: #172025; border-radius: 15px; }
""" % {"bar": BAR_H, "row": ROW_H, "gap": ROW_GAP}


def entries(items):
    """``(summary, done)`` for each item with a summary, in the list's order."""
    return [(summary, done) for _, summary, done in keyed(items)]


def keyed(items):
    """``(key, summary, done)`` for each item with a summary, in the list's
    order. The key is the item's uid, or its summary when it has none
    (``todo.update_item`` takes either)."""
    out = []
    for item in items or ():
        if not isinstance(item, dict):
            continue
        status = item.get("status", "needs_action")
        if status not in STATUSES:
            continue
        summary = str(item.get("summary") or "").strip()
        if summary:
            uid = str(item.get("uid") or "").strip() or summary
            out.append((uid, summary, status == "completed"))
    return out


def items_doc(name, items, now):
    """``items.json``: the list as the Roku app's checklist draws it."""
    rows = keyed(items)
    return json.dumps({
        "schema": 1,
        "title": TITLE,
        "list": name,
        "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "done": sum(1 for _, _, d in rows if d),
        "items": [{"id": k, "summary": s, "done": d, "color": color(i)}
                  for i, (k, s, d) in enumerate(rows)],
    }, indent=2, ensure_ascii=False) + "\n"


def parse_ts(text):
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def new_ticks(lines, now, seen):
    """The ticks in pub-signals log ``lines`` not yet applied, oldest first.

    Each is ``(key, item id, status)``: ``key`` identifies the line, for
    ``seen``, which the caller keeps; ``status`` is the Home Assistant status
    the action asks for. Lines older than STALE, from the future, with an
    unknown action or not JSON are skipped, so a restart never replays an
    afternoon's ticks and a bad line never stops the rest."""
    out = []
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        sid, action, ts = rec.get("id"), rec.get("action"), parse_ts(rec.get("ts"))
        if not isinstance(sid, str) or not sid or action not in ACTIONS or ts is None:
            continue
        if now - ts > STALE or ts - now > timedelta(minutes=1):
            continue
        key = (rec.get("ts"), sid, action, rec.get("client"))
        if key in seen:
            continue
        out.append((key, sid, ACTIONS[action]))
    return out


def color(i):
    return PALETTE[i % len(PALETTE)]


def layout(count, columns=COLUMNS, rows=ROWS):
    """How ``count`` items fill at most ``columns`` columns of ``rows``.

    Returns ``(column sizes, hidden count)``. When the list is longer than the
    band holds, the last slot becomes "+N more", so the count covers every
    item not shown.
    """
    room = columns * rows
    shown, hidden = (count, 0) if count <= room else (room - 1, count - (room - 1))
    sizes = [min(rows, shown - start) for start in range(0, shown, rows)]
    return sizes, hidden


def summary_line(done, total):
    if not total:
        return "Nothing on the list"
    if done == total:
        return "All %d done!" % total if total > 1 else "Done!"
    return "%d of %d done" % (done, total)


def render_homework(name, items, now, tz):
    """The whole pane page for the list called ``name`` holding ``items`` (todo.get_items items)."""
    e = html.escape
    rows = entries(items)
    total = len(rows)
    done = sum(1 for _, d in rows if d)
    foot = "%s · updated %s · %s" % (name, clock(now, tz), HINT)

    if not total:
        body = '<div class="empty">Nothing on the homework list yet</div>'
        return page(TITLE, EMPTY_BAND, EMPTY_BAND_TEXT, CSS, e(TITLE), e(summary_line(0, 0)),
                    body, foot)

    bar = '<div class="bar">%s</div>' % "".join(
        '<div class="seg%s" style="--c: %s"></div>' % (" done" if d else "", color(i))
        for i, (_, d) in enumerate(rows))

    if done == total:
        stars = "".join('<span style="color: %s">★</span>' % color(i) for i in range(5))
        what = "1 thing checked off" if total == 1 else "%d things checked off" % total
        body = bar + (
            '<div class="cheer"><div class="stars">%s</div>'
            '<div class="big">All done!</div><div class="small">%s</div></div>' % (stars, what))
        return page(TITLE, DONE_BAND, DONE_BAND_TEXT, CSS, e(TITLE), e(summary_line(done, total)),
                    body, foot)

    sizes, hidden = layout(total)
    cols, start = [], 0
    for k, size in enumerate(sizes):
        cells = []
        for i in range(start, start + size):
            summary, d = rows[i]
            cells.append(
                '<div class="item%s" style="--c: %s"><div class="box">%s</div>'
                '<div class="name">%s</div></div>'
                % (" done" if d else "", color(i), "✔" if d else "", e(summary)))
        if hidden and k == len(sizes) - 1:
            cells.append('<div class="more">+%d more</div>' % hidden)
        cols.append('<div class="col">%s</div>' % "".join(cells))
        start += size
    body = bar + '<div class="list" style="grid-template-columns: repeat(%d, 1fr)">%s</div>' % (
        len(cols), "".join(cols))
    return page(TITLE, BAND, BAND_TEXT, CSS, e(TITLE), e(summary_line(done, total)), body, foot)
