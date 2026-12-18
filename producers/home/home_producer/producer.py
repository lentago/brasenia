"""One producer cycle: Home Assistant's states in, the home, weather, shopping and homework panes out.

Contracts (docs/concept.md, Contracts v1): the panes live at
``viewport/panes/home/``, ``viewport/panes/weather/``,
``viewport/panes/shopping/`` and ``viewport/panes/homework/`` (only when a
homework list is named), a new pane is built
in ``staging/`` and renamed in whole (ADR-0022), an existing one rewritten
``x.partial`` → ``x`` with ``manifest.json`` last, and a pane another author
owns is left alone. All of them are resting panes (``ambient``) the household can make
the default from the Roku remote (#83, #86).

When Home Assistant can't be read (no token yet, a rejected token, the
network), the cycle changes nothing and the panes leave the bus at their TTL,
so the wall never shows the house as it was a while ago. Forecasts change
slowly, so they are fetched every FORECAST_S and the last good ones are kept
for up to FORECAST_KEEP_S through a failed fetch.
"""

import errno
import json
import logging
import os
import secrets
import shutil
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import home, homework, shopping, weather
from .ha import Client, HAError, urllib_transport

HOME_ID, WEATHER_ID, SHOPPING_ID, HOMEWORK_ID = "home", "weather", "shopping", "homework"
PANE_CLASS = "ambient"
TTL_MINUTES = 10
AUTHOR = "home-producer@pub"
ORIGIN = "operator"
DWELL_S = 60
FORECAST_S = 600
FORECAST_KEEP_S = 3 * 3600
DEFAULT_URL = "http://homeassistant.lan:8123"
DEFAULT_TZ = "America/New_York"

log = logging.getLogger(__name__)

# Returned by _read_manifest when a pane directory holds a manifest this
# producer cannot read or parse; the cycle then leaves that pane alone.
UNKNOWN = object()


def write_atomic(path, text):
    partial = path + ".partial"
    with open(partial, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(partial, path)


def staging_path(bus, pane_id, tag):
    """A fresh name in ``staging/``, the bus's scratch directory beside
    ``panes/``, where a pane is built before it appears and taken apart after
    it leaves (ADR-0022)."""
    staging = os.path.join(bus, "staging")
    os.makedirs(staging, exist_ok=True)
    return os.path.join(staging, "%s.%s.%s" % (pane_id, tag, secrets.token_hex(6)))


def create_pane(bus, pane_dir, files):
    """Create ``pane_dir`` holding ``files`` ((name, text or bytes) pairs,
    manifest last), in one step. Return False, writing nothing, when it
    already exists.

    The pane is built in ``staging/`` and renamed into place. A rename onto a
    directory that holds files fails, so of two writers creating the same pane
    at once exactly one succeeds, and no reader sees it half-written
    (ADR-0022)."""
    os.makedirs(os.path.dirname(pane_dir), exist_ok=True)
    tmp = staging_path(bus, os.path.basename(pane_dir), "new")
    os.mkdir(tmp)
    try:
        for name, data in files:
            with open(os.path.join(tmp, name), "wb") as fh:
                fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))
                fh.flush()
                os.fsync(fh.fileno())
        os.rename(tmp, pane_dir)
        return True
    except OSError as exc:
        if exc.errno in (errno.ENOTEMPTY, errno.EEXIST):
            return False
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # gone already after the rename


def remove_pane(bus, pane_dir):
    """Take a pane off the bus in one step: rename it into ``staging/``, then
    delete it there, so nobody sees it half-deleted (ADR-0022)."""
    gone = staging_path(bus, os.path.basename(pane_dir), "gone")
    try:
        os.rename(pane_dir, gone)
    except OSError as exc:
        if exc.errno not in (errno.EXDEV, errno.EBUSY):
            raise
        shutil.rmtree(pane_dir)  # panes/ is not on staging/'s filesystem
        return
    shutil.rmtree(gone)


class Producer:
    def __init__(self, webroot, token_file, ha_url=DEFAULT_URL, weather_entity=None, hide=(),
                 tz=DEFAULT_TZ, lights=None, blocks=None, transport=urllib_transport, clock=None,
                 shopping_entity=shopping.DEFAULT_ENTITY, homework_entity=homework.DEFAULT_ENTITY):
        self.bus = os.path.join(webroot, "viewport")
        self.panes_dir = os.path.join(self.bus, "panes")
        self.token_file = token_file
        self.ha_url = ha_url
        self.weather_entity = weather_entity
        self.shopping_entity = shopping_entity
        self.homework_entity = homework_entity
        self.hide = frozenset(hide)
        self.lights = dict(lights or {})
        self.blocks = dict(blocks or {})
        self.tz = ZoneInfo(tz)
        self.transport = transport
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.forecasts = {}       # kind -> (fetched at, entity id, entries)
        self._no_token = False
        # The remote's homework ticks (ADR-0025): pub-signals' log, the
        # (size, mtime) last read, the lines already applied, and the list's
        # name from the last cycle.
        self.signals_path = os.path.join(webroot, "signals", homework.NAMESPACE + ".jsonl")
        self._signals_mark = None
        self._seen = set()
        self._homework_name = None

    def cycle(self):
        now = self.clock()
        token = self._token()
        if token is None:
            return
        client = Client(self.ha_url, token, self.transport)
        try:
            states = client.states()
        except HAError as err:
            log.info("home assistant %s; leaving the panes to their TTL", err)
            return
        self._write(HOME_ID, home.TITLE, home.render_home(home.summarize(states, self.hide, self.lights, self.blocks),
                                                     now, self.tz), now)
        self._shopping(client, states, now)
        self._homework(client, states, now)
        entity = weather.pick(states, self.weather_entity)
        if entity is None:
            log.info("no %s; no weather pane", self.weather_entity or "weather entity")
            self._remove(WEATHER_ID)
            return
        hourly = self._forecast(client, entity["entity_id"], "hourly", now)
        daily = self._forecast(client, entity["entity_id"], "daily", now)
        self._write(WEATHER_ID, weather.TITLE, weather.render_weather(entity, hourly, daily, now, self.tz), now)

    def _shopping(self, client, states, now):
        """The shopping pane from the list's open items. No list entity (or no
        ``--shopping``): no pane. A failed read changes nothing, so the pane
        leaves the bus at its TTL rather than show an old list."""
        if not self.shopping_entity:
            self._remove(SHOPPING_ID)
            return
        entity = next((s for s in states if s["entity_id"] == self.shopping_entity), None)
        if entity is None:
            log.info("no %s; no shopping pane", self.shopping_entity)
            self._remove(SHOPPING_ID)
            return
        try:
            items = client.todo_items(self.shopping_entity)
        except HAError as err:
            log.info("%s %s; leaving the shopping pane to its TTL", self.shopping_entity, err)
            return
        name = (entity.get("attributes") or {}).get("friendly_name") or self.shopping_entity
        self._write(SHOPPING_ID, shopping.TITLE,
                    shopping.render_shopping(name, items, now, self.tz), now)

    def _homework(self, client, states, now):
        """The homework pane from the list's open and finished items. Off
        unless ``--homework`` names a list; a named list that isn't there: no
        pane. A failed read changes nothing, so the pane leaves the bus at its
        TTL rather than show an old list."""
        if not self.homework_entity:
            self._remove(HOMEWORK_ID)
            return
        entity = next((s for s in states if s["entity_id"] == self.homework_entity), None)
        if entity is None:
            log.info("no %s; no homework pane", self.homework_entity)
            self._remove(HOMEWORK_ID)
            return
        try:
            items = client.todo_items(self.homework_entity, homework.STATUSES)
        except HAError as err:
            log.info("%s %s; leaving the homework pane to its TTL", self.homework_entity, err)
            return
        name = (entity.get("attributes") or {}).get("friendly_name") or self.homework_entity
        self._homework_name = name
        self._write_homework(name, items, now)

    def _write_homework(self, name, items, now):
        self._write(HOMEWORK_ID, homework.TITLE,
                    homework.render_homework(name, items, now, self.tz), now,
                    extra=[("items.json", homework.items_doc(name, items, now))])

    def signals(self):
        """Apply the remote's homework ticks (ADR-0025); return how many.

        The Roku app posts each tick to pub-signals, which appends a line to
        ``signals/homework.jsonl``. This is cheap to call every few seconds:
        it reads the log only when it has changed, and Home Assistant only
        when there is a new tick. A tick is applied only to an item on the
        named list, by ``todo.update_item``; then the pane is rewritten at
        once rather than at the next cycle. A failed call leaves the tick to
        be tried again on the next poll, until it is STALE.
        """
        if not self.homework_entity:
            return 0
        try:
            st = os.stat(self.signals_path)
        except OSError:
            return 0
        mark = (st.st_size, st.st_mtime_ns)
        if mark == self._signals_mark:
            return 0
        try:
            with open(self.signals_path, encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
        except OSError:
            return 0
        self._signals_mark = mark
        now = self.clock()
        self._seen = {k for k in self._seen
                      if (homework.parse_ts(k[0]) or now) > now - homework.STALE}
        ticks = homework.new_ticks(lines, now, self._seen)
        if not ticks:
            return 0
        token = self._token()
        if token is None:
            self._signals_mark = None
            return 0
        client = Client(self.ha_url, token, self.transport)
        try:
            items = client.todo_items(self.homework_entity, homework.STATUSES)
        except HAError as err:
            log.info("%s %s; homework ticks wait for the next poll", self.homework_entity, err)
            self._signals_mark = None
            return 0
        known = {k for k, _, _ in homework.keyed(items)}
        applied = 0
        for key, item, status in ticks:
            if item not in known:
                log.info("homework tick for %r, which is not on %s; ignored", item, self.homework_entity)
                self._seen.add(key)
                continue
            try:
                client.set_todo_status(self.homework_entity, item, status)
            except HAError as err:
                log.info("%s update %s; trying again on the next poll", self.homework_entity, err)
                self._signals_mark = None
                break
            self._seen.add(key)
            applied += 1
        if applied:
            try:
                items = client.todo_items(self.homework_entity, homework.STATUSES)
            except HAError as err:
                log.info("%s %s; the pane catches up next cycle", self.homework_entity, err)
                return applied
            self._write_homework(self._homework_name or self.homework_entity, items, now)
        return applied

    def _token(self):
        """The token, read each cycle; None (logged once) while it is missing or empty."""
        try:
            with open(self.token_file, encoding="utf-8") as fh:
                token = fh.read().strip()
        except OSError:
            token = ""
        if not token:
            if not self._no_token:
                log.warning("no Home Assistant token at %s; writing nothing until there is one",
                            self.token_file)
                self._no_token = True
            return None
        self._no_token = False
        return token

    def _forecast(self, client, entity_id, kind, now):
        """The ``kind`` forecast, refetched every FORECAST_S; the last good one through failures."""
        held = self.forecasts.get(kind)
        if held and held[1] == entity_id and (now - held[0]).total_seconds() < FORECAST_S:
            return held[2]
        try:
            entries = client.forecast(entity_id, kind)
        except HAError as err:
            if held and held[1] == entity_id and (now - held[0]).total_seconds() < FORECAST_KEEP_S:
                log.info("%s forecast %s; keeping the one from %s", kind, err, held[0].isoformat())
                return held[2]
            log.info("%s forecast %s; none on the pane", kind, err)
            return None
        self.forecasts[kind] = (now, entity_id, entries)
        return entries

    def _write(self, pane_id, title, page, now, extra=()):
        pane_dir = os.path.join(self.panes_dir, pane_id)
        manifest_path = os.path.join(pane_dir, "manifest.json")
        if not self._ours(manifest_path, pane_id):
            return
        files = [("pane.html", page)] + list(extra) + [
                 ("manifest.json", json.dumps({
                     "schema": 1,
                     "class": PANE_CLASS,
                     "title": title,
                     "created": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "ttl_minutes": TTL_MINUTES,
                     "author": AUTHOR,
                     "origin": ORIGIN,
                     "dwell_s": DWELL_S,
                 }, indent=2, ensure_ascii=False) + "\n")]
        # A new pane appears whole or not at all; when another writer creates
        # it first, the ownership check runs again on the pane that won.
        if not os.path.isdir(pane_dir) and create_pane(self.bus, pane_dir, files):
            return
        if not self._ours(manifest_path, pane_id):
            return
        for name, text in files:
            write_atomic(os.path.join(pane_dir, name), text)

    def _remove(self, pane_id):
        pane_dir = os.path.join(self.panes_dir, pane_id)
        if os.path.isdir(pane_dir) and self._ours(os.path.join(pane_dir, "manifest.json"), pane_id):
            log.info("removing panes/%s", pane_id)
            try:
                remove_pane(self.bus, pane_dir)
            except OSError as err:
                log.warning("could not remove panes/%s (%s)", pane_id, err)

    def _ours(self, manifest_path, pane_id):
        """True when the pane is absent or this producer's; logs why not otherwise."""
        try:
            with open(manifest_path, encoding="utf-8") as fh:
                manifest = json.load(fh)
        except FileNotFoundError:
            return True
        except (OSError, ValueError) as err:
            log.warning("panes/%s/manifest.json cannot be read (%s); leaving it alone", pane_id, err)
            return False
        if not isinstance(manifest, dict) or manifest.get("author") != AUTHOR:
            log.warning("panes/%s belongs to %r; leaving it alone", pane_id,
                        manifest.get("author") if isinstance(manifest, dict) else None)
            return False
        return True
