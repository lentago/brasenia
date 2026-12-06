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


if __name__ == "__main__":
    unittest.main()
