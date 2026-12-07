# Preview the Roku app in a browser

*Written with Claude Code (Anthropic), like the rest of this repository: see
the [README](../README.md).*

Run the brasenia Roku app on a laptop, with the keyboard as the remote, so a
change can be seen and tested before anyone sideloads it to a TV.

## Why

Sideloading needs the Rokus' dev password and puts the change straight onto a
screen the household uses. A preview catches layout and navigation mistakes
first, at no risk to the wall.

## How it works

[brs-engine](https://github.com/lvcabral/brs-engine) (MIT) is a BrightScript
simulator that runs SceneGraph apps in a browser Web Worker. `serve.py` (stdlib
Python) hands it the app straight from `../roku-app`, rebuilt on every page
load, and changes only the copy it serves:

- `host()` and `pub()` point back at the preview server (`/stream`, `/pub`),
  so the browser makes no cross-origin calls and pub needs no CORS headers.
- `font:SystemFontFile` and `font:BoldSystemFontFile` become the engine's own
  system fonts. brs-engine 2.7.3 draws no text for those two URIs; a real
  Roku does.

In sample mode the live view plays a still test card (`sample/card.ts`) where
the wall's stream would be. The server repeats it as a live HLS stream with
each copy's timestamps moved on, so it plays as one unbroken stream.

The repo's `roku-app/` is never modified.

## Run it

```bash
cd preview
npm ci --ignore-scripts   # once: brs-engine 2.7.3 and brs-scenegraph 0.7.3
./serve.py                # runs until Ctrl+C; open http://localhost:8000/ and click the page
```

| Key | Roku remote |
| --- | --- |
| Arrow keys | Up / Down / Left / Right |
| Enter | OK |
| Esc | Back |

Use Chrome, Edge, Firefox or Safari 16.4+. The page must come from this
server (it sets the cross-origin isolation headers the engine needs), not from
a `file://` path.

## Sample data and live data

| Mode | Reads | Ticks and default-pane choices |
| --- | --- | --- |
| `./serve.py` (default) | Sample homework list and line-up held in memory, and the test card as the stream | Change the sample only |
| `./serve.py --live` | The real pub and LXC 118, through this server | Stay here, logged; the real list wins after 30 s |
| `./serve.py --live --live-writes` | The real pub and LXC 118 | **Sent to pub: a tick changes the Home Assistant list and the wall pane** |

`--live` needs a machine on the LAN that resolves `pub.lan`.

In sample mode a peek (Up/Down, Left/Right) shows each pane as a plain color;
the caption bar along the bottom names it.

By default the preview listens on 127.0.0.1 only. To open it from another
machine, add `--bind 0.0.0.0` and browse to the host's IP address, or add
`--allow-host NAME` to browse by a name such as `xubuntu-ws.lan` (other names
are refused, which stops DNS-rebinding tricks). **Never combine `--bind
0.0.0.0` with `--live-writes`:** the preview has no login, so anyone on the
LAN could then tick the real list.

What the preview guards in every mode:

- It answers only to localhost, IP addresses and `--allow-host` names.
- Ticks must be JSON and, from a browser, must come from the preview page
  itself, so another site open in the same browser can't send one.
- Only the `homework` and `rubric` signals are accepted.
- `--live` passes on only the reads the app makes (the homework list, the
  peek line-up and images, and the stream), nothing else on pub or LXC 118.

## Limits

- **Video.** Sample mode plays the test card. In `--live` the stream is
  proxied, but it is 4K HEVC: whether it plays depends on the browser's HEVC
  support, and many won't. When no stream plays, the live view is blank and
  the player's loading spinner flashes every 3 s: that is the app's retry
  handler at work, as it would be on a TV. The checklist, peek and captions
  don't need the stream.
- **Memory.** While video plays, brs-engine copies every frame, and the page
  can hold several hundred MB at a time. The garbage collector keeps it in
  bounds (300–930 MB in Chrome 158, over 90 s of playback).
- **Fidelity.** brs-engine is a simulator, not a Roku. Expect small rendering
  differences; the TV is still the final check before a release.
- **Checked browsers.** The test card, checklist, peek and ticks were
  checked in Chrome 158 on Linux and in Playwright's Chromium on 2026-12-07.

## The test card

`sample/card.ts` is 2 s of still H.264 at 10 fps (29 KB), committed so that
`serve.py` needs no ffmpeg. To change it, edit and run `sample/make-card.sh`;
its header says how to get an ffmpeg from pip if none is installed. Keep
`CARD_SECONDS` in `serve.py` equal to the card's length (a test checks it).

## Tests

```bash
python3 -m unittest discover -s preview/tests
```
