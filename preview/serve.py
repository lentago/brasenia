#!/usr/bin/env python3
"""Serve the brasenia Roku app to a browser, for previewing without a sideload.

The app runs in brs-engine (https://github.com/lvcabral/brs-engine), a
BrightScript simulator that runs SceneGraph apps in a Web Worker. The keyboard
is the remote: arrows are the d-pad, Enter is OK, Esc is Back.

This server builds the app zip from ../roku-app on every load, so an edit
shows on the next page reload. In the zip, and only there, it changes two
things:

- host() and pub() point back at this server (/stream and /pub), so the
  browser makes no cross-origin calls and needs no CORS headers on pub or
  LXC 118.
- font:SystemFontFile and font:BoldSystemFontFile become the engine's own
  system font files: brs-engine 2.7.3 draws no text for those two URIs.

By default /pub and /stream answer from sample data held in memory, and a
homework tick only changes that sample. The sample stream is a still test
card (sample/card.ts) repeated as a live HLS stream, so the live view is
steady. With --live, reads go to the real pub and LXC 118; ticks and
default-pane choices still stay here unless --live-writes is also given,
because a live tick changes the Home Assistant list and the wall pane.

Stdlib only (Python 3.11+). Run `npm ci` in this folder first for the engine.
"""

from __future__ import annotations

import argparse
import io
import ipaddress
import json
import re
import struct
import sys
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "roku-app"
MODULES = HERE / "node_modules"

# The engine files the page loads, by the path the page asks for.
STATIC = {
    "/": (HERE / "index.html", "text/html; charset=utf-8"),
    "/index.html": (HERE / "index.html", "text/html; charset=utf-8"),
    "/lib/brs.api.js": (MODULES / "brs-engine/lib/brs.api.js", "text/javascript"),
    "/lib/brs.worker.js": (MODULES / "brs-engine/lib/brs.worker.js", "text/javascript"),
    "/lib/brs-sg.js": (MODULES / "brs-scenegraph/lib/brs-sg.js", "text/javascript"),
    # The SceneGraph build of common:/ (fonts and images the nodes need).
    "/assets/common.zip": (
        MODULES / "brs-scenegraph/assets/common.zip",
        "application/zip",
    ),
}

# The sample stream: one still H.264 segment, made by sample/make-card.sh.
CARD = HERE / "sample/card.ts"
CARD_SECONDS = 2  # the card's length, as make-card.sh makes it
CARD_WINDOW = 3  # segments in the playlist, as on LXC 118
CARD_SEGMENT = re.compile(r"/card-(\d{1,12})\.ts")

FONT_REWRITES = {
    "font:BoldSystemFontFile": "common:/Fonts/Metropolis-SemiBold.ttf",
    "font:SystemFontFile": "common:/Fonts/Metropolis-Regular.ttf",
}

SAMPLE_ITEMS = [
    {
        "id": "sample-1",
        "summary": "Spelling words, list 12",
        "done": False,
        "color": "#ff5c8a",
    },
    {
        "id": "sample-2",
        "summary": "Math worksheet, page 4",
        "done": True,
        "color": "#3ec7f5",
    },
    {
        "id": "sample-3",
        "summary": "Read for 20 minutes",
        "done": False,
        "color": "#4cd97b",
    },
    {
        "id": "sample-4",
        "summary": "Book club role sheet",
        "done": False,
        "color": "#ffb020",
    },
    {
        "id": "sample-5",
        "summary": "Science vocabulary cards",
        "done": False,
        "color": "#b388ff",
    },
]

# A peek line-up shaped like LXC 118's /peek/index.json.
SAMPLE_LINEUP = {
    "items": [
        {
            "id": "clock",
            "title": "Clock (sample)",
            "class": "ambient",
            "image": "/peek/clock.png",
            "showing": True,
            "default": True,
        },
        {
            "id": "homework",
            "title": "Homework (sample)",
            "class": "ambient",
            "image": "/peek/homework.png",
        },
        {
            "id": "weather",
            "title": "Weather (sample)",
            "class": "ambient",
            "image": "/peek/weather.png",
        },
    ]
}

PEEK_COLORS = {
    "clock": (32, 64, 96),
    "homework": (59, 42, 107),
    "weather": (24, 96, 72),
}


# The only upstream paths the app reads. Anything else gets a 404, so --live
# never turns this server into an open door to pub or LXC 118.
LIVE_PUB_GETS = {"/viewport/panes/homework/items.json"}
LIVE_STREAM_GET = re.compile(
    r"/(?:peek/[\w-]+\.(?:json|png|jpg|webp)|[\w/-]+\.(?:m3u8|ts|m4s|mp4|aac|vtt))"
)
SIGNAL_POST = re.compile(r"/api/signals/(homework|rubric)")
HOST_HEADER = re.compile(r"(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]+)(?::(\d{1,5}))?")


def host_ok(host_header: str, allowed: set[str]) -> bool:
    """Whether a request's Host is one this preview answers to.

    localhost and IP literals pass; any other name must be listed with
    --allow-host. This stops DNS rebinding: a page on someone else's domain
    that resolves to this machine still sends its own name as Host.
    """
    m = HOST_HEADER.fullmatch(host_header or "")
    if not m:
        return False
    name = m.group(1).strip("[]").lower()
    if name == "localhost" or name in allowed:
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def baked_urls(scene_xml: str) -> tuple[str, str]:
    """The stream host and pub URLs VideoScene.xml returns from host() and pub()."""
    found = {}
    for name in ("host", "pub"):
        m = re.search(rf'function {name}\(\) as String\s+return "([^"]+)"', scene_xml)
        if not m:
            raise SystemExit(f"serve.py: can't find {name}() in VideoScene.xml")
        found[name] = m.group(1)
    return found["host"], found["pub"]


def build_zip(app: Path, origin: str) -> bytes:
    """The app as a sideload zip, pointed at this server and with fonts that draw."""
    scene = (app / "components/VideoScene.xml").read_text(encoding="utf-8")
    host, pub = baked_urls(scene)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(p for p in app.rglob("*") if p.is_file()):
            rel = path.relative_to(app).as_posix()
            data = path.read_bytes()
            if path.suffix == ".xml":
                text = data.decode("utf-8")
                for old, new in FONT_REWRITES.items():
                    text = text.replace(old, new)
                if rel == "components/VideoScene.xml":
                    text = text.replace(f'return "{host}"', f'return "{origin}/stream"')
                    text = text.replace(f'return "{pub}"', f'return "{origin}/pub"')
                data = text.encode("utf-8")
            z.writestr(rel, data)
    return buf.getvalue()


def solid_png(rgb: tuple[int, int, int], width: int = 480, height: int = 270) -> bytes:
    """A plain one-color PNG, standing in for a pane's peek image."""
    row = b"\x00" + bytes(rgb) * width
    raw = zlib.compress(row * height, 9)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", zlib.crc32(kind + body))
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", raw)
        + chunk(b"IEND", b"")
    )


def sample_playlist(now: float) -> str:
    """A live HLS playlist that never ends, every segment the test card.

    The sequence numbers follow the clock, so each reload slides the window on
    as LXC 118's does. Segment n is the card with its timestamps moved on by
    n lengths (card_segment), so the stream runs on without a break.
    """
    last = int(now // CARD_SECONDS)
    first = last - CARD_WINDOW + 1
    lines = [
        "#EXTM3U",
        "#EXT-X-VERSION:3",
        f"#EXT-X-TARGETDURATION:{CARD_SECONDS}",
        f"#EXT-X-MEDIA-SEQUENCE:{first}",
    ]
    for n in range(first, last + 1):
        lines += [f"#EXTINF:{CARD_SECONDS}.0,", f"card-{n}.ts"]
    return "\n".join(lines) + "\n"


PTS_WRAP = 1 << 33  # MPEG-TS timestamps are 33 bits of a 90 kHz clock


def _read_pts(b: bytes | bytearray, i: int) -> int:
    return (
        ((b[i] >> 1) & 7) << 30
        | b[i + 1] << 22
        | (b[i + 2] >> 1) << 15
        | b[i + 3] << 7
        | b[i + 4] >> 1
    )


def _write_pts(b: bytearray, i: int, v: int) -> None:
    b[i] = (b[i] & 0xF0) | ((v >> 29) & 0x0E) | 1
    b[i + 1] = (v >> 22) & 0xFF
    b[i + 2] = ((v >> 14) & 0xFE) | 1
    b[i + 3] = (v >> 7) & 0xFF
    b[i + 4] = ((v << 1) & 0xFE) | 1


def card_segment(card: bytes, n: int) -> bytes:
    """The card as segment n: every PCR, PTS and DTS moved on by n lengths.

    Each packet's continuity counter moves on too, by the packets its stream
    sent in the n copies before. Played back to back, the segments then make
    one unbroken stream, as a live stream's do. (Repeating the card unchanged,
    with a discontinuity before each copy, locks up brs-engine 2.7.3's player.)
    """
    if len(card) % 188:
        raise ValueError("card is not whole MPEG-TS packets")
    shift = n * CARD_SECONDS * 90_000
    sent: dict[int, int] = {}  # packets with a payload, by PID, in one card
    for i in range(0, len(card), 188):
        if card[i] != 0x47:
            raise ValueError(f"card is not MPEG-TS at byte {i}")
        if card[i + 3] & 0x10:
            pid = (card[i + 1] & 0x1F) << 8 | card[i + 2]
            sent[pid] = sent.get(pid, 0) + 1
    out = bytearray(card)
    for i in range(0, len(out), 188):
        pid = (out[i + 1] & 0x1F) << 8 | out[i + 2]
        counter = (out[i + 3] + n * sent.get(pid, 0)) & 0x0F
        out[i + 3] = (out[i + 3] & 0xF0) | counter
        start = out[i + 1] & 0x40
        control = (out[i + 3] >> 4) & 3
        p = i + 4
        if control & 2:  # adaptation field, which may carry a PCR
            length = out[p]
            if length and out[p + 1] & 0x10:
                q = p + 2
                base = (
                    out[q] << 25
                    | out[q + 1] << 17
                    | out[q + 2] << 9
                    | out[q + 3] << 1
                    | out[q + 4] >> 7
                )
                base = (base + shift) % PTS_WRAP
                out[q : q + 4] = (base >> 1).to_bytes(4, "big")
                out[q + 4] = ((base & 1) << 7) | (out[q + 4] & 0x7F)
            p += 1 + length
        # The start of a PES packet (PAT and PMT start with a pointer field).
        if start and control & 1 and out[p : p + 3] == b"\x00\x00\x01":
            flags = out[p + 7]
            if flags & 0x80:
                _write_pts(out, p + 9, (_read_pts(out, p + 9) + shift) % PTS_WRAP)
            if flags & 0x40:
                _write_pts(out, p + 14, (_read_pts(out, p + 14) + shift) % PTS_WRAP)
    return bytes(out)


class Sample:
    """The in-memory stand-in for pub's homework list."""

    def __init__(self) -> None:
        self.items = [dict(it) for it in SAMPLE_ITEMS]

    def apply(self, namespace: str, signal: dict) -> None:
        if namespace != "homework":
            return
        for it in self.items:
            if it["id"] == signal.get("id"):
                it["done"] = signal.get("action") == "done"


def make_handler(args: argparse.Namespace, host: str, pub: str):
    sample = Sample()
    upstream = {"/stream": host, "/pub": pub}
    allowed = {h.lower() for h in getattr(args, "allow_host", None) or []}

    class Handler(BaseHTTPRequestHandler):
        server_version = "brasenia-preview"

        def send(
            self, code: int, body: bytes = b"", ctype: str = "application/json"
        ) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            # Cross-origin isolation: brs-engine needs SharedArrayBuffer.
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def send_json(self, obj) -> None:
            self.send(200, json.dumps(obj).encode())

        def split(self) -> tuple[str | None, str]:
            for prefix in upstream:
                if self.path == prefix or self.path.startswith(prefix + "/"):
                    return prefix, self.path[len(prefix) :] or "/"
            return None, self.path

        def proxy(self, prefix: str, rest: str, body: bytes | None = None) -> None:
            req = urllib.request.Request(
                upstream[prefix] + rest, data=body, method=self.command
            )
            if body is not None:
                req.add_header(
                    "Content-Type", self.headers.get("Content-Type", "application/json")
                )
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    self.send(
                        r.status,
                        r.read(),
                        r.headers.get("Content-Type", "application/octet-stream"),
                    )
            except urllib.error.HTTPError as e:
                self.send(e.code, e.read(), e.headers.get("Content-Type", "text/plain"))
            except (urllib.error.URLError, OSError) as e:
                self.send(
                    502, f"{upstream[prefix]} unreachable: {e}".encode(), "text/plain"
                )

        def host(self) -> str:
            return self.headers.get("Host") or f"127.0.0.1:{args.port}"

        def refuse_host(self) -> bool:
            if host_ok(self.host(), allowed):
                return False
            self.send(403, b"unexpected Host (see --allow-host)", "text/plain")
            return True

        def do_GET(self) -> None:
            if self.refuse_host():
                return None
            path = self.path.split("?", 1)[0]
            if path in STATIC:
                file, ctype = STATIC[path]
                if not file.exists():
                    return self.send(
                        500,
                        f"{file} missing: run npm ci in preview/".encode(),
                        "text/plain",
                    )
                return self.send(200, file.read_bytes(), ctype)
            if path == "/app.zip":
                origin = f"http://{self.host()}"
                return self.send(200, build_zip(APP, origin), "application/zip")
            if path == "/preview.json":
                label = (
                    "Live reads, live writes"
                    if args.live_writes
                    else ("Live reads, ticks stay here" if args.live else "Sample data")
                )
                return self.send_json({"label": label, "live": args.live})
            prefix, rest = self.split()
            if prefix is None:
                return self.send(404, b"not found", "text/plain")
            if args.live:
                bare = rest.split("?", 1)[0]
                wanted = (
                    bare in LIVE_PUB_GETS
                    if prefix == "/pub"
                    else bool(LIVE_STREAM_GET.fullmatch(bare)) and ".." not in bare
                )
                if not wanted:
                    return self.send(404, b"not a path the app reads", "text/plain")
                return self.proxy(prefix, rest)
            rest = rest.split("?", 1)[0]
            if prefix == "/pub" and rest == "/viewport/panes/homework/items.json":
                return self.send_json({"items": sample.items})
            if prefix == "/stream" and rest == "/peek/index.json":
                return self.send_json(SAMPLE_LINEUP)
            m = re.fullmatch(r"/peek/([a-z0-9-]+)\.png", rest)
            if prefix == "/stream" and m:
                return self.send(
                    200,
                    solid_png(PEEK_COLORS.get(m.group(1), (40, 40, 40))),
                    "image/png",
                )
            if prefix == "/stream" and rest == "/master.m3u8":
                return self.send(
                    200,
                    sample_playlist(time.time()).encode(),
                    "application/vnd.apple.mpegurl",
                )
            m = CARD_SEGMENT.fullmatch(rest)
            if prefix == "/stream" and m:
                segment = card_segment(CARD.read_bytes(), int(m.group(1)))
                return self.send(200, segment, "video/mp2t")
            return self.send(404, b"no sample for this path", "text/plain")

        do_HEAD = do_GET

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.refuse_host():
                return None
            # Only the preview page may tick, not another site open in the same
            # browser. Browsers send Origin on every POST, and a JSON body from
            # another origin would need a CORS preflight, which this server
            # never grants. (Non-browser clients such as brs-cli send no Origin.)
            origin = self.headers.get("Origin")
            ctype = self.headers.get("Content-Type", "")
            if origin is not None and origin != f"http://{self.host()}":
                return self.send(
                    403, b"signals only from the preview page", "text/plain"
                )
            if not ctype.startswith("application/json"):
                return self.send(415, b"signals must be application/json", "text/plain")
            prefix, rest = self.split()
            m = SIGNAL_POST.fullmatch(rest)
            if prefix != "/pub" or not m:
                return self.send(404, b"not found", "text/plain")
            try:
                signal = json.loads(body or b"{}")
            except ValueError:
                return self.send(400, b"bad json", "text/plain")
            if args.live_writes:
                print(f"signal SENT to pub ({m.group(1)}): {signal}", file=sys.stderr)
                return self.proxy(prefix, rest, body)
            sample.apply(m.group(1), signal)
            print(f"signal kept here ({m.group(1)}): {signal}", file=sys.stderr)
            return self.send_json({"ok": True, "preview": True})

        def log_message(self, fmt: str, *a) -> None:
            if args.verbose:
                super().log_message(fmt, *a)

    Handler.sample = sample
    return Handler


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--port", type=int, default=8000)
    p.add_argument(
        "--bind",
        default="127.0.0.1",
        help="address to listen on (default 127.0.0.1; 0.0.0.0 opens it to the LAN)",
    )
    p.add_argument(
        "--allow-host",
        action="append",
        metavar="NAME",
        help="a host name the preview may be opened by, e.g. xubuntu-ws.lan "
        "(localhost and IP addresses always work; repeatable)",
    )
    p.add_argument(
        "--live",
        action="store_true",
        help="read the real homework list, line-up and stream instead of samples",
    )
    p.add_argument(
        "--live-writes",
        action="store_true",
        help="with --live, also send ticks and default-pane choices to pub (changes the wall)",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="log every request")
    args = p.parse_args(argv)
    if args.live_writes and not args.live:
        p.error("--live-writes needs --live")
    host, pub = baked_urls(
        (APP / "components/VideoScene.xml").read_text(encoding="utf-8")
    )
    if not (MODULES / "brs-engine").exists():
        print("serve.py: run `npm ci` in preview/ first", file=sys.stderr)
    server = ThreadingHTTPServer((args.bind, args.port), make_handler(args, host, pub))
    shown = "localhost" if args.bind in ("127.0.0.1", "0.0.0.0") else args.bind
    print(
        f"brasenia preview on http://{shown}:{args.port}/  (Ctrl+C stops it)",
        file=sys.stderr,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
