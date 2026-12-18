"""The home pane: everything Home Assistant knows about the house, at a glance.

``summarize`` picks entities by domain and device class, so it works on any
Home Assistant without a list to maintain:

* **Alarm**: every ``alarm_control_panel``.
* **People**: every ``person``, except one whose state is ``unknown`` (a
  service account that never reports a location).
* **Climate**: every ``climate`` entity: the temperature, the set point, what
  it is doing and the humidity.
* **Doors & windows**: ``binary_sensor`` entities of class door, garage_door,
  window or opening, and ``cover`` entities of class garage, door, gate or
  window (not blinds or shades). Open ones come first.
* **Locks**: every ``lock``.
* **Water**: ``binary_sensor`` entities of class moisture (leak and rain
  sensors). A wet one is red.
* **Motion**: ``binary_sensor`` entities of class motion or occupancy. One
  that sees movement is amber.
* **Lights**: the ``light`` entities that are on, with their brightness. A
  light that belongs to a light group (a ``light`` with an ``entity_id`` list)
  is skipped, so a room is one line and not one per bulb; a light in no group
  counts on its own.
* **Now playing**: the ``media_player`` entities that are playing or paused,
  one line per group (a Sonos group's followers are skipped), and every TV
  (device class ``tv``) whatever its state: one that is on shows what it is
  showing, and the ones that are off, in standby or offline share one row
  per state ("Basement TV, Upstairs TV · Off").

The header leads with the date and a one-line weather summary from the first
``weather`` entity; the weather pane has the detail.

A switch has no device class that says what it means, so the household names
the ones it wants: ``lights`` maps switch entity ids to names and counts them
under Lights on while on (a porch light on a switch), and ``blocks`` maps them
to names for a **Blocks** card, Blocked while on and Allowed while off (a
Firewalla rule that blocks the kids' TVs). A name may be empty: the entity's
own name is used.

``hide`` drops entity ids the household doesn't want on the wall.
``render_home`` lays them out in three columns: Alarm, People, Locks and
Water; Climate (two-line rows), Now playing and Blocks; Doors & windows,
Motion and Lights. Rows are one line high, or two for climate and for what
is playing (an off TV is one line). The pane never scrolls: each column's
height is shared out among its cards, so a long list ends in "+N more"
instead of pushing the others off the band, and the space a cut list leaves
unused goes to the cuts that show the most more rows.
"""

import html
import itertools

from .style import AMBER, BLUE, allot, clock, degrees, page, whole
from .weather import CONDITIONS, pick

TITLE = "Home"
BAND, BAND_TEXT = "#1b3049", "#c9dbf0"
ROW_H, CLIMATE_ROW_H, CARD_CHROME, GAP, COLUMN_H = 38, 64, 52, 12, 550

OPENING_SENSORS = ("door", "garage_door", "window", "opening")
OPENING_COVERS = ("garage", "door", "gate", "window")
OFFLINE = ("unavailable", "unknown")
MOTION = {"on": ("Motion", "warn"), "off": ("Clear", "muted")}
PLAYING = {"playing": ("Playing", "ok"), "paused": ("Paused", "muted"), "buffering": ("Buffering", "muted")}
TV_OFF = {"off": ("Off", "muted"), "standby": ("Standby", "muted")}
BLOCK = {"on": ("Blocked", "bad"), "off": ("Allowed", "ok")}

ALARM = {
    "disarmed": ("Disarmed", "muted"), "armed_home": ("Armed home", "ok"),
    "armed_away": ("Armed away", "ok"), "armed_night": ("Armed night", "ok"),
    "armed_vacation": ("Armed vacation", "ok"), "armed_custom_bypass": ("Armed custom", "ok"),
    "arming": ("Arming", "warn"), "pending": ("Pending", "warn"),
    "disarming": ("Disarming", "warn"), "triggered": ("Triggered", "bad"),
}
OPENING = {
    "on": ("Open", "warn"), "off": ("Closed", "muted"), "open": ("Open", "warn"),
    "closed": ("Closed", "muted"), "opening": ("Opening", "warn"), "closing": ("Closing", "warn"),
}
LOCK = {
    "locked": ("Locked", "muted"), "unlocked": ("Unlocked", ""), "open": ("Open", "warn"),
    "locking": ("Locking", "warn"), "unlocking": ("Unlocking", "warn"),
    "opening": ("Opening", "warn"), "jammed": ("Jammed", "bad"),
}
WATER = {"off": ("Dry", "muted"), "on": ("Wet", "bad")}
ACTION = {"heating": ("heating", "heat"), "cooling": ("cooling", "cool"), "idle": ("idle", "muted"),
          "off": ("off", "faint"), "drying": ("drying", "muted"), "fan": ("fan", "muted"),
          "preheating": ("preheating", "heat"), "defrosting": ("defrosting", "muted")}

CSS = """
.cols { display: flex; gap: 18px; margin-top: 18px; height: 825px; }
.col { display: flex; flex-direction: column; gap: 18px; min-width: 0; }
.col.a { flex: 0 0 570px; }
.col.b { flex: 0 0 648px; }
.playing { height: 96px; box-sizing: border-box; padding: 6px 0; border-bottom: 1.5px solid #2a373e;
  display: grid; grid-template-columns: 1fr auto; grid-template-rows: 42px 42px;
  align-items: center; column-gap: 18px; }
.playing .name { font-weight: bold; }
.playing .what { grid-column: 1 / span 2; color: #9fb0b8; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis; }
.preset { color: %(blue)s; }
.col.c { flex: 1 1 auto; }
.card { flex: 0 0 auto; }
.row { height: 57px; box-sizing: border-box; display: flex; align-items: center; gap: 18px;
  border-bottom: 1.5px solid #2a373e; }
.name { flex: 1 1 auto; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.state { flex: 0 0 auto; white-space: nowrap; }
.climate { height: 96px; box-sizing: border-box; padding: 6px 0; border-bottom: 1.5px solid #2a373e;
  display: grid; grid-template-columns: 1fr auto; grid-template-rows: 42px 42px;
  align-items: center; column-gap: 18px; }
.climate .name { font-weight: bold; }
.climate .temp { grid-row: 1 / span 2; grid-column: 2; align-self: center; font-size: 51px;
  line-height: 60px; font-weight: bold; }
.climate .how { color: #9fb0b8; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.heat { color: %(heat)s; font-weight: bold; }
.cool { color: %(cool)s; font-weight: bold; }
.more { color: #9fb0b8; }
""" % {"heat": AMBER, "cool": BLUE, "blue": BLUE}


def summarize(states, hide=(), lights=None, blocks=None):
    """Home Assistant's state list → ``{group: [entry, ...]}`` for the pane.

    Entries are ``(name, label, tone)``, except climate and now playing, which
    are dicts. Unknown or unavailable entities read "Offline". ``lights`` and
    ``blocks`` map switch entity ids to the names to show ("" for the
    entity's own name).
    """
    hide, named_lights, blocks = set(hide), dict(lights or {}), dict(blocks or {})
    groups = {"alarm": [], "people": [], "climate": [], "openings": [], "locks": [], "water": [],
              "motion": [], "lights": [], "playing": [], "blocks": [], "weather": _weather(states)}
    idle_tvs = {}   # (label, tone) -> names of the TVs that are off, in standby or offline
    lights = [s for s in states if s["entity_id"].startswith("light.")]
    members = {m for s in lights if _is_group(s) for m in s["attributes"]["entity_id"] if isinstance(m, str)}
    for s in states:
        eid = s["entity_id"]
        if eid in hide:
            continue
        domain = eid.split(".", 1)[0]
        attrs = s.get("attributes") if isinstance(s.get("attributes"), dict) else {}
        state = s.get("state") if isinstance(s.get("state"), str) else "unknown"
        name = _name(attrs, eid)
        cls = attrs.get("device_class")
        if eid in blocks:
            groups["blocks"].append((blocks[eid] or name,) + _label(BLOCK, state))
        elif eid in named_lights:
            if state == "on":
                groups["lights"].append((named_lights[eid] or name, "On", ""))
        elif domain == "alarm_control_panel":
            groups["alarm"].append((name,) + _label(ALARM, state))
        elif domain == "person":
            if state == "unknown":
                continue
            groups["people"].append((name,) + _person(state))
        elif domain == "climate":
            groups["climate"].append(_climate(name, state, attrs))
        elif (domain == "binary_sensor" and cls in OPENING_SENSORS) or \
                (domain == "cover" and cls in OPENING_COVERS):
            groups["openings"].append((name,) + _label(OPENING, state))
        elif domain == "binary_sensor" and cls in ("motion", "occupancy"):
            groups["motion"].append((name,) + _label(MOTION, state))
        elif domain == "light" and state == "on" and (_is_group(s) or eid not in members):
            groups["lights"].append((name,) + _light(attrs))
        elif domain == "media_player" and cls == "tv":
            if state in TV_OFF or state in OFFLINE:
                idle_tvs.setdefault(_label(TV_OFF, state), []).append(name)
            else:
                groups["playing"].append(_playing(name, state, attrs))
        elif domain == "media_player" and state in PLAYING and _leads(eid, attrs):
            groups["playing"].append(_playing(name, state, attrs))
        elif domain == "lock":
            groups["locks"].append((name,) + _label(LOCK, state))
        elif domain == "binary_sensor" and cls == "moisture":
            groups["water"].append((name,) + _label(WATER, state))
    # the TVs that are not on share one row per state: "Basement TV, Upstairs TV · Off"
    for (label, tone), tvs in idle_tvs.items():
        groups["playing"].append((", ".join(sorted(tvs, key=str.lower)), label, tone))
    for key in ("alarm", "people", "locks", "water", "lights", "blocks"):
        groups[key].sort(key=lambda entry: entry[0].lower())
    # what needs a look first, then by name; offline last
    groups["openings"].sort(key=lambda entry: (_urgency(entry[2]), entry[0].lower()))
    groups["motion"].sort(key=lambda entry: (_urgency(entry[2]), entry[0].lower()))
    groups["climate"].sort(key=lambda c: c["name"].lower())
    # playing (or about to), then paused, then a TV that is merely on, then the TVs that are off
    groups["playing"].sort(key=lambda m: ({"playing": 0, "buffering": 0, "paused": 1}.get(m["state"], 2),
                                          m["name"].lower()) if isinstance(m, dict) else (3, m[0].lower()))
    return groups


def render_home(groups, now, tz):
    """pane.html: the home at 1920×1080."""
    columns = (("a", [("Alarm", groups["alarm"]), ("People", groups["people"]),
                      ("Locks", _collapse(groups["locks"], "locked")),
                      ("Water", _collapse(groups["water"], "dry"))]),
               ("b", [("Climate", groups["climate"]), ("Now playing", groups["playing"]),
                      ("Blocks", groups["blocks"])]),
               ("c", [("Doors & windows", _collapse(groups["openings"], "closed")),
                      ("Motion", _collapse(groups["motion"], "clear")),
                      ("Lights on", groups["lights"])]))
    body = '<div class="cols">%s</div>' % "".join(
        '<div class="col %s">%s</div>' % (key, _column(cards)) for key, cards in columns)
    if not any(v for k, v in groups.items() if k != "weather"):
        body = '<div class="cols"><div class="card none" style="flex:1">Home Assistant lists nothing ' \
               'for this pane yet.</div></div>'
    return page("Home", BAND, BAND_TEXT, CSS, "Home", _summary(groups, now, tz), body,
                "Home Assistant · as of %s" % clock(now, tz))


def _collapse(entries, word):
    """Entries that need a look, then one row counting the quiet ones ("5 closed", "All 2 dry").

    Quiet is the ``muted`` tone: a closed door, a locked lock, a dry sensor, a clear
    motion sensor. Open, unlocked, wet, moving and offline entries keep their own rows.
    """
    loud = [entry for entry in entries if entry[2] != "muted"]
    quiet = len(entries) - len(loud)
    if quiet:
        loud.append(("%s%d %s" % ("All " if not loud else "", quiet, word), "", "muted"))
    return loud


def _column(cards):
    """The cards of one column, its 825 px shared out (small cards whole, then evenly)."""
    cards = [c for c in cards if c[1]]
    if not cards:
        return ""
    budget = COLUMN_H - (len(cards) - 1) * GAP
    space = allot([CARD_CHROME + sum(map(_height, entries)) for _, entries in cards], budget)
    floor = [len(_fit(entries, px - CARD_CHROME)[0]) for (_, entries), px in zip(cards, space)]
    keeps = _spend(cards, floor, budget - len(cards) * CARD_CHROME)
    return "".join(_card(title, entries, keep) for (title, entries), keep in zip(cards, keeps))


def _spend(cards, floor, room):
    """How many rows each card shows: at least ``floor`` (the even split), and the
    space the cut cards left unused spent where it shows the most more rows; among
    equal counts, the arrangement that takes the least room. Never more than ``room``."""
    lists = [entries for _, entries in cards]
    best, best_key = floor, None
    slack = room - sum(_rows_h(e, k) for e, k in zip(lists, floor))
    # a row costs at least ROW_H, and showing the whole list frees its "+N more" row
    ranges = [range(k, min(len(e), k + (max(slack, 0) + ROW_H) // ROW_H) + 1) for e, k in zip(lists, floor)]
    for keeps in itertools.product(*ranges):
        used = sum(_rows_h(e, k) for e, k in zip(lists, keeps))
        if used > room and keeps != tuple(floor):
            continue
        key = (sum(keeps), -used)
        if best_key is None or key > best_key:
            best, best_key = list(keeps), key
    return best


def _rows_h(entries, keep):
    """The height of a card's first ``keep`` rows, and of its "+N more" row when some are left."""
    return sum(map(_height, entries[:keep])) + (ROW_H if keep < len(entries) else 0)


def _card(title, entries, keep):
    e = html.escape
    shown, extra = entries[:keep], len(entries) - keep
    cells = []
    for entry in shown:
        if isinstance(entry, dict) and "what" in entry:
            cells.append(_playing_row(entry))
        elif isinstance(entry, dict):
            cells.append(_climate_row(entry))
        else:
            name, label, tone = entry
            cells.append('<div class="row%s"><span class="name">%s</span><span class="state %s">%s</span></div>'
                         % (" muted" if not label else "", e(name), tone, e(label)))
    if extra:
        cells.append('<div class="row more">+%d more</div>' % extra)
    return '<div class="card"><h2>%s</h2>%s</div>' % (e(title), "".join(cells))


def _height(entry):
    """A climate or now-playing row is two lines high; every other row, "+N more" included, one."""
    return CLIMATE_ROW_H if isinstance(entry, dict) else ROW_H


def _fit(entries, room):
    """``(shown, extra)``: all of them when they fit in ``room`` (one always does), else as
    many as fit, in order, above a one-line "+N more" row."""
    if len(entries) <= 1 or sum(map(_height, entries)) <= room:
        return entries, 0
    keep, used = 0, ROW_H
    for entry in entries:
        if used + _height(entry) > room:
            break
        keep, used = keep + 1, used + _height(entry)
    return entries[:keep], len(entries) - keep


def _climate_row(c):
    e = html.escape
    label, tone = c["action"]
    how = " · ".join(x for x in (c["set"], '<span class="%s">%s</span>' % (tone, e(label)) if label else "",
                                 '<span class="preset">%s</span>' % e(c["preset"]) if c["preset"] else "",
                                 c["humidity"]) if x)
    return ('<div class="climate"><span class="name">%s</span><span class="temp">%s</span>'
            '<span class="how">%s</span></div>' % (e(c["name"]), e(c["current"]), how))


def _summary(groups, now, tz):
    parts = [now.astimezone(tz).strftime("%A, %b %-d")]
    if groups["weather"]:
        parts.append(html.escape(groups["weather"]))
    opened = sum(1 for _, _, tone in groups["openings"] if tone == "warn")
    wet = sum(1 for _, _, tone in groups["water"] if tone == "bad")
    triggered = any(tone == "bad" for _, _, tone in groups["alarm"])
    if triggered:
        parts.append('<span class="bad">Alarm triggered</span>')
    if wet:
        parts.append('<span class="bad">%d wet</span>' % wet)
    if groups["openings"]:
        parts.append("%d open" % opened if opened else "All closed")
    away = sum(1 for _, label, _ in groups["people"] if label != "Home")
    if groups["people"]:
        parts.append("everyone home" if not away else "%d of %d home" % (len(groups["people"]) - away,
                                                                       len(groups["people"])))
    return " · ".join(parts)


def _label(table, state):
    if state in OFFLINE:
        return ("Offline", "faint")
    return table.get(state, (state.replace("_", " ").capitalize(), ""))


def _person(state):
    if state == "home":
        return ("Home", "ok")
    if state == "not_home":
        return ("Away", "muted")
    if state == "unavailable":
        return ("Offline", "faint")
    return (state, "")   # the name of the zone they are in


def _climate(name, state, attrs):
    if state in OFFLINE:
        return {"name": name, "current": "–", "set": "", "action": ("Offline", "faint"), "humidity": "",
                "preset": ""}
    low, high = attrs.get("target_temp_low"), attrs.get("target_temp_high")
    if attrs.get("temperature") is not None:
        target = "set " + degrees(attrs.get("temperature"))
    elif low is not None and high is not None:
        target = "%s–%s" % (degrees(low), degrees(high))
    else:
        target = ""
    action = attrs.get("hvac_action")
    if state == "off":
        act = ("off", "faint")
        target = ""
    elif isinstance(action, str) and action:
        act = ACTION.get(action, (action, "muted"))
    else:
        act = (state.replace("_", " "), "muted")
    humidity = attrs.get("current_humidity")
    preset = attrs.get("preset_mode")
    return {"preset": preset.replace("_", " ") if isinstance(preset, str) and preset.lower() != "none"
            else "", "name": name, "current": degrees(attrs.get("current_temperature")), "set": target,
            "action": act, "humidity": "%d%% RH" % whole(humidity)
            if isinstance(humidity, (int, float)) and not isinstance(humidity, bool) else ""}


def _weather(states):
    """"44° partly cloudy" from the first weather entity, or "" when there is none or it is offline."""
    entity = pick(states)
    if entity is None or entity.get("state") in OFFLINE or not isinstance(entity.get("state"), str):
        return ""
    attrs = entity.get("attributes") if isinstance(entity.get("attributes"), dict) else {}
    label = CONDITIONS.get(entity["state"], (entity["state"].replace("-", " ").capitalize(),))[0]
    temp = degrees(attrs.get("temperature"))
    return label.lower() if temp == "–" else "%s %s" % (temp, label.lower())


def _is_group(state):
    attrs = state.get("attributes")
    members = attrs.get("entity_id") if isinstance(attrs, dict) else None
    return isinstance(members, list) and bool(members)


def _light(attrs):
    """A light that is on: "On", or its brightness ("60%") when it dims."""
    brightness = attrs.get("brightness")
    if isinstance(brightness, (int, float)) and not isinstance(brightness, bool):
        return ("%d%%" % whole(brightness * 100 / 255), "")
    return ("On", "")


def _leads(entity_id, attrs):
    """False for a player that follows another in a speaker group (Sonos lists the leader first)."""
    members = attrs.get("group_members")
    return not (isinstance(members, list) and members and members[0] != entity_id)


def _playing(name, state, attrs):
    """A playing speaker group or a TV that is on: its name, state and what it shows.

    What it shows is the title and artist, else the app (a TV's), else the source.
    """
    title, artist = attrs.get("media_title"), attrs.get("media_artist")
    what = " · ".join(x.strip() for x in (title, artist) if isinstance(x, str) and x.strip())
    for fallback in ("app_name", "source"):
        value = attrs.get(fallback)
        if not what and isinstance(value, str) and value.strip():
            what = value.strip()
    label, tone = PLAYING.get(state, ("On", "muted"))
    return {"name": name, "state": state, "label": label, "tone": tone, "what": what or "–"}


def _playing_row(m):
    e = html.escape
    return ('<div class="playing"><span class="name">%s</span><span class="state %s">%s</span>'
            '<span class="what">%s</span></div>' % (e(m["name"]), m["tone"], e(m["label"]), e(m["what"])))


def _urgency(tone):
    return {"bad": 0, "warn": 0, "": 1, "muted": 1, "ok": 1}.get(tone, 2)


def _name(attrs, entity_id):
    name = attrs.get("friendly_name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return entity_id.split(".", 1)[1].replace("_", " ").capitalize()
