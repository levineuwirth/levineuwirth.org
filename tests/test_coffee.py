#!/usr/bin/env python3
"""tools/coffee.py: the registers rank each drink a café poured but a mocha,
each venue's first mocha and each bag, with joint ranks for equal scores; a blind trial
is upheld, overturned or a tie broken by the sighted scores of its two
sides; a record with a mistake in it is refused with where the mistake is;
pages are written only when they change, a page whose venue is gone is
removed, and a page the tool did not make is left alone; and
data/coffee.yaml itself is sound.

Run with: ``make test`` (or ``python3 -m unittest tests.test_coffee``).
"""

from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from tests._helpers import SITE_ROOT, load_tool

tool = load_tool("coffee.py", site=True)


def cafe(vid, *entries, coords=(50.0, 14.0), kind="cafe"):
    return {"id": vid, "kind": kind, "name": vid.replace("-", " ").title(),
            "city": "Prague", "country": "Czech Republic",
            "coords": list(coords) if coords else None, "entries": list(entries)}


def drink(name, score, date="2026-08-14", **more):
    return {"date": date, "drink": name, "score": score, **more}


def bag(bean, score, date="2026-10-01"):
    return {"date": date, "bean": bean, "score": score}


def record(venues, duels=()):
    data = {"venues": venues, "duels": list(duels)}
    for v in data["venues"]:
        if v["coords"] is None:
            del v["coords"]
    return tool.check(data)


class Registers(unittest.TestCase):
    def test_every_drink_but_a_mocha_ranks_in_the_cafes(self):
        r = record([cafe("alpha", drink("Cappuccino", 4), drink("Cappuccino", 2, "2026-09-01"),
                         drink("Cappuccino", 3, bean="House")),
                    cafe("beta", drink("Flat white", 5), drink("Cappuccino", 3.5), drink("Mocha", 1)),
                    cafe("gamma", drink("Flat white", 1), drink("Drip", 2))])
        self.assertEqual([(u["key"], u["score"]) for u in r["units"]["cafe"].values()],
                         [("beta/flat white/", 5), ("alpha", 4), ("beta", 3.5), ("alpha/cappuccino/house", 3),
                          ("gamma/drip/", 2), ("gamma", 1)])

    def test_mochas_are_their_own_register(self):
        r = record([cafe("alpha", drink("Cappuccino", 4), drink("Mocha", 4.5)),
                    cafe("beta", drink("Cappuccino", 5))])
        self.assertEqual(list(r["units"]["mocha"]), ["alpha"])
        self.assertEqual(r["units"]["mocha"]["alpha"]["score"], 4.5)

    def test_equal_scores_share_a_rank(self):
        r = record([cafe("a", drink("Cappuccino", 5)), cafe("b", drink("Cappuccino", 4.75)),
                    cafe("c", drink("Cappuccino", 4.75)), cafe("d", drink("Cappuccino", 4))])
        shown = [(u["key"], tool.show_rank(u)) for u in r["units"]["cafe"].values()]
        self.assertEqual(shown, [("a", "1"), ("b", "=2"), ("c", "=2"), ("d", "4")])

    def test_beans_rank_by_bag(self):
        r = record([cafe("roastery", bag("Kokose", 4.5), bag("Lambda", 5), kind="roaster")])
        self.assertEqual([u["name"] for u in r["units"]["bean"].values()], ["Lambda", "Kokose"])

    def test_scores_show_in_quarters(self):
        self.assertEqual([tool.show_score(s) for s in (5, 4.75, 4.5, 4.25, 0.25, 0)],
                         ["5", "4¾", "4½", "4¼", "¼", "0"])


class HorsConcours(unittest.TestCase):
    def test_a_transcendent_score_stands_above_the_ranks_without_moving_them(self):
        units = record([cafe("thayer", drink("Cappuccino", "transcendent")),
                        cafe("alpha", drink("Cappuccino", 5)),
                        cafe("beta", drink("Cappuccino", 5)),
                        cafe("gamma", drink("Cappuccino", 4))])["units"]["cafe"]
        self.assertEqual(list(units), ["thayer", "alpha", "beta", "gamma"])
        self.assertEqual([tool.show_rank(u) for u in units.values()], ["—", "=1", "=1", "3"])
        self.assertEqual({u["of"] for u in units.values()}, {3})

    def test_it_is_not_tried_blind(self):
        with self.assertRaises(tool.RecordError) as caught:
            record([cafe("thayer", drink("Cappuccino", "Transcendental")), cafe("alpha", drink("Cappuccino", 5))],
                   [{"date": "2026-08-20", "register": "cafe", "a": "alpha", "b": "thayer", "winner": "a"}])
        self.assertIn("duels[1].b: hors concours", str(caught.exception))

    def test_closed_says_when_in_its_own_terms(self):
        for value, want in [("2025-09", "Closed September 2025"), ("2025-09-03", "Closed September 3, 2025"),
                            (2025, "Closed 2025"), (True, "Closed")]:
            v = cafe("thayer", drink("Cappuccino", 4))
            v["closed"] = value
            self.assertEqual(record([v])["venues"]["thayer"]["closed"], want, value)
        v = cafe("thayer", drink("Cappuccino", 4))
        v["closed"] = "fall 2025"
        with self.assertRaises(tool.RecordError):
            record([v])


class Trials(unittest.TestCase):
    def venues(self):
        return [cafe("high", drink("Cappuccino", 5)), cafe("low", drink("Cappuccino", 4)),
                cafe("even", drink("Cappuccino", 4))]

    def verdict(self, a, b, winner):
        r = record(self.venues(), [{"date": "2026-08-20", "register": "cafe",
                                    "a": a, "b": b, "winner": winner}])
        return r["duels"][0]["verdict"]

    def test_verdicts(self):
        self.assertEqual(self.verdict("high", "low", "a"), "upheld")
        self.assertEqual(self.verdict("low", "high", "b"), "upheld")
        self.assertEqual(self.verdict("high", "low", "b"), "overturned")
        self.assertEqual(self.verdict("low", "even", "a"), "tie")

    def test_tally_counts_only_unequal_trials(self):
        r = record(self.venues(), [
            {"date": "2026-08-20", "register": "cafe", "a": "high", "b": "low", "winner": "a"},
            {"date": "2026-08-21", "register": "cafe", "a": "high", "b": "low", "winner": "b"},
            {"date": "2026-08-22", "register": "cafe", "a": "low", "b": "even", "winner": "b"}])
        told = tool.tally(r["duels"])
        self.assertIn("Of 2 blind trials", told)
        self.assertIn("upheld in 1 and overturned in 1", told)
        self.assertIn("1 more trial broke a tie", told)
        self.assertEqual(tool.tally([]), "No blind trial has yet been held.")

    def test_a_bean_is_named_by_roaster_and_name(self):
        r = record([cafe("roastery", bag("Kokose", 4.5), bag("Lambda", 5), kind="roaster")],
                   [{"date": "2026-11-05", "register": "bean", "a": "roastery/kokose",
                     "b": "roastery/Lambda", "winner": "a"}])
        self.assertEqual(r["duels"][0]["verdict"], "overturned")


class Refusals(unittest.TestCase):
    def refused(self, venues, duels=(), match=""):
        with self.assertRaises(tool.RecordError) as caught:
            record(venues, duels)
        self.assertIn(match, str(caught.exception))

    def test_scores_are_quarter_points_out_of_five(self):
        self.refused([cafe("a", drink("Cappuccino", 4.1))], match="quarter points")
        self.refused([cafe("a", drink("Cappuccino", 6))], match="quarter points")
        self.refused([cafe("a", drink("Cappuccino", "five"))], match="not a score")

    def test_ids_are_unique_and_plain(self):
        self.refused([cafe("a", drink("Cappuccino", 4)), cafe("a", drink("Cappuccino", 4))],
                     match="id taken")
        self.refused([cafe("Bad Id", drink("Cappuccino", 4))], match="lowercase")
        self.refused([cafe("trials", drink("Cappuccino", 4))], match="id taken")

    def test_unknown_keys_are_named(self):
        v = cafe("a", drink("Cappuccino", 4, rating=3))
        self.refused([v], match="unknown key(s) rating")

    def test_dates_and_coords(self):
        self.refused([cafe("a", drink("Cappuccino", 4, date="14 Aug"))], match="not a date")
        self.refused([cafe("a", drink("Cappuccino", 4), coords=(95, 0))], match="coords")

    def test_passim_is_an_entrys_date_but_not_a_trials(self):
        venues = [cafe("a", drink("Cappuccino", 4, date="passim")), cafe("b", drink("Cappuccino", 3))]
        self.assertEqual(record(venues)["venues"]["a"]["entries"][0]["date"], tool.PASSIM)
        self.refused(venues, [{"date": "passim", "register": "cafe", "a": "a", "b": "b",
                               "winner": "a"}], match="not a date")
        self.refused([cafe("a", drink("Cappuccino", 4, date="often"))], match="or passim")

    def test_a_trial_names_what_is_in_its_register(self):
        venues = [cafe("a", drink("Cappuccino", 4)), cafe("b", drink("Mocha", 4))]
        self.refused(venues, [{"date": "2026-08-20", "register": "cafe", "a": "a", "b": "b",
                               "winner": "a"}], match="duels[1].b")
        self.refused(venues, [{"date": "2026-08-20", "register": "cafe", "a": "a", "b": "a",
                               "winner": "a"}], match="the same")


class Writing(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp))
        for name, value in (("PAGES", self.tmp / "content" / "coffee"),
                            ("PINS", self.tmp / "static" / "coffee" / "map.json"),
                            ("PROSE", self.tmp / "data" / "coffee")):
            patcher = mock.patch.object(tool, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.data = self.tmp / "coffee.yaml"

    def write(self, venues, duels=()):
        import yaml
        self.data.write_text(yaml.safe_dump({"venues": venues, "duels": list(duels)}))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tool.main(["write", "--data", str(self.data)])
        return code, out.getvalue(), err.getvalue()

    def test_pages_and_pins(self):
        code, _, _ = self.write([cafe("alpha", drink("Cappuccino", 5)),
                                 cafe("beta", drink("Cappuccino", 4), coords=None)])
        self.assertEqual(code, 0)
        pages = sorted(p.name for p in tool.PAGES.iterdir())
        self.assertEqual(pages, ["alpha.md", "beta.md", "index.md", "trials.md"])
        for page in tool.PAGES.iterdir():
            head = page.read_text().split("---")[1]
            self.assertIn("portal: true", head, page.name)
            for flag in ("noindex", "search-exclude"):
                self.assertNotIn(flag, head, page.name)
            # The compendium is on the New page; its venues are not.
            self.assertEqual("new-kind: Investigation" in head, page.name == "index.md", page.name)
        pins = json.loads(tool.PINS.read_text())
        self.assertEqual([p["url"] for p in pins], ["/coffee/alpha.html"])

    def test_a_cafes_entry_names_its_drink_and_bean(self):
        self.write([cafe("alpha", drink("Flat White", 5, bean="Kokose"))])
        self.assertIn('<div class="coffee-under">Flat White (Kokose)\u00a0· Prague', (tool.PAGES / "index.md").read_text())
        self.assertIn('<span class="coffee-name">Flat White (Kokose)</span>', (tool.PAGES / "alpha.md").read_text())

    def test_a_line_break_in_a_description_is_a_paragraph(self):
        folded = tool.yaml.safe_load("desc: >-\n  One line\n  wrapped.\n\n  Another.\n")["desc"]
        self.write([cafe("alpha", drink("Cappuccino", 5, desc=folded))])
        self.assertIn("One line wrapped.\n\nAnother.\n:::", (tool.PAGES / "alpha.md").read_text())

    def test_a_register_gives_the_opening_of_a_description(self):
        self.assertEqual(tool.opening("Short. And sweet."), ("Short. And sweet.", False))
        self.assertEqual(tool.opening('Is it "Iced?" ' + "x" * 150 + "."), ('Is it "Iced?"', True))
        self.assertEqual(tool.opening("y" * 200 + ". No."), ("y" * 200 + ".", True))
        self.assertEqual(tool.opening("One\nTwo."), ("One\\\nTwo.", False))
        self.write([cafe("alpha", drink("Cappuccino", 5, desc="One *two*.\n" + "z" * 200))])
        self.assertIn("::: {.coffee-said}\nOne *two*.\u00a0\u2026\n:::", (tool.PAGES / "index.md").read_text())

    def test_a_register_opens_the_descriptions_of_the_best_only(self):
        self.write([cafe("alpha", drink("Cappuccino", 4, desc="Fine.")),
                    cafe("beta", drink("Cappuccino", 3.75, desc="Middling."))])
        index = (tool.PAGES / "index.md").read_text()
        self.assertIn("Fine.", index)
        self.assertNotIn("Middling.", index)
        self.assertIn("Middling.", (tool.PAGES / "beta.md").read_text())

    def test_a_us_city_is_given_without_its_country(self):
        here = cafe("alpha", drink("Cappuccino", 5))
        here.update(city="Providence, Rhode Island", country="United States")
        self.write([here, cafe("beta", drink("Cappuccino", 4))])
        index = (tool.PAGES / "index.md").read_text()
        self.assertIn('<div class="coffee-under">Cappuccino\u00a0· Providence, Rhode Island\u00a0· ', index)
        self.assertIn('<div class="coffee-under">Cappuccino\u00a0· Prague, Czech Republic\u00a0· ', index)

    def test_a_pin_gives_the_cappuccino_else_the_first_drink_else_the_mocha(self):
        self.write([cafe("alpha", drink("Mocha", 3), drink("Cappuccino", 4)),
                    cafe("beta", drink("Drip", 5), drink("Mocha", 2.5)),
                    cafe("gamma", drink("Mocha", 5))])
        self.assertEqual([p["meta"] for p in json.loads(tool.PINS.read_text())],
                         ["Cappuccino: 4 of 5", "Drip: 5 of 5", "Mocha: 5 of 5"])

    def test_a_venue_has_a_map_and_its_website_on_its_page(self):
        there = cafe("alpha", drink("Cappuccino", 5))
        there["website"] = "https://example.com/?a=1&b=2"
        rough = cafe("gamma", drink("Cappuccino", 3))
        rough["approximate"] = True
        self.write([there, cafe("beta", drink("Cappuccino", 4), coords=None), rough])
        alpha, beta, gamma = ((tool.PAGES / f"{n}.md").read_text() for n in ("alpha", "beta", "gamma"))
        self.assertIn("place-map: true", alpha)
        self.assertIn('data-place-map-only="/coffee/alpha.html" data-place-map-zoom="16"', alpha)
        self.assertIn('?mlat=50.0&amp;mlon=14.0#map=16/50.0/14.0">', alpha)
        self.assertIn('<a href="https://example.com/?a=1&amp;b=2">Website</a>', alpha)
        self.assertNotIn("place-map", beta)
        self.assertNotIn("Website", beta)
        self.assertIn('data-place-map-zoom="12"', gamma)
        self.assertIn("The city center", gamma)
        there["website"] = "example.com"
        code, _, err = self.write([there])
        self.assertNotEqual(code, 0)
        self.assertIn("venue alpha.website", err)

    def test_equal_scores_stand_under_one_numeral(self):
        self.write([cafe("alpha", drink("Cappuccino", 5)), cafe("beta", drink("Cappuccino", 4)),
                    cafe("gamma", drink("Cappuccino", 4)), cafe("delta", drink("Cappuccino", 3))])
        index = (tool.PAGES / "index.md").read_text()
        self.assertEqual(re.findall(r'coffee-numeral" aria-hidden="true">(\w+)<', index), ["I", "II", "IV"])
        joint = index.split("Joint rank 2</span>")[1].split("</li>")[0]
        self.assertIn(">Beta</a>", joint)
        self.assertIn(">Gamma</a>", joint)
        self.assertEqual([tool.roman(n) for n in (4, 9, 14, 40, 99)], ["IV", "IX", "XIV", "XL", "XCIX"])

    def test_names_are_escaped_in_the_registers(self):
        odd = cafe("alpha", drink("Cappuccino", 5))
        odd["name"] = "Joe's <b> & Co"
        self.write([odd])
        self.assertIn(">Joe\u2019s &lt;b&gt; &amp; Co</a>", (tool.PAGES / "index.md").read_text())

    def test_passim_is_printed_in_italics_with_its_meaning(self):
        self.write([cafe("alpha", drink("Cappuccino", 5, date="passim"), drink("Mocha", 4, date="passim"))])
        index = (tool.PAGES / "index.md").read_text()
        venue = (tool.PAGES / "alpha.md").read_text()
        self.assertIn('· <i class="coffee-passim" title="Visited too often to date" lang="la">passim</i></div>', index)
        self.assertEqual(venue.count('lang="la">passim</i>'), 2)

    def test_a_venues_page_gives_each_entry_its_score_and_standing(self):
        self.write([cafe("alpha", drink("Cappuccino", 4.5, bean="Kokose"), drink("Mocha", 3), drink("Mocha", 2)),
                    cafe("beta", drink("Cappuccino", 4.5)),
                    cafe("roastery", bag("Kokose", 4), kind="roaster")])
        page = (tool.PAGES / "alpha.md").read_text()
        self.assertIn('Cappuccino (<a href="/coffee/roastery.html">Kokose</a>)</span>', page)
        self.assertIn('<span class="visually-hidden">, scored </span>4½</span></h2>', page)
        self.assertIn('joint 1st of 2 in <a href="/coffee/#cafe">Cafés</a>', page)
        self.assertEqual(page.count('<a href="/coffee/#mocha">'), 1)   # the first mocha's only
        self.assertIn("3 entries", page)
        self.assertEqual([tool.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 112)],
                         ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "112th"])
        roastery = (tool.PAGES / "roastery.md").read_text()
        self.assertIn('<span class="coffee-name">Kokose</span>', roastery)
        self.assertIn('1st of 1 in <a href="/coffee/#bean">Beans</a>', roastery)

    def test_hors_concours_and_the_dagger_on_every_page(self):
        thayer = cafe("thayer-street", drink("Cappuccino", "transcendent", date="passim"))
        thayer["closed"] = "2025-09"
        self.write([thayer, cafe("alpha", drink("Cappuccino", 5))])
        index = (tool.PAGES / "index.md").read_text()
        tablet, ranks = index.split('<ol class="coffee-ranks">')
        self.assertIn('>Hors concours</div>', tablet)
        self.assertIn('<a href="/coffee/thayer-street.html">Thayer Street</a> '
                      '<span class="coffee-closed" title="Closed September 2025">†</span>', tablet)
        self.assertNotIn("Thayer", ranks)
        self.assertIn('aria-hidden="true">I</span>', ranks)
        self.assertIn('<a href="/coffee/alpha.html">Alpha</a>', ranks)
        page = (tool.PAGES / "thayer-street.md").read_text()
        self.assertIn('title: "Thayer Street †"', page)
        self.assertIn("1 entry\u00a0· Closed September 2025</div>", page)
        self.assertIn(">Hors concours</div>", page)
        self.assertIn("above the 1 ranked", page)
        pin = next(p for p in json.loads(tool.PINS.read_text()) if p["url"].endswith("thayer-street.html"))
        self.assertEqual((pin["title"], pin["meta"]), ("Thayer Street †", "Cappuccino: hors concours"))

    def test_unchanged_record_writes_nothing(self):
        venues = [cafe("alpha", drink("Cappuccino", 5))]
        self.write(venues)
        stamps = {p: p.stat().st_mtime_ns for p in tool.PAGES.iterdir()}
        code, out, _ = self.write(venues)
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(stamps, {p: p.stat().st_mtime_ns for p in tool.PAGES.iterdir()})

    def test_what_is_written_the_server_can_read(self):
        """The pins went out 0600, as mkstemp makes a file, and the server
        answered 403 for them (audit 2026-12-24, M-1)."""
        import os
        was = os.umask(0o022)
        self.addCleanup(os.umask, was)
        venues = [cafe("alpha", drink("Cappuccino", 5))]
        self.write(venues)
        written = [tool.PINS, *tool.PAGES.iterdir()]
        self.assertEqual({p.stat().st_mode & 0o777 for p in written}, {0o644})
        # One written before the fix is put right, and is newer for it, so
        # that the generator copies it again.
        tool.PINS.chmod(0o600)
        os.utime(tool.PINS, ns=(0, 0))
        code, out, _ = self.write(venues)
        self.assertEqual(code, 0)
        self.assertEqual(tool.PINS.stat().st_mode & 0o777, 0o644)
        self.assertGreater(tool.PINS.stat().st_mtime_ns, 0)
        self.assertEqual(self.write(venues)[:2], (0, ""))

    def test_gone_venue_is_removed_and_foreign_page_kept(self):
        self.write([cafe("alpha", drink("Cappuccino", 5)), cafe("beta", drink("Cappuccino", 4))])
        foreign = tool.PAGES / "notes.md"
        foreign.write_text("---\ntitle: Mine\n---\n\nNot the tool's.\n")
        self.write([cafe("alpha", drink("Cappuccino", 5))])
        self.assertFalse((tool.PAGES / "beta.md").exists())
        self.assertTrue(foreign.exists())

    def test_refused_record_writes_nothing(self):
        code, _, err = self.write([cafe("alpha", drink("Cappuccino", 4.1))])
        self.assertEqual(code, 1)
        self.assertIn("quarter points", err)
        self.assertFalse(tool.PAGES.exists())

    def test_preface_and_methods(self):
        tool.PROSE.mkdir(parents=True)
        (tool.PROSE / "preface.md").write_text("The preface.\n")
        (tool.PROSE / "methods.md").write_text("The methods.\n")
        self.write([cafe("alpha", drink("Cappuccino", 5))])
        self.assertIn("The preface.", (tool.PAGES / "index.md").read_text())
        self.assertIn("The methods.", (tool.PAGES / "methods.md").read_text())


class TheRecord(unittest.TestCase):
    def test_data_coffee_yaml_is_sound(self):
        tool.check(tool.load(SITE_ROOT / "data" / "coffee.yaml"))


if __name__ == "__main__":
    unittest.main()
