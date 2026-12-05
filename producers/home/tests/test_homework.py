import json
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from helpers import TOKEN, Clock, FakeHA

from home_producer import __main__ as main_mod
from home_producer import homework
from home_producer.producer import Producer

TZ = ZoneInfo("America/New_York")
LIST = "todo.homework"


def item(summary, status="needs_action"):
    return {"summary": summary, "uid": summary.lower(), "status": status}


NOW = "2026-10-29T00:40:00Z"  # helpers.Clock's start


def tick(uid, action="done", ts=NOW, client="192.0.2.21"):
    return json.dumps({"ts": ts, "id": uid, "action": action, "client": client}) + "\n"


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
        self.assertIn("Homework · updated 8:40 PM · OK on the remote to tick", page)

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


class ItemsAndTicksTest(unittest.TestCase):

    def test_items_doc_is_what_the_app_draws(self):
        doc = json.loads(homework.items_doc(
            "Homework", [item("Math sheet", "completed"), {"summary": "No uid"}, item(" ")],
            Clock()()))
        self.assertEqual(doc["schema"], 1)
        self.assertEqual(doc["done"], 1)
        self.assertEqual(doc["updated"], NOW)
        self.assertEqual(doc["items"], [
            {"id": "math sheet", "summary": "Math sheet", "done": True, "color": homework.PALETTE[0]},
            {"id": "No uid", "summary": "No uid", "done": False, "color": homework.PALETTE[1]},
        ])

    def test_new_ticks_maps_actions_and_skips_the_rest(self):
        now = Clock()()
        lines = [tick("math sheet"), tick("spelling", "undo"), "not json\n", "[]\n",
                 tick("x", "set"), tick("", "done"),
                 tick("old", ts="2026-10-29T00:20:00Z"),        # 20 minutes ago
                 tick("future", ts="2026-10-29T00:50:00Z"),
                 json.dumps({"id": "nots", "action": "done"}) + "\n"]
        ticks = homework.new_ticks(lines, now, set())
        self.assertEqual([(t[1], t[2]) for t in ticks],
                         [("math sheet", "completed"), ("spelling", "needs_action")])
        seen = {ticks[0][0]}
        self.assertEqual([t[1] for t in homework.new_ticks(lines, now, seen)], ["spelling"])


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


class SignalsTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.token_file = os.path.join(self.root, "ha-token")
        with open(self.token_file, "w") as fh:
            fh.write(TOKEN)
        self.webroot = os.path.join(self.root, "www")
        self.items = [item("Math sheet"), item("Spelling")]
        self.fake = FakeHA(todo=(LIST, "Homework", self.items))
        self.p = Producer(self.webroot, self.token_file, "http://ha.test:8123",
                          tz="America/New_York", transport=self.fake, clock=Clock(),
                          homework_entity=LIST)
        self.p.cycle()

    def post(self, *lines):
        os.makedirs(os.path.join(self.webroot, "signals"), exist_ok=True)
        with open(os.path.join(self.webroot, "signals", "homework.jsonl"), "a") as fh:
            fh.writelines(lines)

    def pane(self, name="pane.html"):
        with open(os.path.join(self.webroot, "viewport", "panes", "homework", name)) as fh:
            return fh.read()

    def test_the_pane_carries_items_json(self):
        doc = json.loads(self.pane("items.json"))
        self.assertEqual([i["id"] for i in doc["items"]], ["math sheet", "spelling"])

    def test_no_log_no_calls(self):
        self.assertEqual(self.p.signals(), 0)
        self.assertEqual(self.fake.update_calls(), [])

    def test_a_tick_reaches_home_assistant_and_the_pane_at_once(self):
        self.post(tick("math sheet"))
        self.assertEqual(self.p.signals(), 1)
        self.assertEqual(self.fake.update_calls()[0][2],
                         {"entity_id": LIST, "item": "math sheet", "status": "completed"})
        self.assertIn("1 of 2 done", self.pane())
        self.assertTrue(json.loads(self.pane("items.json"))["items"][0]["done"])

    def test_undo_unticks(self):
        self.items[1]["status"] = "completed"
        self.post(tick("spelling", "undo"))
        self.p.signals()
        self.assertEqual(self.items[1]["status"], "needs_action")

    def test_each_tick_is_applied_once(self):
        self.post(tick("math sheet"))
        self.p.signals()
        self.assertEqual(self.p.signals(), 0)            # log unchanged: not even read
        self.post(tick("spelling"))
        self.assertEqual(self.p.signals(), 1)
        self.assertEqual(len(self.fake.update_calls()), 2)

    def test_the_last_tick_finishes_the_list(self):
        self.post(tick("math sheet"), tick("spelling"))
        self.assertEqual(self.p.signals(), 2)
        self.assertIn("All done!", self.pane())

    def test_an_item_not_on_the_list_is_ignored(self):
        self.post(tick("feed the cat"))
        self.assertEqual(self.p.signals(), 0)
        self.assertEqual(self.fake.update_calls(), [])

    def test_a_failed_update_is_tried_again(self):
        self.fake.update_status = 500
        self.post(tick("math sheet"))
        self.assertEqual(self.p.signals(), 0)
        self.fake.update_status = 200
        self.assertEqual(self.p.signals(), 1)
        self.assertEqual(self.items[0]["status"], "completed")

    def test_without_a_list_signals_do_nothing(self):
        p = Producer(self.webroot, self.token_file, "http://ha.test:8123",
                     transport=self.fake, clock=Clock())
        self.post(tick("math sheet"))
        self.assertEqual(p.signals(), 0)
        self.assertEqual(self.fake.update_calls(), [])


class WaitTest(unittest.TestCase):

    def test_polls_signals_between_cycles_only_with_a_list(self):
        t = [0.0]
        slept = []

        def sleep(s):
            slept.append(s)
            t[0] += s

        calls = []
        producer = SimpleNamespace(signals=lambda: calls.append(t[0]))
        args = SimpleNamespace(homework="todo.homework", interval=10.0, signal_interval=3.0)
        main_mod.wait(producer, args, sleep=sleep, monotonic=lambda: t[0])
        self.assertEqual(slept, [3.0, 3.0, 3.0, 1.0])
        self.assertEqual(len(calls), 4)
        slept.clear()
        main_mod.wait(producer, SimpleNamespace(homework="", interval=10.0, signal_interval=3.0),
                      sleep=sleep, monotonic=lambda: t[0])
        self.assertEqual(slept, [10.0])


if __name__ == "__main__":
    unittest.main()
