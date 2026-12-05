#!/usr/bin/env python3
"""Draw the Roku homework checklist's images and synthesize its sounds (ADR-0025).

Stdlib only and deterministic: the same script always writes the same bytes,
so the files in roku-app/ can be regenerated and diffed, and nothing in the
app comes from elsewhere (no sound or icon packs, no licences to track).

    python3 scripts/make-checklist-assets.py            # writes into roku-app/

Images (white on transparent; the app tints them with each item's color):
  images/check.png   a bold check mark, 96x96
  images/star.png    a five-point star, 128x128

Sounds (16-bit mono PCM WAV, 22.05 kHz, the format Roku's SoundEffect plays):
  sounds/tick1.wav .. tick8.wav  a bell, one pentatonic step higher per item
                                 ticked, so a list "climbs" as it is done
  sounds/fanfare.wav             an arpeggio and chord for the last tick
  sounds/untick.wav              two soft falling notes
  sounds/move.wav                a quiet click as the highlight moves
"""

import math
import os
import struct
import sys
import wave
import zlib

RATE = 22050
PEAK = 0.4  # of full scale: bright, not loud; the TV's volume does the rest


# --- images -----------------------------------------------------------------

def png(path, size, coverage, ss=4):
    """Write a white RGBA PNG whose alpha is ``coverage(x, y)`` (0..1),
    supersampled ``ss``×``ss`` per pixel for smooth edges."""
    rows = []
    for py in range(size):
        row = bytearray([0])  # filter type 0
        for px in range(size):
            hit = 0
            for sy in range(ss):
                for sx in range(ss):
                    hit += coverage((px + (sx + 0.5) / ss) / size, (py + (sy + 0.5) / ss) / size)
            row += bytes((255, 255, 255, round(255 * hit / (ss * ss))))
        rows.append(bytes(row))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n")
        fh.write(chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)))
        fh.write(chunk(b"IDAT", zlib.compress(b"".join(rows), 9)))
        fh.write(chunk(b"IEND", b""))


def seg_dist(x, y, a, b):
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - (ax + t * dx), y - (ay + t * dy))


def check(x, y):
    pts = [(0.18, 0.52), (0.41, 0.75), (0.83, 0.27)]
    d = min(seg_dist(x, y, pts[0], pts[1]), seg_dist(x, y, pts[1], pts[2]))
    return 1.0 if d <= 0.085 else 0.0


STAR = [(0.5 + (0.48 if i % 2 == 0 else 0.2) * math.sin(i * math.pi / 5),
         0.53 - (0.48 if i % 2 == 0 else 0.2) * math.cos(i * math.pi / 5)) for i in range(10)]


def star(x, y):
    inside = False
    for i in range(len(STAR)):
        (x1, y1), (x2, y2) = STAR[i], STAR[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return 1.0 if inside else 0.0


# --- sounds -----------------------------------------------------------------

def bell(freq, length, start=0.0, tau=0.18, amp=1.0):
    """(start, samples) of a soft bell: a sine and two quiet overtones,
    a 5 ms attack and an exponential decay."""
    n = int(length * RATE)
    out = []
    for i in range(n):
        t = i / RATE
        env = min(1.0, t / 0.005) * math.exp(-t / tau)
        s = (math.sin(2 * math.pi * freq * t) + 0.35 * math.sin(4 * math.pi * freq * t)
             + 0.12 * math.sin(6 * math.pi * freq * t)) / 1.47
        out.append(amp * env * s)
    return start, out


def mix(parts, length):
    buf = [0.0] * int(length * RATE)
    for start, samples in parts:
        off = int(start * RATE)
        for i, s in enumerate(samples):
            if off + i < len(buf):
                buf[off + i] += s
    top = max(1e-9, max(abs(s) for s in buf))
    return [s / top * PEAK for s in buf]


def wav(path, samples):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", round(s * 32767)) for s in samples))


# C major pentatonic from C5: each tick a step higher than the last.
STEPS = [523.25, 587.33, 659.25, 783.99, 880.00, 1046.50, 1174.66, 1318.51]


def main(root):
    images = os.path.join(root, "images")
    sounds = os.path.join(root, "sounds")
    os.makedirs(images, exist_ok=True)
    os.makedirs(sounds, exist_ok=True)
    png(os.path.join(images, "check.png"), 96, check)
    png(os.path.join(images, "star.png"), 128, star)
    for k, f in enumerate(STEPS, 1):
        # a quick grace note a fifth below, then the bell: a "ding" with a lift
        wav(os.path.join(sounds, "tick%d.wav" % k),
            mix([bell(f * 2 / 3, 0.08, tau=0.03, amp=0.5), bell(f, 0.5, start=0.04)], 0.55))
    arp = [bell(f, 0.3, start=0.11 * i, tau=0.12) for i, f in enumerate(STEPS[0:6:2] + [STEPS[5]])]
    chord = [bell(f, 1.1, start=0.48, tau=0.45, amp=0.7) for f in (523.25, 659.25, 783.99, 1046.50)]
    wav(os.path.join(sounds, "fanfare.wav"), mix(arp + chord, 1.6))
    wav(os.path.join(sounds, "untick.wav"),
        mix([bell(783.99, 0.18, tau=0.06, amp=0.6), bell(523.25, 0.3, start=0.12, tau=0.1, amp=0.6)], 0.42))
    wav(os.path.join(sounds, "move.wav"), [s * 0.4 for s in mix([bell(1760, 0.04, tau=0.008)], 0.04)])


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..", "roku-app"))
