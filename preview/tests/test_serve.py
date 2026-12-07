"""Tests for preview/serve.py: python3 -m unittest discover -s preview/tests"""

import io
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


class BuildZip(unittest.TestCase):
    def setUp(self):
        data = serve.build_zip(serve.APP, "http://preview.test:8000")
        self.zip = zipfile.ZipFile(io.BytesIO(data))

    def text(self, name):
        return self.zip.read(name).decode("utf-8")

    def test_whole_app_is_packed(self):
        names = set(self.zip.namelist())
        on_disk = {
            p.relative_to(serve.APP).as_posix()
            for p in serve.APP.rglob("*")
            if p.is_file()
        }
        self.assertEqual(names, on_disk)
        self.assertIn("manifest", names)

    def test_urls_point_back_at_the_preview(self):
        scene = self.text("components/VideoScene.xml")
        self.assertEqual(
            serve.baked_urls(scene),
            ("http://preview.test:8000/stream", "http://preview.test:8000/pub"),
        )

    def test_fonts_are_rewritten_everywhere(self):
        for name in self.zip.namelist():
            if name.endswith(".xml"):
                self.assertNotIn("SystemFontFile", self.text(name), name)

    def test_repo_copy_is_untouched(self):
        scene = (serve.APP / "components/VideoScene.xml").read_text(encoding="utf-8")
        self.assertNotIn("preview.test", scene)
        self.assertIn(
            "font:BoldSystemFontFile",
            (serve.APP / "components/Checklist.xml").read_text(encoding="utf-8"),
        )


class Sample(unittest.TestCase):
    def test_tick_and_untick(self):
        s = serve.Sample()
        first = s.items[0]["id"]
        s.apply("homework", {"id": first, "action": "done"})
        self.assertTrue(s.items[0]["done"])
        s.apply("homework", {"id": first, "action": "undo"})
        self.assertFalse(s.items[0]["done"])

    def test_other_namespaces_change_nothing(self):
        s = serve.Sample()
        before = [dict(it) for it in s.items]
        s.apply("rubric", {"id": "default.pane", "action": "set", "label": "clock"})
        self.assertEqual(s.items, before)

    def test_samples_are_not_shared_between_servers(self):
        a, b = serve.Sample(), serve.Sample()
        a.apply("homework", {"id": a.items[0]["id"], "action": "done"})
        self.assertFalse(b.items[0]["done"])


class Png(unittest.TestCase):
    def test_signature_and_size(self):
        png = serve.solid_png((1, 2, 3), 4, 2)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(int.from_bytes(png[16:20], "big"), 4)
        self.assertEqual(int.from_bytes(png[20:24], "big"), 2)


def ts_packets(data):
    """(pid, continuity counter, has payload, PCR, PTS) per packet; None if absent."""
    out = []
    for i in range(0, len(data), 188):
        pid = (data[i + 1] & 0x1F) << 8 | data[i + 2]
        control = (data[i + 3] >> 4) & 3
        p, pcr, pts = i + 4, None, None
        if control & 2:
            length = data[p]
            if length and data[p + 1] & 0x10:
                q = p + 2
                pcr = int.from_bytes(data[q : q + 4], "big") << 1 | data[q + 4] >> 7
            p += 1 + length
        if data[i + 1] & 0x40 and data[p : p + 3] == b"\x00\x00\x01":
            if data[p + 7] & 0x80:
                pts = serve._read_pts(data, p + 9)
        out.append((pid, data[i + 3] & 0x0F, control & 1, pcr, pts))
    return out


class SampleStream(unittest.TestCase):
    TICKS = serve.CARD_SECONDS * 90_000

    def setUp(self):
        self.card = serve.CARD.read_bytes()

    def pts(self, data):
        return [p[4] for p in ts_packets(data) if p[4] is not None]

    def test_playlist_is_a_sliding_live_window(self):
        text = serve.sample_playlist(100.5)
        self.assertTrue(text.startswith("#EXTM3U\n"))
        self.assertIn(f"#EXT-X-TARGETDURATION:{serve.CARD_SECONDS}\n", text)
        self.assertIn("#EXT-X-MEDIA-SEQUENCE:48\n", text)
        self.assertEqual(
            [line for line in text.splitlines() if line.endswith(".ts")],
            ["card-48.ts", "card-49.ts", "card-50.ts"],
        )
        # Live and unbroken: no end, and no discontinuities (they lock up
        # brs-engine's player).
        self.assertNotIn("ENDLIST", text)
        self.assertNotIn("DISCONTINUITY", text)
        later = serve.sample_playlist(100.5 + serve.CARD_SECONDS)
        self.assertIn("#EXT-X-MEDIA-SEQUENCE:49\n", later)

    def test_card_is_as_long_as_card_seconds(self):
        pts = self.pts(self.card)
        frame = pts[1] - pts[0]
        self.assertEqual(max(pts) - min(pts) + frame, self.TICKS)

    def test_segment_zero_is_the_card(self):
        self.assertEqual(serve.card_segment(self.card, 0), self.card)

    def test_segments_run_on_without_a_break(self):
        a = serve.card_segment(self.card, 41)
        b = serve.card_segment(self.card, 42)
        self.assertEqual(min(self.pts(a)), min(self.pts(self.card)) + 41 * self.TICKS)
        both = self.pts(a + b)
        self.assertEqual(
            [y - x for x, y in zip(both, both[1:])], [both[1] - both[0]] * (len(both) - 1)
        )
        pcrs = [p[3] for p in ts_packets(a + b) if p[3] is not None]
        self.assertEqual(pcrs, sorted(pcrs))

    def test_continuity_counters_run_on(self):
        last = {}
        for pid, counter, payload, _, _ in ts_packets(
            b"".join(serve.card_segment(self.card, n) for n in range(5, 9))
        ):
            if pid in last:
                want = (last[pid] + 1) & 0x0F if payload else last[pid]
                self.assertEqual(counter, want, f"pid {pid}")
            last[pid] = counter

    def test_timestamps_wrap_at_33_bits(self):
        n = serve.PTS_WRAP // self.TICKS + 1
        pts = self.pts(serve.card_segment(self.card, n))
        self.assertTrue(all(0 <= p < serve.PTS_WRAP for p in pts))
        self.assertEqual(
            pts[0], (self.pts(self.card)[0] + n * self.TICKS) % serve.PTS_WRAP
        )

    def test_not_mpeg_ts_is_refused(self):
        with self.assertRaises(ValueError):
            serve.card_segment(b"\x00" * 188, 1)
        with self.assertRaises(ValueError):
            serve.card_segment(self.card[:-1], 1)


if __name__ == "__main__":
    unittest.main()


class Requests(unittest.TestCase):
    """The handler's routing, against a real server on a free port.

    Upstream is an address nothing listens on, so any request that reached it
    would come back 502: a 200 proves the request stayed here.
    """

    UNREACHABLE = "http://127.0.0.1:9"

    def start(self, *flags):
        import argparse
        import http.server
        import threading

        args = argparse.Namespace(
            port=0,
            bind="127.0.0.1",
            live="--live" in flags,
            live_writes="--live-writes" in flags,
            allow_host=["preview.lan"],
            verbose=False,
        )
        handler = serve.make_handler(args, self.UNREACHABLE, self.UNREACHABLE)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]
        return handler

    def request(self, method, path, body=None, headers=None):
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(conn.close)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, resp.read()

    def tick(self, origin=True, host=None, ctype="application/json"):
        host = host or f"127.0.0.1:{self.port}"
        headers = {"Host": host, "Content-Type": ctype}
        if origin is True:
            headers["Origin"] = f"http://{host}"
        elif origin:
            headers["Origin"] = origin
        body = b'{"id": "sample-1", "action": "done", "label": "x"}'
        return self.request("POST", "/pub/api/signals/homework", body, headers)

    def test_default_ticks_stay_here(self):
        handler = self.start()
        self.assertEqual(self.tick()[0], 200)
        self.assertTrue(handler.sample.items[0]["done"])

    def test_live_ticks_stay_here_without_live_writes(self):
        handler = self.start("--live")
        self.assertEqual(self.tick()[0], 200)
        self.assertTrue(handler.sample.items[0]["done"])

    def test_live_writes_go_upstream(self):
        handler = self.start("--live", "--live-writes")
        self.assertEqual(self.tick()[0], 502)
        self.assertFalse(handler.sample.items[0]["done"])

    def test_tick_from_another_site_is_refused(self):
        handler = self.start("--live", "--live-writes")
        self.assertEqual(self.tick(origin="http://example.com")[0], 403)
        self.assertFalse(handler.sample.items[0]["done"])

    def test_tick_must_be_json(self):
        self.start()
        self.assertEqual(self.tick(ctype="text/plain")[0], 415)

    def test_client_without_origin_may_tick(self):
        self.start()
        self.assertEqual(self.tick(origin=None)[0], 200)

    def test_unknown_signal_namespace_is_refused(self):
        self.start()
        status, _ = self.request(
            "POST",
            "/pub/api/signals/other",
            b"{}",
            {"Content-Type": "application/json"},
        )
        self.assertEqual(status, 404)

    def test_rebound_host_name_is_refused(self):
        self.start()
        status, _ = self.request(
            "GET", "/app.zip", headers={"Host": "evil.example:8000"}
        )
        self.assertEqual(status, 403)
        self.assertEqual(self.tick(host="evil.example:8000")[0], 403)

    def test_allowed_names_and_addresses_pass(self):
        self.start()
        for host in ("localhost:8000", "192.168.1.5:8000", "[::1]:8000", "preview.lan"):
            with self.subTest(host=host):
                status, _ = self.request("GET", "/preview.json", headers={"Host": host})
                self.assertEqual(status, 200)

    def test_live_reads_only_what_the_app_reads(self):
        self.start("--live")
        for path in (
            "/pub/api/states",
            "/pub/",
            "/stream/admin",
            "/stream/../etc.m3u8",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)
        for path in (
            "/pub/viewport/panes/homework/items.json",
            "/stream/peek/index.json",
            "/stream/master.m3u8",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 502)

    def test_sample_mode_plays_the_card(self):
        self.start()
        status, body = self.request("GET", "/stream/master.m3u8")
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b"#EXTM3U"))
        status, body = self.request("GET", "/stream/card-5.ts")
        self.assertEqual(status, 200)
        self.assertEqual(body, serve.card_segment(serve.CARD.read_bytes(), 5))
        for path in ("/stream/card-x.ts", "/stream/card-1234567890123.ts"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)

    def test_live_mode_proxies_the_stream(self):
        self.start("--live")
        self.assertEqual(self.request("GET", "/stream/card-5.ts")[0], 502)
