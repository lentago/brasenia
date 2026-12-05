import os
import shutil
import tempfile
import unittest
from zoneinfo import ZoneInfo

from helpers import TOKEN, Clock, FakeHA

from home_producer import shopping
from home_producer.producer import Producer

TZ = ZoneInfo("America/New_York")
LIST = "todo.alexa_shopping_list"


def item(summary, status="needs_action"):
    return {"summary": summary, "uid": summary.lower(), "status": status}


class RenderTest(unittest.TestCase):

    def test_open_items_keeps_order_and_drops_done_and_blank(self):
        items = [item("Dog food"), item("Pears", "completed"), item("  "), item("Fruit juice"), "junk"]
        self.assertEqual(shopping.open_items(items), ["Dog food", "Fruit juice"])

    def test_layout_fills_columns_in_order(self):
        cols, hidden = shopping.layout(["a", "b", "c", "d", "e"], columns=3, rows=2)
        self.assertEqual((cols, hidden), ([["a", "b"], ["c", "d"], ["e"]], 0))

    def test_layout_ends_a_long_list_in_more(self):
        names = [str(i) for i in range(10)]
        cols, hidden = shopping.layout(names, columns=2, rows=3)
        self.assertEqual(cols, [["0", "1", "2"], ["3", "4"]])
        self.assertEqual(hidden, 5)  # 5 shown + "+5 more" in the sixth slot

    def test_page_lists_the_items_escaped(self):
        page = shopping.render_shopping("Shopping list", [item("Dog food"), item("M&M's <big>")],
                                        Clock()(), TZ)
        self.assertIn('<meta name="brasenia-canvas" content="1920x1080">', page)
        self.assertIn(">Dog food<", page)
        self.assertIn("M&amp;M&#x27;s &lt;big&gt;", page)
        self.assertIn("2 items", page)
        self.assertIn("Shopping list · updated 8:40 PM", page)

    def test_empty_list_says_so(self):
        page = shopping.render_shopping("Shopping list", [item("Pears", "completed")], Clock()(), TZ)
        self.assertIn("The shopping list is empty", page)
        self.assertIn("Nothing to buy", page)

    def test_a_full_band_shows_more(self):
        items = [item("thing %d" % i) for i in range(50)]
        page = shopping.render_shopping("Shopping list", items, Clock()(), TZ)
        self.assertIn("+%d more" % (50 - (shopping.COLUMNS * shopping.ROWS - 1)), page)
        self.assertEqual(page.count('class="item"'), shopping.COLUMNS * shopping.ROWS - 1)

    def test_rows_fit_the_band(self):
        # header 90 + margin 24 + column padding 24 + ROWS rows must stay within the 933 px main area
        self.assertLessEqual(90 + 24 + 24 + shopping.ROWS * shopping.ROW_H, 933)


class ProducerShoppingTest(unittest.TestCase):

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

    def pane(self, name="pane.html"):
        path = os.path.join(self.webroot, "viewport", "panes", "shopping", name)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def test_the_list_becomes_an_ambient_pane(self):
        fake = FakeHA(todo=(LIST, "Shopping list", [item("Dog food"), item("Fruit juice")]))
        self.make(fake).cycle()
        self.assertIn(">Fruit juice<", self.pane())
        self.assertIn('"class": "ambient"', self.pane("manifest.json"))
        self.assertIn('"title": "Shopping"', self.pane("manifest.json"))
        self.assertEqual(fake.todo_calls()[0][2], {"entity_id": LIST, "status": ["needs_action"]})

    def test_no_list_entity_no_pane(self):
        fake = FakeHA()
        self.make(fake).cycle()
        self.assertIsNone(self.pane())
        self.assertEqual(fake.todo_calls(), [])

    def test_the_pane_leaves_when_the_list_does(self):
        fake = FakeHA(todo=(LIST, "Shopping list", [item("Dog food")]))
        p = self.make(fake)
        p.cycle()
        self.assertIsNotNone(self.pane())
        fake.states = [s for s in fake.states if s["entity_id"] != LIST]
        p.cycle()
        self.assertIsNone(self.pane())

    def test_a_failed_read_leaves_the_pane_as_it_was(self):
        fake = FakeHA(todo=(LIST, "Shopping list", [item("Dog food")]))
        p = self.make(fake)
        p.cycle()
        before = self.pane()
        fake.todo_status = 500
        fake.todo = (LIST, "Shopping list", [item("Something new")])
        p.cycle()
        self.assertEqual(self.pane(), before)

    def test_another_list_can_be_chosen_or_none(self):
        fake = FakeHA(todo=("todo.groceries", "Groceries", [item("Milk")]))
        self.make(fake, shopping_entity="todo.groceries").cycle()
        self.assertIn(">Milk<", self.pane())
        self.make(fake, shopping_entity="").cycle()
        self.assertIsNone(self.pane())


if __name__ == "__main__":
    unittest.main()
