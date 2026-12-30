# Claiming the display

**What you're about to do:** decide whether something deserves the
wall display, and if it does, put it on the viewport bus (the shared folder on
the NAS, `/mnt/lentago/web/viewport`, where panes are dropped) with `bin/pane`
so the compositor (the service on pub that ranks what is on the bus and
decides what the wall shows) can show it.

**Why bother:** the wall is a shared, glanceable surface, and a session that
learns something whoever's in the room would want to see (a failing deploy, a
decision waiting on someone, a long job finishing) has no other way to say
so. Claiming is cheap and safe: you write a page into your own directory, and
the compositor, not you, decides whether it shows.

**Time:** a minute to claim; nothing to do afterwards except release when the
thing resolves (or let the TTL, the time to live after which an unrefreshed
claim expires, do it).

## Is it screen-worthy?

Yes, if whoever's in the room would want to glance up and see it. A pull request that
needs a decision, an alert, a live feed: yes. Your own progress, a log tail,
something only you care about: no. When in doubt, don't claim; the focus
producer ([`producers/focus/`](../producers/focus/)) already puts open pull
requests up for any repo you are working in.

## The six classes

Priority order, with the default TTL from
[rubric v1](concept.md#rubric-v1) and one example each.

| Class | Default TTL | Example |
|---|---|---|
| `alert` | 60 min | Production deploy failing |
| `attention` | 240 min | A decision is waiting on a person |
| `activity` | 60 min | A fleet run is working through a backlog |
| `focus` | 10 min | Open pull requests for the repo in use |
| `ambient` | none, pass `--ttl` | Weather, while fresh |
| `briefing` | none, pass `--ttl` | A daily brief (the compositor's own fallback is the Family Brief in `viewport/briefing/`) |

Rubric v1 describes the TTL of `ambient` and `briefing` as "while fresh" and
"never". A hand claim can't follow either, so `pane claim` asks for an
explicit `--ttl` for those two.

## Two rules

1. **Write only your own pane directory.** Never edit or delete another
   writer's pane. `pane renew` and `pane release` refuse a pane whose author
   is not you, and there is no force flag. When two writers claim the same
   new id at once, `pane claim` lets exactly one win, and the other is
   refused. A writer that doesn't use `pane` follows the same rules
   ([ADR-0022](adr/0022-a-new-pane-is-renamed-into-the-bus-whole.md)): build a
   new pane in `staging/` and rename it into `panes/`.
2. **The compositor alone decides what shows.** A claim is a request. Rank
   and fallback are the compositor's; do not try to force the pointer.

## The pane contract in five lines

The full contract is in [concept.md](concept.md#the-pane-contract).

1. One self-contained HTML file: inline CSS and JS, no external assets
   (`pane claim` refuses `<script src=`, `<link href=` and `src="http`).
2. One band: 1280×720 px.
3. A taller page is clipped to its first band: nothing below 720 px is ever
   shown, and nothing pages to it
   ([ADR-0020](adr/0020-only-the-rubric-and-the-remote-change-the-wall.md)).
4. Dark background, body text at least 20 px, 24 px safe margins.
5. Keep the bottom-right 220×50 px clear (the clock overlay).

Those are the 1280×720 numbers. A pane may instead declare
`<meta name="brasenia-canvas" content="1920x1080">` and use the 1920×1080 canvas
([ADR-0019](adr/0019-panes-on-a-1920x1080-canvas-with-a-30px-floor.md)): one 1920×1080
band, body text at least 30 px, 36 px margins, and a
330×75 px clock corner. Both render at 3840×2160.

Your display can be dark or stale during an internet outage; see
[Degraded mode: internet outage](concept.md#degraded-mode-internet-outage).

## Using `pane`

The bus root is `--bus` or `$VIEWPORT_DIR`, default
`/mnt/lentago/web/viewport`. Pane ids are `[a-z0-9][a-z0-9-]{0,62}`. The
bus layout and manifest fields are in
[Contracts v1](concept.md#contracts-v1); this page does not restate them.

```sh
# Claim: writes pane.html, then manifest.json, and prints the pane's URL.
./bin/pane claim deploy-failing --class alert --title "brasenia deploy failing" \
    --repo lentago/brasenia deploy.html
generate-page | ./bin/pane claim review-needed --class attention --title "PR #42 needs you" -

# Keep it up a while longer (slides the TTL from now), then take it down.
./bin/pane renew deploy-failing --ttl 90
./bin/pane release deploy-failing

# What is on the bus, and what the compositor decided.
./bin/pane ls
```

To see every pane from a browser, on the wall or not, open
`http://pub.lan/viewport/`; `http://pub.lan/viewport/#<id>` opens one.

The same answer is a web page: `http://pub.lan/viewport/rubric.html`, which
the compositor rewrites as it decides. It shows what is on screen, the class
ladder with each live pane on its rung, the fallbacks, and why every pane on
the bus is or is not showing. The rubric's settings (class priorities, the
briefing fallback's age limit, the default resting pane) are household overrides made at
`http://pub.lan/viewport/configure.html`; claim with the class that fits, not
the rung you want.

`--origin` is `operator` by default (use `fleet` for unattended runs), and
`--author` overrides the default `<user>@<hostname>`. There is no `--dwell`:
panes on a rung never take turns, and the one that arrived most recently shows. A
pane released and claimed again within 10 minutes keeps its earlier arrival
([ADR-0020](adr/0020-only-the-rubric-and-the-remote-change-the-wall.md)). Renew and release identify you the same way, so
pass the same `--author` you claimed with if you set one. Exit codes: 0 ok,
1 refused (the reason is on stderr), 2 usage.

### A web page instead of your own pane

When the page that matters already exists (a pull request, a status page),
claim it as a **link pane** with `--url` and no `pane.html`
([ADR-0016](adr/0016-panes-carry-a-revision-and-may-link-a-web-page.md)):

```sh
./bin/pane claim pr-42 --class attention --title "PR #42 needs you" \
    --url https://github.com/lentago/brasenia/pull/42
```

`--theme dark|light` (default dark), `--viewport WxH` (the CSS size to lay
the page out at, default 1280x720) and `--refresh SEC` (render it again this often, at
least 10, default 60) set how it is shown. The screen shows one band of the
page; there is no `--screens`, because a pane is one band. The URL must be http or https,
with no user or password in it. The whole URL, query string included, ends up
in files anyone on the LAN can read, so never put a token or a signed link in
it. `pane` and the compositor refuse the common ones (`token=`, `signature=`,
`key=` and the like), but that is a safety net, not a guarantee. Pages that need a login, such as Grafana, are not link panes; pub renders
those itself.

Link panes stay **off** until the renderer on LXC 118 can show outside sites
safely ([kalmia#194](https://github.com/lentago/kalmia/issues/194)). Until
then the board lists yours as `off` and the screen does not show it. Renew
and release work as for any other pane.

## If you forget to release

Nothing breaks. A pane stops being live when `created + ttl_minutes` passes,
and the compositor moves on. The directory stays on the bus until its author
removes it; `pane ls` shows it as `expired`.
