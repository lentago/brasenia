import re
import unittest
from zoneinfo import ZoneInfo

from helpers import Clock, states

from home_producer import home

TZ = ZoneInfo("America/New_York")


def names(entries):
    return [e[0] for e in entries]


class Summarize(unittest.TestCase):

    def setUp(self):
        self.groups = home.summarize(states())

    def test_alarm_panels_and_their_states(self):
        self.assertEqual(self.groups["alarm"], [("Cameras", "Armed away", "ok"),
                                                ("House alarm", "Disarmed", "muted")])

    def test_people_skip_an_account_that_never_reports(self):
        self.assertEqual(self.groups["people"], [("Alex", "Home", "ok"), ("Robin", "Work", ""),
                                                 ("Sam", "Away", "muted")])

    def test_doors_and_windows_open_first_offline_last_no_shades_or_motion(self):
        self.assertEqual(names(self.groups["openings"]),
                         ["Back door", "Garage right", "Basement door", "Front door", "Garage left",
                          "Kitchen window", "Sliding door", "Attic hatch"])
        self.assertEqual(self.groups["openings"][0][1:], ("Open", "warn"))
        self.assertEqual(self.groups["openings"][-1][1:], ("Offline", "faint"))

    def test_locks_and_water(self):
        self.assertEqual(self.groups["locks"], [("Back door lock", "Unlocked", ""),
                                                ("Front door lock", "Locked", "muted")])
        self.assertEqual(self.groups["water"], [("Washer leak", "Dry", "muted"),
                                                ("Water heater leak", "Dry", "muted")])

    def test_climate(self):
        by = {c["name"]: c for c in self.groups["climate"]}
        self.assertEqual(by["Downstairs"], {"name": "Downstairs", "current": "69°", "set": "set 69°",
                                            "action": ("heating", "heat"), "humidity": "50% RH", "preset": ""})
        self.assertEqual(by["Upstairs"]["current"], "68°")       # 67.5 rounds half up
        self.assertEqual(by["Upstairs"]["preset"], "eco")        # "none" is not worth a word
        self.assertEqual(by["Garage heater"]["action"], ("off", "faint"))
        self.assertEqual(by["Garage heater"]["set"], "")

    def test_motion_lights_and_the_weather(self):
        self.assertEqual(self.groups["motion"], [("Hall motion", "Motion", "warn"),
                                                 ("Office motion", "Motion", "warn"),
                                                 ("Family room motion", "Clear", "muted")])
        # only groups that are on: a room is one line, not one per bulb, and Family room is off
        self.assertEqual(self.groups["lights"], [("Kitchen", "60%", ""), ("Outdoor", "On", "")])
        self.assertEqual(self.groups["weather"], "44° partly cloudy")

    def test_a_light_in_no_group_counts_on_its_own_and_a_malformed_one_does_not_break_it(self):
        doc = states()
        doc.append({"entity_id": "light.shed", "state": "on", "attributes": {"friendly_name": "Shed"}})
        doc.append({"entity_id": "light.broken", "state": "on", "attributes": None})
        self.assertEqual(names(home.summarize(doc)["lights"]), ["Broken", "Kitchen", "Outdoor", "Shed"])

    def test_lights_in_a_group_are_not_listed_beside_it(self):
        self.assertNotIn("Kitchen pendants", names(self.groups["lights"]))

    def test_now_playing_skips_group_followers_idle_players_and_sorts_playing_first(self):
        playing = self.groups["playing"]
        self.assertEqual([(m["name"], m["label"], m["what"]) for m in playing[:3]],
                         [("Kitchen", "Playing", "Here Comes the Sun · The Beatles"),
                          ("Office", "Paused", "Morning Edition · NPR"),
                          ("Basement TV", "On", "YouTube")])
        # a TV is always listed: one in standby last, on one line
        self.assertEqual(playing[3:], [("Upstairs TV", "Standby", "muted")])

    def test_every_tv_is_listed_whatever_its_state(self):
        doc = states()
        for s in doc:
            if s["entity_id"] == "media_player.basement_tv":
                s["state"] = "idle"
                del s["attributes"]["app_name"]
            if s["entity_id"] == "media_player.upstairs_tv":
                s["state"] = "off"
        playing = home.summarize(doc)["playing"]
        on = [(m["name"], m["label"], m["what"]) for m in playing if isinstance(m, dict)]
        self.assertIn(("Basement TV", "On", "YouTube"), on)
        self.assertEqual(playing[-1], ("Upstairs TV", "Off", "muted"))
        for s in doc:
            if s["entity_id"] == "media_player.upstairs_tv":
                s["state"] = "unavailable"
        self.assertEqual(home.summarize(doc)["playing"][-1], ("Upstairs TV", "Offline", "faint"))
        names_ = [m["name"] if isinstance(m, dict) else m[0] for m in playing]
        self.assertNotIn("Bedroom", names_)     # an idle speaker is not a TV

    def test_switches_show_only_when_named(self):
        self.assertEqual(self.groups["blocks"], [])
        self.assertNotIn("porch", names(self.groups["lights"]))

    def test_a_named_switch_is_a_light_while_on(self):
        groups = home.summarize(states(), lights={"switch.porch": "Back porch"})
        self.assertEqual(groups["lights"], [("Back porch", "On", ""), ("Kitchen", "60%", ""),
                                            ("Outdoor", "On", "")])
        doc = states()
        for s in doc:
            if s["entity_id"] == "switch.porch":
                s["state"] = "off"
        self.assertNotIn("Back porch", names(home.summarize(doc, lights={"switch.porch": ""})["lights"]))

    def test_blocks(self):
        groups = home.summarize(states(), blocks={"switch.block_internet_kids_tvs": "Kids TVs internet",
                                                  "switch.block_youtube_kids_tvs": "Kids TVs YouTube",
                                                  "switch.gone": "Never there"})
        self.assertEqual(groups["blocks"], [("Kids TVs internet", "Allowed", "ok"),
                                            ("Kids TVs YouTube", "Blocked", "bad")])
        doc = states()
        for s in doc:
            if s["entity_id"] == "switch.block_internet_kids_tvs":
                s["state"] = "unavailable"
        unnamed = home.summarize(doc, blocks={"switch.block_internet_kids_tvs": ""})["blocks"]
        self.assertEqual(unnamed, [("Firewalla block internet for Kids-TVs", "Offline", "faint")])

    def test_hide_beats_a_name(self):
        groups = home.summarize(states(), hide=["switch.porch"], lights={"switch.porch": "Back porch"})
        self.assertNotIn("Back porch", names(groups["lights"]))

    def test_no_weather_entity_no_weather_in_the_header(self):
        doc = [s for s in states() if not s["entity_id"].startswith("weather.")]
        self.assertEqual(home.summarize(doc)["weather"], "")

    def test_hide(self):
        groups = home.summarize(states(), hide=["person.sam", "lock.back_door"])
        self.assertNotIn("Sam", names(groups["people"]))
        self.assertEqual(names(groups["locks"]), ["Front door lock"])

    def test_a_wet_sensor_and_a_triggered_alarm(self):
        doc = states()
        for s in doc:
            if s["entity_id"] == "binary_sensor.washer_leak":
                s["state"] = "on"
            if s["entity_id"] == "alarm_control_panel.house":
                s["state"] = "triggered"
        groups = home.summarize(doc)
        self.assertIn(("Washer leak", "Wet", "bad"), groups["water"])
        self.assertIn(("House alarm", "Triggered", "bad"), groups["alarm"])
        page = home.render_home(groups, Clock()(), TZ)
        self.assertIn('<span class="bad">Alarm triggered</span> · <span class="bad">1 wet</span>', page)


class Render(unittest.TestCase):

    def render(self, groups=None):
        return home.render_home(groups or home.summarize(states()), Clock()(), TZ)

    def test_contract(self):
        page = self.render()
        self.assertNotRegex(page, r"(?i)<script|<link\b|\bsrc\s*=")
        self.assertIn("width: 1920px; height: 1080px", page)
        self.assertIn('<meta name="brasenia-canvas" content="1920x1080">', page)
        self.assertNotIn("zoom", page)
        self.assertIn("Home Assistant · as of 8:40 PM", page)

    def test_header_summary(self):
        self.assertIn('<div class="summary">Wednesday, Oct 28 · 44° partly cloudy · 2 open · 1 of 3 home</div>',
                      self.render())

    def test_every_entity_is_on_the_page(self):
        page = self.render()
        for name in ("Cameras", "Alex", "Robin", "Back door lock", "Downstairs", "Attic hatch",
                     "Hall motion", "Kitchen", "Morning Edition", "Basement TV", "YouTube"):
            self.assertIn(name, page)
        for absent in ("Kiosk", "Living room shade", "Outdoor temperature", "Dining room",
                       "Bedroom", "Kitchen pendants", "Family lamp", "porch", "Coffee maker", "Kids-TVs",
                       "Blocks"):
            self.assertNotIn(absent, page)

    def test_quiet_entries_collapse_into_a_count(self):
        page = self.render()
        for row in ("5 closed", "1 locked", "All 2 dry", "1 clear"):
            self.assertIn(">%s<" % row, page)
        for name in ("Basement door", "Front door lock", "Washer leak", "Family room motion"):
            self.assertNotIn(name, page)
        self.assertIn('<span class="preset">eco</span>', page)

    def test_a_wet_sensor_keeps_its_row_beside_the_dry_count(self):
        doc = states()
        for s in doc:
            if s["entity_id"] == "binary_sensor.washer_leak":
                s["state"] = "on"
        page = self.render(home.summarize(doc))
        self.assertIn(">Washer leak<", page)
        self.assertIn(">1 dry<", page)

    def test_a_long_list_ends_in_more_and_leaves_the_others_whole(self):
        groups = home.summarize(states())
        groups["openings"] = [("Door %02d" % i, "Open", "warn") for i in range(30)]
        groups["locks"] = [("Lock %02d" % i, "Unlocked", "") for i in range(30)]
        page = self.render(groups)
        self.assertRegex(page, r'<div class="row more">\+\d+ more</div>')
        self.assertNotIn("Door 29", page)
        # column a's 514 px is shared evenly once the small cards are whole: Alarm (128 px) and
        # Water (90 px) stay whole, People and Locks split the rest, and the room their cuts
        # leave shows People whole (its "+2 more" row freed) rather than a second lock
        for name in ("Cameras", "House alarm", "All 2 dry", "Alex", "Robin", "Sam", "Lock 00"):
            self.assertIn(name, page)
        self.assertEqual(len(re.findall(r">Lock \d\d<", page)), 1)
        self.assertIn('<div class="row more">+29 more</div>', page)

    def test_the_blocks_card(self):
        groups = home.summarize(states(), blocks={"switch.block_internet_kids_tvs": "Kids TVs internet",
                                                  "switch.block_youtube_kids_tvs": "Kids TVs YouTube"})
        page = self.render(groups)
        self.assertIn("<h2>Blocks</h2>", page)
        self.assertIn('<span class="name">Kids TVs YouTube</span><span class="state bad">Blocked</span>', page)
        self.assertIn('<span class="name">Kids TVs internet</span><span class="state ok">Allowed</span>', page)

    def test_a_cut_list_fits_its_more_row_at_one_line_high(self):
        three = [{"name": n} for n in "abc"]
        # two two-line rows (128) and the one-line "+1 more" (38) fit 166, where a
        # two-line-high "+N more" would have left room for one
        self.assertEqual(home._fit(three, 166), (three[:2], 1))
        self.assertEqual(home._fit(three, 192), (three, 0))
        self.assertEqual(home._fit(three[:1], 10), (three[:1], 0))
        # an off TV is one line: two two-line rows and two one-line rows fit 204
        mixed = three[:2] + [("TV 1", "Off", "muted"), ("TV 2", "Off", "muted")]
        self.assertEqual(home._fit(mixed, 204), (mixed, 0))
        self.assertEqual(home._fit(mixed, 203), (mixed[:2], 2))     # 38 + 128 + 38 > 203

    def test_idle_tvs_share_a_row_and_a_column_spends_its_leftover(self):
        doc = [s for s in states() if s["entity_id"] != "climate.garage_heater"]
        for s in doc:   # the house on 2026-12-17: both TVs off, two speakers paused, three thermostats
            if s["entity_id"] in ("media_player.basement_tv", "media_player.upstairs_tv"):
                s["state"] = "off"
            if s["entity_id"] == "media_player.kitchen":
                s["state"] = "paused"
        doc.append({"entity_id": "climate.heater", "state": "heat",
                    "attributes": {"friendly_name": "Basement heater", "current_temperature": 60}})
        groups = home.summarize(doc, blocks={"switch.block_internet_kids_tvs": "", "switch.block_youtube_kids_tvs": ""})
        self.assertEqual(groups["playing"][-1], ("Basement TV, Upstairs TV", "Off", "muted"))
        page = self.render(groups)
        # the even split gave Now playing one row and "+2 more"; the leftover shows it whole,
        # and Climate, which would need more of it, keeps one thermostat and "+2 more"
        self.assertIn(">Basement TV, Upstairs TV<", page)
        self.assertIn(">Morning Edition · NPR<", page)
        self.assertEqual(re.findall(r'class="row more">([^<]*)<', page), ["+2 more"])

    def test_a_column_never_overflows(self):
        lists = [[{"name": "c%d" % i} for i in range(5)], [("r%d" % i, "", "") for i in range(9)],
                 [{"name": "p%d" % i} for i in range(3)] + [("TVs", "Off", "muted")]]
        cards = [("t%d" % i, e) for i, e in enumerate(lists)]
        room = home.COLUMN_H - 2 * home.GAP - 3 * home.CARD_CHROME
        keeps = home._spend(cards, [1, 1, 1], room)
        self.assertLessEqual(sum(home._rows_h(e, k) for e, k in zip(lists, keeps)), room)
        self.assertTrue(all(k >= 1 for k in keeps))

    def test_leftover_that_exactly_frees_the_more_row_shows_the_whole_list(self):
        rows = [("r%d" % i, "", "") for i in range(3)]
        # floored at one row and "+2 more" (76), with 38 to spare: all three take 114
        self.assertEqual(home._spend([("t", rows)], [1], 114), [3])

    def test_an_empty_house(self):
        page = home.render_home(home.summarize([]), Clock()(), TZ)
        self.assertIn("Home Assistant lists nothing for this pane yet.", page)


if __name__ == "__main__":
    unittest.main()
