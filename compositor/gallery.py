"""The gallery: viewport/index.html, every pane on the bus as one web page (ADR-0027).

A page for people (not a pane), so like the configurator it carries a small
inline script. ``http://pub.lan/viewport/`` shows each live pane at once, scaled
to fit a card, whether or not it is on the wall: the wall shows one pane, and
this is where to look at the others from a laptop or a phone. A card opens to
fill the window (``#<pane-id>``, so one pane can be linked to).

Panes are framed as they are, never copied: a card is the pane's own
``pane.html`` in a sandboxed frame, laid out at its own canvas (ADR-0019). A
hidden pane (ADR-0024) is off the wall, not secret, so it is here and says so.
Expired and unreadable panes are left to the rubric board. A link pane is a
link, because most sites refuse to be framed.

The script asks for this page again every ``POLL_S`` and swaps only the frames
whose ``rev`` changed, so nothing flickers. This page decides nothing and
writes nothing.

``render`` returns the page and a key (a hash of the body), as the other pages
do, so the caller can skip rewrites that would change nothing.
"""

import hashlib
import html
import re

from . import rubric

POLL_S = 15
DEFAULT_CANVAS = (1280, 720)
_CANVAS = re.compile(r'<meta\s+name="brasenia-canvas"\s+content="(\d{3,4})x(\d{3,4})"', re.I)
SHOWN = ("showing", "outranked", "hidden", "off")
BADGE = {"showing": "on the wall now", "hidden": "hidden from the wall", "off": "not shown on the wall"}


def canvas_of(head):
    """The canvas a pane declares in the start of its page (ADR-0019), or the
    1280x720 one a pane without the tag is laid out at."""
    m = _CANVAS.search(head)
    return (int(m.group(1)), int(m.group(2))) if m else DEFAULT_CANVAS


CSS = """
:root { color-scheme: dark; }
html, body { margin: 0; padding: 0; background: #0e1612; color: #d8e4dc;
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
body.locked { overflow: hidden; }
main { max-width: 1900px; margin: 0 auto; padding: 24px 16px 40px; }
h1 { margin: 0; font-size: 28px; color: #e0a81c; }
.sub { margin: 4px 0 20px; color: #8fa89a; }
a { color: #9fd3b4; }
a:focus-visible { outline: 2px solid #e0a81c; outline-offset: 2px; }
#grid { display: grid; gap: 20px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 460px), 1fr)); }
.view { position: relative; background: #15211b; border: 1px solid #24372d; border-radius: 10px;
  overflow: hidden; display: flex; flex-direction: column; }
.card.showing .view { border-color: #e0a81c; }
.card:hover .view { border-color: #4d7560; }
.bar { display: flex; gap: 10px; align-items: baseline; padding: 8px 14px; }
.bar h2 { margin: 0; font-size: 17px; font-weight: 600; flex: 1 1 auto; min-width: 0; }
.bar h2 a { color: #e8efe9; text-decoration: none; }
.bar h2 a::after { content: ""; position: absolute; inset: 0; z-index: 1; }
.badge { font-size: 13px; color: #8fa89a; white-space: nowrap; }
.showing .badge { color: #e0a81c; font-weight: 600; }
.nav { display: none; gap: 14px; white-space: nowrap; }
.frame { position: relative; overflow: hidden; aspect-ratio: 16 / 9; background: #0e1612; }
.stage { position: relative; overflow: hidden; margin: auto; }
iframe { position: absolute; left: 0; top: 0; border: 0; transform-origin: 0 0; pointer-events: none; }
.link { padding: 20px 14px; overflow-wrap: anywhere; position: relative; z-index: 2; }
.card.open .view { position: fixed; inset: 0; z-index: 10; border: 0; border-radius: 0; }
.card.open .frame { flex: 1 1 auto; aspect-ratio: auto; min-height: 0; overflow: auto; display: flex; }
.card.open .stage { flex: none; }
.card.open .nav { display: flex; }
.card.open .bar h2 a::after { content: none; }
footer { margin-top: 28px; font-size: 14px; color: #8fa89a; }
@media (max-width: 600px) { .card.open .badge { display: none; } }
"""

# MIN_SCALE keeps an opened pane readable on a phone (30 px text at 12 px): the
# pane is then wider than the screen, and scrolls.
SCRIPT = """
const POLL_MS = %d, MIN_SCALE = 0.4;
const grid = document.getElementById("grid");

function fit(card) {
  const frame = card.querySelector(".frame");
  if (!frame) return;
  const w = +card.dataset.w, h = +card.dataset.h, stage = frame.firstElementChild;
  let s = frame.clientWidth / w;
  if (card.classList.contains("open")) s = Math.max(Math.min(s, frame.clientHeight / h), MIN_SCALE * 1920 / w);
  stage.style.width = w * s + "px";
  stage.style.height = h * s + "px";
  for (const f of stage.children) {
    f.style.width = w + "px"; f.style.height = h + "px"; f.style.transform = "scale(" + s + ")";
  }
}
const sizes = new ResizeObserver((seen) => { for (const e of seen) fit(e.target.closest(".card")); });
function watch(card) {
  const frame = card.querySelector(".frame");
  if (frame) sizes.observe(frame);
  fit(card);
}

function openCard() {
  const id = location.hash.slice(1);   // ids are plain ASCII, nothing to decode
  let any = false;
  for (const card of grid.children) {
    const on = card.id === id;
    if (on && !card.classList.contains("open")) card.style.height = card.offsetHeight + "px";
    if (!on) card.style.height = "";
    card.classList.toggle("open", on);
    any = any || on;
    fit(card);
  }
  document.body.classList.toggle("locked", any);
}
function step(by) {
  const cards = [...grid.children], at = cards.findIndex((c) => c.classList.contains("open"));
  if (at >= 0) location.replace("#" + cards[(at + by + cards.length) %% cards.length].id);
}
addEventListener("hashchange", openCard);
addEventListener("keydown", (ev) => {
  if (!document.body.classList.contains("locked")) return;
  if (ev.key === "Escape") location.hash = "all";
  else if (ev.key === "ArrowRight") step(1);
  else if (ev.key === "ArrowLeft") step(-1);
});
grid.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-step]");
  if (b) { ev.preventDefault(); step(+b.dataset.step); }
});

// A new revision loads on top of the old one and replaces it once drawn. A new
// element, not a new src: changing src would add a step to the Back button.
function swap(card, next) {
  const stage = card.querySelector(".stage"), now = stage.lastElementChild;
  const f = next.querySelector("iframe");
  f.style.visibility = "hidden";
  f.addEventListener("load", () => {
    f.style.visibility = "";
    while (f.previousElementSibling) f.previousElementSibling.remove();
  }, {once: true});
  now.after(f);
  fit(card);
}
async function poll() {
  if (document.hidden) return;
  let page;
  try {
    const r = await fetch(location.pathname, {cache: "no-store"});
    if (!r.ok) return;
    page = new DOMParser().parseFromString(await r.text(), "text/html").getElementById("grid");
  } catch (e) { return; }
  if (!page) return;
  const old = new Map([...grid.children].map((c) => [c.id, c]));
  const kind = (c) => [c.dataset.w, c.dataset.h, c.dataset.link].join();
  [...page.children].forEach((next, i) => {
    let card = old.get(next.id);
    if (card && kind(card) === kind(next)) {
      old.delete(next.id);
      if (card.dataset.rev !== next.dataset.rev) swap(card, next);
      card.dataset.rev = next.dataset.rev;
      card.className = next.className + (card.classList.contains("open") ? " open" : "");
      card.querySelector("h2 a").textContent = next.querySelector("h2 a").textContent;
      card.querySelector(".badge").textContent = next.querySelector(".badge").textContent;
    } else {
      card = document.importNode(next, true);
    }
    // Moving a frame reloads it, so a card moves only when its place changed.
    if (grid.children[i] !== card) { grid.insertBefore(card, grid.children[i] || null); watch(card); }
  });
  for (const gone of old.values()) gone.remove();
  document.getElementById("empty").hidden = grid.children.length > 0;
  openCard();
}

for (const card of grid.children) watch(card);
openCard();
setInterval(poll, POLL_MS);
document.addEventListener("visibilitychange", poll);
""" % (POLL_S * 1000)


def _order(item):
    """Urgent classes first; the resting panes keep one order (by title),
    whichever of them is on the wall."""
    urgent = item["class"] not in ("ambient", "briefing")
    return (0, -item["priority"], item["title"].lower(), item["id"]) if urgent else (1, 0, item["title"].lower(), item["id"])


def _card(item):
    e = html.escape
    badge = BADGE.get(item["status"], "")
    if item["url"]:
        w = h = ""
        body = '<div class="link">A web page: <a href="%s">%s</a></div>' % (e(item["url"]), e(item["url"]))
        alone = item["url"]
    else:
        w, h = item["canvas"]
        alone = item["page"]
        body = ('<div class="frame"><div class="stage"><iframe sandbox="" tabindex="-1" title="%s" src="%s?rev=%s">'
                '</iframe></div></div>' % (e(item["title"]), e(item["page"]), e(item["rev"] or "")))
    return ('<article class="card %s" id="%s" data-rev="%s" data-w="%s" data-h="%s" data-link="%s"><div class="view">'
            '<div class="bar"><h2><a href="#%s">%s</a></h2><span class="badge">%s</span>'
            '<span class="nav"><a href="#" data-step="-1" aria-label="Previous pane">‹ Prev</a>'
            '<a href="#" data-step="1" aria-label="Next pane">Next ›</a>'
            '<a href="%s">On its own</a><a href="#all">Close</a></span></div>%s</div></article>'
            % (item["status"], e(item["id"]), e(item["rev"] or ""), w, h, e(item["url"] or ""),
               e(item["id"]), e(item["title"]), badge, e(alone), body))


def render(rows, brief, canvas):
    """Return ``(html, key)``. ``rows`` is what ``rubric.explain`` returned,
    ``brief`` the briefing slot (shown when no pane here carries the same
    brief), and ``canvas`` a function from a page's path under ``viewport/``
    and its rev to the ``(width, height)`` it is laid out at."""
    items = []
    for r in rows:
        if r["status"] not in SHOWN:
            continue
        page = "panes/%s/pane.html" % r["id"]
        url = r["source"]["url"] if r.get("source") is not None else None
        items.append({"id": r["id"], "title": r["title"], "class": r["class"], "priority": r["priority"],
                      "status": r["status"], "rev": r.get("rev"), "page": page, "url": url,
                      "canvas": None if url else canvas(page, r.get("rev"))})
    if brief["present"] and brief.get("pane") not in {i["id"] for i in items}:
        items.append({"id": "_briefing", "title": brief["title"], "class": "briefing",
                      "priority": rubric.PRIORITY["briefing"], "status": "outranked", "rev": brief.get("rev"),
                      "page": "briefing/pane.html", "url": None,
                      "canvas": canvas("briefing/pane.html", brief.get("rev"))})
    items.sort(key=_order)
    body = """<header><h1>brasenia panes</h1>
<p class="sub">Every pane the wall display can show, live. Pick one to fill the window.
<a href="rubric.html">What is on the wall, and why</a> · <a href="configure.html">Hide or show panes</a></p></header>
<noscript><p>The panes are scaled by a script, so this page needs JavaScript. The plain pages are in <a href="panes/">panes/</a>.</p></noscript>
<div id="grid">%s</div>
<p id="empty"%s>No pane is live right now.</p>
<footer>Panes update here on their own. An expired pane is listed on the <a href="rubric.html">rubric board</a>, not here.</footer>""" % (
        "\n".join(_card(i) for i in items), " hidden" if items else "")
    key = hashlib.sha1((CSS + SCRIPT + body).encode("utf-8")).hexdigest()
    page = """<!doctype html>
<!-- gallery:%s -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>brasenia panes</title>
<style>%s</style>
</head>
<body>
<main>
%s
</main>
<script>%s</script>
</body>
</html>
""" % (key, CSS, body, SCRIPT)
    return page, key


def key_of(page_text):
    """The key a rendered page carries, or None."""
    m = re.search(r"<!-- gallery:([0-9a-f]+) -->", page_text)
    return m.group(1) if m else None
