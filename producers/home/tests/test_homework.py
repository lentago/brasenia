import os
import shutil
import tempfile
import unittest
from zoneinfo import ZoneInfo

from helpers import TOKEN, Clock, FakeHA

from home_producer import homework
from home_producer.producer import Producer

TZ = ZoneInfo("America/New_York")
LIST = "todo.homework"


def item(summary, status="needs_action"):
    return {"summary": summary, "uid": summary.lower(), "status": status}


def render(items, name="Homework"):
    return homework.render_homework(name, items, Clock()(), TZ)


class RenderTest(unittest.TestCase):

    def test_entries_keep_order_and_status_and_drop_blank_and_junk(self):
        items = [item("Math sheet"), item("Spelling", "completed"), item("  "), "junk",
                 {"summary": "Odd", "status": "something_else"}, item("Read 20 minutes")]
        self.assertEqual(homework.entries(items),
                         [("Math sheet", False), ("Spelling", True), ("Read 20 minutes", False)])

    def test_progress_is_counted_in_the_header(self):
        page = render([item("Math sheet", "completed"), item("Spelling"), item("Reading")])
        self.assertIn("1 of 3 done", page)
        self.assertIn('<meta name="brasenia-canvas" content="1920x1080">', page)
        self.assertIn("Homework · updated 8:40 PM", page)

    def test_one_progress_segment_per_item_filled_when_done(self):
        page = render([item("A", "completed"), item("B"), item("C", "completed")])
        self.assertEqual(page.count('class="seg done"'), 2)
        self.assertEqual(page.count('class="seg"'), 1)

    def test_a_done_item_is_drawn_bright_with_a_check(self):
        page = render([item("Math sheet", "completed"), item("Spelling")])
        self.assertIn('class="item done" style="--c: %s"><div class="box">✔</div>'
                      '<div class="name">Math sheet</div>' % homework.PALETTE[0], page)
        self.assertIn('class="item" style="--c: %s"><div class="box"></div>'
                      '<div class="name">Spelling</div>' % homework.PALETTE[1], page)

    def test_items_stay_in_list_order_when_ticked(self):
        page = render([item("First", "completed"), item("Second"), item("Third", "completed")])
        self.assertLess(page.index(">First<"), page.index(">Second<"))
        self.assertLess(page.index(">Second<"), page.index(">Third<"))

    def test_names_are_escaped(self):
        page = render([item("Read <b>&</b> 'notes'")])
        self.assertIn("Read &lt;b&gt;&amp;&lt;/b&gt; &#x27;notes&#x27;", page)

    def test_all_done_celebrates_in_gold(self):
        page = render([item("Math sheet", "completed"), item("Spelling", "completed")])
        self.assertIn("All done!", page)
        self.assertIn("All 2 done!", page)
        self.assertIn("2 things checked off", page)
        self.assertIn("--band: %s" % homework.DONE_BAND, page)
        self.assertNotIn('class="item', page)

    def test_a_single_finished_item(self):
        page = render([item("Spelling", "completed")])
        self.assertIn("Done!", page)
        self.assertIn("1 thing checked off", page)

    def test_empty_list_says_so_calmly(self):
        page = render([])
        self.assertIn("Nothing on the homework list yet", page)
        self.assertIn("--band: %s" % homework.EMPTY_BAND, page)
        self.assertNotIn("All done!", page)

    def test_colors_cycle_through_the_palette(self):
        self.assertEqual(homework.color(0), homework.color(len(homework.PALETTE)))
        self.assertEqual(len(set(homework.PALETTE)), len(homework.PALETTE))

    def test_layout_uses_one_column_then_two(self):
        self.assertEqual(homework.layout(5), ([5], 0))
        self.assertEqual(homework.layout(homework.ROWS), ([homework.ROWS], 0))
        self.assertEqual(homework.layout(homework.ROWS + 2), ([homework.ROWS, 2], 0))

    def test_a_long_list_ends_in_more(self):
        room = homework.COLUMNS * homework.ROWS
        items = [item("thing %d" % i) for i in range(room + 4)]
        page = render(items)
        self.assertIn("+5 more", page)
        self.assertEqual(page.count('class="item'), room - 1)
        self.assertEqual(page.count('class="seg'), room + 4)

    def test_rows_fit_the_band(self):
        # header 90 + bar margin 24 + bar + list margin 24 + ROWS rows and their gaps,
        # within the 933 px main area
        rows = homework.ROWS * homework.ROW_H + (homework.ROWS - 1) * homework.ROW_GAP
        self.assertLessEqual(90 + 24 + homework.BAR_H + 24 + rows, 933)


class ProducerHomeworkTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.token_file = os.path.join(self.root, "ha-token")
        with open(self.token_file, "w") as fh:
            fh.write(TOKEN)
        self.webroot = os.path.join(self.root, "www")

    def make(self, fake, **kw):
        return Producer(self.webroot, self.token_file, "http://ha.test:8123", tz="America/New_York",
                        transport=fake, clock=Clock(), **kw)

    def pane(self, pane_id="homework", name="pane.html"):
        path = os.path.join(self.webroot, "viewport", "panes", pane_id, name)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def test_off_by_default(self):
        fake = FakeHA(todo=(LIST, "Homework", [item("Math sheet")]))
        self.make(fake).cycle()
        self.assertIsNone(self.pane())
        self.assertNotIn(LIST, [c[2]["entity_id"] for c in fake.todo_calls()])

    def test_a_named_list_becomes_an_ambient_pane_with_open_and_done_items(self):
        fake = FakeHA(todo=(LIST, "Homework", [item("Math sheet", "completed"), item("Spelling")]))
        self.make(fake, homework_entity=LIST).cycle()
        page = self.pane()
        self.assertIn(">Math sheet<", page)
        self.assertIn(">Spelling<", page)
        self.assertIn("1 of 2 done", page)
        manifest = self.pane(name="manifest.json")
        self.assertIn('"class": "ambient"', manifest)
        self.assertIn('"title": "Homework"', manifest)
        call = [c for c in fake.todo_calls() if c[2]["entity_id"] == LIST][0]
        self.assertEqual(call[2], {"entity_id": LIST, "status": ["needs_action", "completed"]})

    def test_shopping_and_homework_side_by_side(self):
        fake = FakeHA(todo=[("todo.alexa_shopping_list", "Shopping list", [item("Milk")]),
                            (LIST, "Homework", [item("Spelling")])])
        self.make(fake, homework_entity=LIST).cycle()
        self.assertIn(">Spelling<", self.pane())
        self.assertIn(">Milk<", self.pane("shopping"))
        self.assertNotIn("Spelling", self.pane("shopping"))

    def test_a_named_list_that_is_missing_means_no_pane(self):
        fake = FakeHA()
        self.make(fake, homework_entity=LIST).cycle()
        self.assertIsNone(self.pane())
        self.assertEqual(fake.todo_calls(), [])

    def test_the_pane_leaves_when_the_list_does_or_is_unnamed(self):
        fake = FakeHA(todo=(LIST, "Homework", [item("Spelling")]))
        p = self.make(fake, homework_entity=LIST)
        p.cycle()
        self.assertIsNotNone(self.pane())
        fake.states = [s for s in fake.states if s["entity_id"] != LIST]
        p.cycle()
        self.assertIsNone(self.pane())
        fake2 = FakeHA(todo=(LIST, "Homework", [item("Spelling")]))
        self.make(fake2, homework_entity=LIST).cycle()
        self.assertIsNotNone(self.pane())
        self.make(fake2, homework_entity="").cycle()
        self.assertIsNone(self.pane())

    def test_a_failed_read_leaves_the_pane_as_it_was(self):
        fake = FakeHA(todo=(LIST, "Homework", [item("Spelling")]))
        p = self.make(fake, homework_entity=LIST)
        p.cycle()
        before = self.pane()
        fake.todo_status = 500
        fake.todo = (LIST, "Homework", [item("Spelling", "completed")])
        p.cycle()
        self.assertEqual(self.pane(), before)


if __name__ == "__main__":
    unittest.main()
