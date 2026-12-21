#!/usr/bin/env python3
"""tools/coffee-add.py: notes written as on the phone are read into their
venue, date, drink, bean, score and description; an entry goes after its
venue's last entry and a new venue after the last venue, every other byte
of the record kept; a record that would not read back as the old one plus
the entry, or that the record's checks refuse, is left as it was; and a
run with its answers given adds what it was told to and nothing else.

Run with: ``make test`` (or ``python3 -m unittest tests.test_coffee_add``).
"""

from __future__ import annotations

import datetime
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import yaml

from tests._helpers import load_tool

tool = load_tool("coffee-add.py", site=True)

TODAY = datetime.date(2026, 12, 21)

RECORD = """\
# The record. This comment stays.

venues:
  - id: mazelab-prague
    kind: cafe
    name: mazelab
    city: Prague
    country: Czech Republic
    coords: [50.0873, 14.4213]
    entries:
      - date: 2026-08-14
        drink: Cappuccino
        bean: Kokose
        score: 5
        desc: >-
          Maddening.

  # A comment between venues.
  - id: kava-brno
    kind: cafe
    name: Kava
    city: Brno
    country: Czech Republic
    entries:
      - date: 2026-08-20
        drink: Cappuccino
        score: 4

duels: []
"""


def entry(**more):
    return {"date": datetime.date(2026, 9, 1), "drink": "Mocha", "bean": "",
            "score": 4.25, "desc": "", **more}


class Notes(unittest.TestCase):
    def test_a_note_on_one_line_is_read_into_its_parts(self):
        [note] = tool.notes("VENUE: mazelab, Prague, Czech Republic. COFFEE: Cappuccino, Kokose. "
                            "SCORE: 5/5. DESC: Warm: earthy. THIS IS COFFEE.")
        self.assertEqual(tool.split_venue(note["VENUE"]), ("mazelab", "Prague", "Czech Republic"))
        self.assertEqual(tool.split_coffee(note["COFFEE"]), ("Cappuccino", "Kokose"))
        self.assertEqual(tool.parse_score(note["SCORE"]), 5)
        self.assertEqual(note["DESC"], "Warm: earthy. THIS IS COFFEE.")

    def test_notes_are_split_at_a_blank_line_or_a_label_that_comes_again(self):
        found = tool.notes("DATE: 8/14/2026\nVENUE: A, X, Y. SCORE: 4\n\n"
                           "DATE: 8/15/2026\nVENUE: B, X, Y. SCORE: 3\n"
                           "VENUE: C, X, Y. SCORE: 2")
        self.assertEqual([n["VENUE"] for n in found], ["A, X, Y.", "B, X, Y.", "C, X, Y."])
        self.assertEqual([n.get("DATE") for n in found], ["8/14/2026", "8/15/2026", None])

    def test_a_description_keeps_its_paragraphs(self):
        [note] = tool.notes("VENUE: A, X, Y\nDESC: One.\n\nTwo.")
        self.assertEqual(note["DESC"], "One.\n\nTwo.")

    def test_a_name_may_hold_a_comma(self):
        self.assertEqual(tool.split_venue("Coffee, Tea & Me, Prague, Czech Republic."),
                         ("Coffee, Tea & Me", "Prague", "Czech Republic"))

    def test_scores_are_quarter_points_out_of_five(self):
        for text, want in [("5/5", 5), ("4.25", 4.25), ("4¼", 4.25), ("3¾ /5", 3.75),
                           ("4.5 out of 5.", 4.5), ("0", 0)]:
            self.assertEqual(tool.parse_score(text), want, text)
        for text in ("4.1", "6", "-1", "great", ""):
            self.assertIsNone(tool.parse_score(text), text)

    def test_dates_are_read_as_the_phone_writes_them(self):
        d = datetime.date(2026, 8, 14)
        for text in ("2026-08-14", "8/14/2026", "14/8/2026", "14.8.2026", "August 14, 2026",
                     "Aug 14 2026", "14 August 2026", "8/14/26"):
            self.assertEqual(tool.parse_day(text, TODAY), d, text)
        self.assertEqual(tool.parse_day("yesterday", TODAY), datetime.date(2026, 12, 20))
        for text in ("2026-02-30", "13/13/2026", "soon"):
            self.assertIsNone(tool.parse_day(text, TODAY), text)

    def test_coordinates_come_from_numbers_or_a_map_link(self):
        self.assertEqual(tool.parse_coords("50.0873, 14.4213"), [50.0873, 14.4213])
        self.assertEqual(tool.parse_coords("[-33.86 151.2]"), [-33.86, 151.2])
        self.assertEqual(tool.parse_coords("https://maps.example/place/x/@50.0873,14.4213,17z"),
                         [50.0873, 14.4213])
        self.assertIsNone(tool.parse_coords("91, 0"))
        self.assertIsNone(tool.parse_coords("Prague"))


class Inserting(unittest.TestCase):
    def test_an_entry_goes_after_its_venues_last_entry_and_nothing_else_changes(self):
        after = tool.insert(RECORD, "mazelab-prague", None, entry())
        self.assertEqual(after.replace(
            "      - date: 2026-09-01\n        drink: Mocha\n        score: 4.25\n", ""), RECORD)
        self.assertLess(after.index("2026-09-01"), after.index("# A comment between venues."))
        self.assertEqual(yaml.safe_load(after)["venues"][0]["entries"][-1]["score"], 4.25)

    def test_a_new_venue_goes_after_the_last(self):
        new = {"id": "new-place-oslo", "kind": "cafe", "name": "Yes", "city": "Oslo",
               "country": "Norway", "coords": [59.9, 10.7]}
        after = tool.insert(RECORD, "new-place-oslo", new, entry(desc="Long. " * 30))
        self.assertTrue(after.startswith(RECORD[:RECORD.index("\nduels:")]))
        self.assertTrue(after.endswith("\nduels: []\n"))
        venue = yaml.safe_load(after)["venues"][-1]
        self.assertEqual(venue["name"], "Yes")   # quoted, or it would read as true
        self.assertEqual(venue["entries"][0]["desc"], " ".join(["Long."] * 30))

    def test_the_first_venue_replaces_an_empty_list(self):
        for empty in ("venues: []\n", "venues:\n"):
            text = "# Header.\n" + empty + "duels: []\n"
            new = {"id": "a-x", "kind": "cafe", "name": "A", "city": "X", "country": "Y", "coords": None}
            after = yaml.safe_load(tool.insert(text, "a-x", new, entry()))
            self.assertEqual([v["id"] for v in after["venues"]], ["a-x"], empty)
            self.assertEqual(after["duels"], [])


class Adding(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "coffee.yaml"
        self.path.write_text(RECORD, encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def run_tool(self, notes: str, answers: list[str], *more: str) -> str:
        source = Path(self.dir.name) / "notes.txt"
        source.write_text(notes, encoding="utf-8")
        out = io.StringIO()
        asker = tool.Asker(io.StringIO("".join(a + "\n" for a in answers)))
        original = tool.Asker
        tool.Asker = lambda stream=None: asker
        try:
            with redirect_stdout(out):
                code = tool.main([str(source), "--data", str(self.path), "--today", TODAY.isoformat(), *more])
        finally:
            tool.Asker = original
        self.assertEqual(code, 0, out.getvalue())
        return out.getvalue()

    def test_a_note_for_a_known_venue_is_added_to_it(self):
        out = self.run_tool("DATE: 9/1/2026\nVENUE: Kava, Brno, Czech Republic.\n"
                            "COFFEE: Mocha. SCORE: 3.5. DESC: Sweet.", ["a"])
        self.assertIn("Would rank Mochas: 1 of 1", out)
        kava = yaml.safe_load(self.path.read_text())["venues"][1]
        self.assertEqual(kava["entries"][-1], {"date": datetime.date(2026, 9, 1), "drink": "Mocha",
                                               "score": 3.5, "desc": "Sweet."})
        self.assertIn("# A comment between venues.", self.path.read_text())

    def test_a_new_venue_is_asked_for_and_added(self):
        self.run_tool("DATE: 2026-09-02\nVENUE: Tim Wendelboe, Oslo, Norway. COFFEE: Cappuccino. "
                      "SCORE: 4¾. DESC: Bright.", ["", "", "@59.9225,10.7560", "a"])
        venue = yaml.safe_load(self.path.read_text())["venues"][-1]
        self.assertEqual((venue["id"], venue["kind"], venue["coords"]),
                         ("tim-wendelboe-oslo", "cafe", [59.9225, 10.756]))
        self.assertEqual(venue["entries"][0]["score"], 4.75)

    def test_a_roasters_coffee_is_its_bean(self):
        self.run_tool("DATE: 2026-09-03\nVENUE: Onyx, Rogers, United States. COFFEE: Geometry. "
                      "SCORE: 4. DESC: Round.", ["roaster", "", "", "a"])
        venue = yaml.safe_load(self.path.read_text())["venues"][-1]
        self.assertEqual(venue["entries"][0], {"date": datetime.date(2026, 9, 3), "bean": "Geometry",
                                               "score": 4, "desc": "Round."})

    def test_what_is_skipped_or_only_shown_is_not_written(self):
        note = "DATE: 9/1/2026\nVENUE: Kava, Brno, Czech Republic. COFFEE: Mocha. SCORE: 3. DESC: x."
        self.run_tool(note, ["s"])
        self.run_tool(note, [], "--dry-run")
        self.assertEqual(self.path.read_text(), RECORD)

    def test_an_entry_the_record_refuses_is_not_written(self):
        # A second id for a venue already there is refused by the record's checks.
        note = "DATE: 9/1/2026\nVENUE: Kava2, Brno, Czech Republic. COFFEE: Mocha. SCORE: 3. DESC: x."
        out = self.run_tool(note, ["n", "", "kava-brno", "ok-brno", "", "a"])
        self.assertIn("not one in use", out)
        self.assertEqual(len(yaml.safe_load(self.path.read_text())["venues"]), 3)
        bad = RECORD.replace("score: 4\n", "score: 4.1\n")
        self.path.write_text(bad)
        with self.assertRaises(tool.Refused):
            tool.add(self.path, "kava-brno", None, entry())
        self.assertEqual(self.path.read_text(), bad)


if __name__ == "__main__":
    unittest.main()
