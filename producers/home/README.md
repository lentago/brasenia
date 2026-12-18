# home producer (Home Assistant → the home, weather, shopping and homework panes)

**What you're about to do:** run a small stdlib-only Python process (3.11+)
that reads Home Assistant's REST API and keeps three resting panes on the
viewport bus: `<webroot>/viewport/panes/home/` (alarm, people, climate, doors
and windows, locks, water, motion, lights, what is playing), `<webroot>/viewport/panes/weather/` (now, the
next day by the hour, the coming days) and `<webroot>/viewport/panes/shopping/`
(what is still to buy on the household's shopping list). With `--homework`
naming a list, it keeps a fourth, `<webroot>/viewport/panes/homework/`: a
kid-facing homework checklist that shows progress loudly (see
[The homework pane](#the-homework-pane)).

**Why bother:** these are three of the positions on the resting-pane ladder
([#86](https://github.com/lentago/brasenia/issues/86)) that the Roku remote's
Left/Right picks the household's default from
([ADR-0013](../../docs/adr/0013-the-remote-sets-the-default-resting-pane.md)).
All of them are `class: ambient`, so anything urgent still takes the screen. The
compositor decides whether they show; this process only puts them on the bus.

**Time:** a minute to render the fixtures (below). Running it for real on
pub is kalmia's `brasenia-home.service`, which hands the process its token
as a systemd credential. This repo doesn't deploy it.

## The token

Home Assistant answers only with a long-lived access token, and it has no
read-only role. The producer makes only read calls (`GET /api/states` and the
answer-only `weather.get_forecasts` and `todo.get_items`), with one exception:
with `--homework` set, it calls `todo.update_item` on that list alone, to
apply a tick from the remote
([ADR-0025](../../docs/adr/0025-the-remote-can-tick-the-homework-checklist.md)).
The token never appears in a log or on a page. [ADR-0014](../../docs/adr/0014-home-and-fleet-feed-resting-panes.md)
records why pub holds it. To make one:

1. In Home Assistant, **Settings → People → Users → Add user**: name it
   `brasenia`, leave **Administrator** off, and turn **Can only log in from
   the local network** on.
2. Log in as that user (a private window), open its **Profile → Security →
   Long-lived access tokens → Create token**, name it `brasenia pub`, and copy
   it.
3. Put it on pub without it touching a shell history or this chat, from your
   own terminal. The prompt doesn't echo: paste the token and press Enter.

   `pve4` is the workstation SSH alias from kalmia's dev_host role (root@192.168.139.210, key auth). Any root SSH to pve4 works; it must be root because `pct exec` needs root on the host.

   ```sh
   read -rsp 'Home Assistant token: ' T && echo && printf '%s' "$T" | ssh pve4 'pct exec 114 -- sh -c "umask 077; cat > /etc/brasenia/ha-token"' ; unset T
   ssh pve4 'pct exec 114 -- systemctl restart brasenia-home'
   ```

To revoke it, delete the token from that user's profile, or delete the user.

**IPv4, on purpose.** For an `http://` URL whose host has an IPv4 address,
the producer connects to that address and sends the original `Host` header
(#88). On a dual-stack LAN the name also resolves to a global IPv6 address,
which Home Assistant doesn't count as local, so a "local network only" user
is refused there with HTTP 401.

## Try it

From `producers/home/`, render the made-up house in `tests/fixtures/`:

```sh
W=$(mktemp -d)
python3 - "$W" <<'EOF'
import sys; sys.path[:0] = ["tests", "."]
from helpers import Clock, forecast, states
from zoneinfo import ZoneInfo
from home_producer import home, weather
tz, now = ZoneInfo("America/New_York"), Clock()()
open(sys.argv[1] + "/home.html", "w").write(home.render_home(home.summarize(states()), now, tz))
w = weather.pick(states())
open(sys.argv[1] + "/weather.html", "w").write(
    weather.render_weather(w, forecast("hourly"), forecast("daily"), now, tz))
EOF
ls "$W"
```

Against a real Home Assistant, with a token in a file:

```sh
python3 -m home_producer --once --webroot "$W" --ha-url http://homeassistant.lan:8123 \
  --token-file ~/ha-token
```

Options: `--ha-url` (default `http://homeassistant.lan:8123`), `--token-file`
(default `$CREDENTIALS_DIRECTORY/ha-token` under systemd), `--weather` (the
weather entity; default the first `weather.*` by id), `--shopping` (the `todo`
list for the shopping pane; default `todo.alexa_shopping_list`, the Alexa list
from the Alexa Devices integration; an empty value turns the pane off), `--homework` (the `todo`
list for the homework pane; default none, so no homework pane),
`--signal-interval` (how often the remote's homework ticks are read; default
3 s), `--hide ENTITY_ID`
(repeatable: keep an entity off the home pane), `--light ENTITY_ID[=NAME]`
(repeatable: a switch that is a light, listed under Lights on while on),
`--block ENTITY_ID[=NAME]` (repeatable: a switch that blocks something, such
as a Firewalla rule, shown on a Blocks card as Blocked while on and Allowed
while off; without a name, the entity's own name is used), `--tz` (default
`America/New_York`), `--interval` (default 60 s), `--once`, `--now`.

## How you know it worked

- `panes/home/`, `panes/weather/` and `panes/shopping/` each hold `pane.html` and
  `manifest.json`, and no `.partial` files. Each manifest reads
  `class: ambient`, `ttl_minutes: 10`, `dwell_s: 60`,
  `author: home-producer@pub`, `origin: operator`.
- At 1920×1080, `home.html` shows three columns (Alarm, People, Locks and
  Water; Climate, Now playing and Blocks; Doors & windows, Motion and Lights
  on) and a header summary such as "Wednesday, Oct 28 · 44° partly cloudy ·
  2 open · 1 of 3 home". Blocks appears only with `--block`. Quiet
  entries collapse into a count ("5 closed", "All 2 dry"), so the rows that
  need a look stand out; open, unlocked, wet, moving and offline entries keep
  their own rows. Climate rows show an `eco` preset, and Now playing lists one
  row per speaker group while something plays or is paused, and every TV (device
  class `tv`) whatever its state: one that is on shows what it is showing, and
  the ones that are off, in standby or offline share one row per state
  ("Basement TV, Upstairs TV · Off"). The page never scrolls: a column cuts
  its longest lists to "+N more", and spends the room a cut leaves over on
  the cuts that show the most more rows. `weather.html` shows the big
  temperature on the left, a temperature line over eight three-hour columns,
  and the coming days. `shopping.html` lists the open items in large type, in
the list's order, in as many columns (up to three) as the list fills, and a
header count such as "3 items"; a longer list ends in "+N more", and an empty
one says so. Each page's bottom-right corner is empty, kept clear
  for the clock.
- The tests pass: `python3 -m unittest discover -s tests`.

## How it works

Each cycle (every 60 s):

1. Reads the token file. With none, it logs once and writes nothing.
2. `GET /api/states`. If Home Assistant can't be reached, or rejects the
   token, the cycle changes nothing, and the panes leave the bus at their
   10-minute TTL rather than show the house as it was.
3. Writes the home pane from the states, picking entities by domain and
   device class, so there is no list to keep up to date:
   `alarm_control_panel`, `person` (except one that is always `unknown`, a
   service account), `climate`, `lock`, door/garage_door/window/opening
   binary sensors and garage/door/gate/window covers, moisture sensors,
   motion/occupancy sensors, `light` entities that are on (a light that belongs
   to a light group is skipped, so a room is one line) and `media_player` entities that are playing or paused
   (a speaker group's followers skipped). The header adds a one-line weather
   summary from the `weather` entity.
   Each column's height is shared among its cards, so a long list ends in
   "+N more" instead of pushing the others off.
4. Writes the shopping pane from `todo.get_items` on the shopping list,
   open (`needs_action`) items only. The Alexa Devices integration gets list
   changes pushed by Amazon, so an item added by voice is on the pane within
   one cycle. No such list entity: no pane. A failed read changes nothing, and
   the pane leaves at its TTL rather than show an old list.
5. With `--homework` set, writes the homework pane from `todo.get_items` on
   that list, open and finished items both. The same rules as the shopping
   pane hold: no such list, no pane; a failed read changes nothing. Beside
   `pane.html` it writes `items.json` (each item's id, name, color and done
   flag) for the Roku's checklist to read.
   Between cycles, it applies the remote's ticks (see below) every
   `--signal-interval` seconds (default 3).
6. Writes the weather pane from the weather entity and its hourly and daily
   forecasts. Forecasts are fetched every 10 minutes, and a failed fetch
   keeps the last good one for up to 3 hours.

A new pane is built in `viewport/staging/` and renamed into `panes/` whole
([ADR-0022](../../docs/adr/0022-a-new-pane-is-renamed-into-the-bus-whole.md));
an existing one is rewritten `x.partial` then renamed, `manifest.json` last. A pane
directory with another author's manifest is left alone.

## The homework pane

A kid-facing checklist for the wall, built for someone who does best with
lots of visual feedback. The pane is the scoreboard; the list is ticked with
the Roku remote (below) or in the Home Assistant app.

- **The list** is a Home Assistant `todo` entity, for example a Local To-do
  list named "Homework" (`todo.homework`). A parent adds the items; ticking
  one marks it `completed`.
- **On the wall,** each item keeps a bright color from its place in the list,
  and a finished item gets a filled check and is drawn *brighter*, not greyed
  out. A segmented bar under the header fills one colored segment per finished
  item, and the header counts "3 of 5 done". Items stay in the list's order,
  so nothing jumps when one is ticked.
- **All done** turns the band gold and swaps the list for an "All done!" card.
  An empty list says "Nothing on the homework list yet" in calm teal.
- **Each new day** starts clean when Home Assistant clears the finished items
  (`todo.remove_completed_items` on a schedule). That automation belongs with
  the rest of the house's Home Assistant config, not here: this producer only
  ticks and unticks.
- **No motion or sound on the wall.** It is a 5 fps video of a rendered page,
  10-20 s behind, so the instant moment of ticking an item happens on the
  Roku's own screen instead (below).
- **Off by default.** The pane appears only when the unit passes
  `--homework todo.homework`, and it is `class: ambient` like the others, so
  anything urgent still takes the screen. Whether and when it shows is the
  household's call in the configurator and on the remote.

### Ticking it with the remote

[ADR-0025](../../docs/adr/0025-the-remote-can-tick-the-homework-checklist.md).
OK on the Roku remote opens the checklist over the video, drawn by the app
itself so every press answers at once:

- **Up/Down** moves a pulsing yellow highlight, with a soft click.
- **OK** ticks the item: the check pops in, the row flashes its color, a bar
  segment fills and a chime plays, a note higher with each item done. The
  last one brings a fanfare and a gold "All done!" card with stars. OK on a
  ticked item unticks it, with a lower tone.
- **Back** closes it; so do five minutes without a press.

Each tick is posted to pub-signals as `{"id": <item uid>, "action":
"done" | "undo", "label": <name>}` in the `homework` namespace. This producer
reads `<webroot>/signals/homework.jsonl`, applies lines from the last 10
minutes for items still on the list with `todo.update_item`, and rewrites the
pane. A tick that fails to post is taken back on the Roku with a warning; a
Home Assistant call that fails is retried on the next poll. It never adds,
renames or removes items.

To go live, kalmia's pub-signals allowlists need the `homework` namespace and
the `done` action, and `brasenia-home.service` needs `--homework`. The sounds
are WAVs in `roku-app/sounds/`, made by `scripts/make-checklist-assets.py`;
`soundsOn()` in `roku-app/components/Checklist.xml` turns them off.

To see it with made-up items:

```sh
W=$(mktemp -d)
python3 - "$W" <<'PY'
import sys; sys.path[:0] = ["tests", "."]
from helpers import Clock
from zoneinfo import ZoneInfo
from home_producer import homework
items = [{"summary": s, "status": st} for s, st in
         [("Math worksheet", "completed"), ("Spelling words", "needs_action"),
          ("Read 20 minutes", "completed"), ("Pack backpack", "needs_action")]]
open(sys.argv[1] + "/homework.html", "w").write(
    homework.render_homework("Homework", items, Clock()(), ZoneInfo("America/New_York")))
PY
ls "$W"
```

## Tests

```sh
python3 -m unittest discover -s tests
```

They run against `tests/fixtures/` (a made-up house: states, an hourly and a
daily forecast) through a fake transport, with no network. CI runs them on
3.11 and 3.12 (`.github/workflows/home-producer-tests.yml`, informational,
never a required check).
