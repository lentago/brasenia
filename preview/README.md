# Preview the Roku app in a browser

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

The repo's `roku-app/` is never modified.

## Run it

```bash
cd preview
npm ci --ignore-scripts   # once: brs-engine 2.7.3 and brs-scenegraph 0.7.3
./serve.py                # then open http://localhost:8000/ and click the page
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
| `./serve.py` (default) | Sample homework list and line-up held in memory | Change the sample only |
| `./serve.py --live` | The real pub and LXC 118, through this server | Stay here, logged; the real list wins after 30 s |
| `./serve.py --live --live-writes` | The real pub and LXC 118 | **Sent to pub: a tick changes the Home Assistant list and the wall pane** |

`--live` needs a machine on the LAN that resolves `pub.lan`.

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

- **Video.** Sample mode has no stream, so the live view stays black (the
  app's retry handler keeps trying, as it would on a TV). In `--live` the
  stream is proxied, but it is 4K HEVC: whether it plays depends on the
  browser's HEVC support, and many won't. The checklist, peek and captions
  don't need it.
- **Fidelity.** brs-engine is a simulator, not a Roku. Expect small rendering
  differences; the TV is still the final check before a release.
- **Not yet confirmed in a browser.** The checklist, peek and ticks were
  verified on brs-engine's Node.js build (`brs-node` 2.7.3, same interpreter
  and SceneGraph extension), driven by ECP key presses with screenshots. The
  browser build is expected to behave the same.

## Tests

```bash
python3 -m unittest discover -s preview/tests
```
