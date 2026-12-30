import os
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from compositor import gallery, rubric  # noqa: E402

T0 = datetime(2026, 10, 7, 12, 0, 0, tzinfo=timezone.utc)
ABSENT = {"present": False, "title": "Family Brief", "pane": None, "rev": None}


def pane(pane_id, cls="ambient", title=None, created=T0, rev="abc", source=None):
    manifest = {"schema": 1, "class": cls, "title": title or "%s title" % pane_id,
                "created": rubric.iso(created), "ttl_minutes": 10, "author": "t@u"}
    files = {"pane.html", "manifest.json"}
    if source:
        manifest["source"] = source
        files = {"manifest.json"}
    return {"id": pane_id, "files": files, "manifest": manifest, "rev": rev}


def page(panes, brief=ABSENT, hidden=None, canvas=lambda name, rev: (1920, 1080)):
    pointer, _ = rubric.decide(panes, T0, {}, brief_present=brief["present"], hidden=hidden)
    return gallery.render(rubric.explain(panes, T0, pointer, hidden=hidden), brief, canvas)


def ids(text):
    return re.findall(r'<article class="card [a-z]+" id="([^"]+)"', text)


class Gallery(unittest.TestCase):

    def test_every_live_pane_is_framed_and_the_one_on_the_wall_is_marked(self):
        text, _ = page([pane("a"), pane("b")])
        self.assertEqual(ids(text), ["a", "b"])
        self.assertIn('sandbox="" tabindex="-1" title="a title" src="panes/a/pane.html?rev=abc"', text)
        self.assertEqual(text.count('<span class="badge">on the wall now</span>'), 1)

    def test_a_hidden_pane_is_here_and_says_so(self):
        text, _ = page([pane("a"), pane("b")], hidden=frozenset({"b"}))
        self.assertEqual(ids(text), ["a", "b"])
        self.assertIn('class="card hidden" id="b"', text)
        self.assertIn("hidden from the wall", text)

    def test_expired_and_malformed_panes_are_left_out(self):
        bad = pane("bad")
        bad["manifest"] = rubric.Malformed("no")
        text, _ = page([pane("a"), pane("old", created=T0 - timedelta(hours=1)), bad])
        self.assertEqual(ids(text), ["a"])

    def test_urgent_panes_come_first_then_titles_whichever_is_on_the_wall(self):
        text, _ = page([pane("z", title="Apples"), pane("a", title="Zebras"), pane("m", "attention")])
        self.assertEqual(ids(text), ["m", "z", "a"])

    def test_a_link_pane_is_a_link_not_a_frame(self):
        text, _ = page([pane("pr", source={"url": "https://github.com/x/y/pull/1"})])
        self.assertEqual(ids(text), ["pr"])
        self.assertNotIn("<iframe sandbox", text)
        self.assertIn('href="https://github.com/x/y/pull/1"', text)

    def test_the_briefing_is_here_unless_its_pane_is(self):
        brief = {"present": True, "title": "Family Brief", "pane": "a", "rev": "r1"}
        self.assertEqual(ids(page([pane("a")], brief)[0]), ["a"])
        text, _ = page([pane("b")], brief)
        self.assertEqual(sorted(ids(text)), ["_briefing", "b"])
        self.assertIn('src="briefing/pane.html?rev=r1"', text)

    def test_titles_are_escaped(self):
        text, _ = page([pane("a", title='<b>"x"</b>')])
        self.assertNotIn("<b>", text)

    def test_an_empty_bus_says_so(self):
        text, _ = page([])
        self.assertIn('<p id="empty">', text)
        self.assertIn('<p id="empty" hidden>', page([pane("a")])[0])

    def test_nothing_external_is_loaded(self):
        text, _ = page([pane("a")])
        self.assertIsNone(re.search(r'(src|href)="https?:', text))

    def test_the_key_follows_the_rev(self):
        one, key = page([pane("a", rev="1")])
        self.assertEqual(gallery.key_of(one), key)
        self.assertEqual(page([pane("a", rev="1")])[1], key)
        self.assertNotEqual(page([pane("a", rev="2")])[1], key)

    def test_canvas(self):
        self.assertEqual(gallery.canvas_of('<meta name="brasenia-canvas" content="1920x1080">'), (1920, 1080))
        self.assertEqual(gallery.canvas_of("<title>old pane</title>"), (1280, 720))
        self.assertIn('data-w="1280" data-h="720"', page([pane("a")], canvas=lambda n, r: (1280, 720))[0])


if __name__ == "__main__":
    unittest.main()
