#!/usr/bin/env python3
"""Build the Coffee Compendium's pages from data/coffee.yaml.

  tools/coffee.py write      write the pages and the map's pins
  tools/coffee.py check      read and check the record, write nothing

The record's format is set out at the head of data/coffee.yaml. From it
`write` makes, under content/coffee/ (which Git ignores, for every file there
is made here):

  index.md       the compendium: the blind trials' tally, the map, and the
                 three registers, cafés, beans and mochas, ranked by score;
  <id>.md        a page per venue: its entries, its standing, its trials;
  trials.md      every blind trial and its verdict;
  methods.md     only when data/coffee/methods.md is there, which it holds.

and static/coffee/map.json, the venues with coordinates as the maps switch
draws them. A preface, when data/coffee/preface.md is there, opens the
compendium. Every page is kept out of search engines, the site's search
and its related links (`noindex`, `search-exclude`, `portal`).

A file is written only when what it should hold has changed, so a build
after a write that changed nothing rebuilds nothing; a page this tool made
whose venue is gone is removed. `make build` runs `write` first.

An entry at a venue visited too often to date may have `date: passim`
for its date, which the pages print as *passim*, the index's word for
"throughout". A blind trial is always dated.

A score may be `transcendent` (or transcendental), beyond the scale: the
pages give it as *hors concours*, and its venue is listed above the ranks
without a rank of its own, the ranks below as they would be without it.
It cannot be tried blind. A venue that has closed may say when, `closed:
2025-09` (a day, a month, a year, or true for when unknown); a dagger
follows its name wherever it is given, and its page says when.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
import re
import sys
import tempfile
from pathlib import Path

try:
    import yaml
except ModuleNotFoundError:
    # PyYAML is in the site's .venv, not always in the Python on PATH: run
    # again with the venv's, once, when called as a command.
    _venv = Path(__file__).resolve().parents[1] / ".venv" / "bin" / "python3"
    if __name__ == "__main__" and _venv.exists() and not os.environ.get("COFFEE_VENV"):
        os.environ["COFFEE_VENV"] = "1"
        os.execv(_venv, [str(_venv), str(Path(__file__).resolve()), *sys.argv[1:]])
    raise SystemExit(f"{Path(__file__).name}: needs PyYAML, which the site's .venv has (make venv)")

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "coffee.yaml"
PROSE = ROOT / "data" / "coffee"
PAGES = ROOT / "content" / "coffee"
PINS = ROOT / "static" / "coffee" / "map.json"
URL = "/coffee"

TITLE = "Coffee Compendium"
SUBTITLE = "Summa Coffeologiae"
# Every page this tool writes says so, and only such a page is ever removed.
MARK = "coffee-generated: true"

KINDS = ("cafe", "roaster")
REGISTERS = ("cafe", "bean", "mocha")
REGISTER_NAMES = {"cafe": "Cafés", "bean": "Beans", "mocha": "Mochas"}
VENUE_KEYS = {"id", "kind", "name", "city", "country", "coords", "approximate", "closed", "entries"}
ENTRY_KEYS = {"date", "drink", "bean", "score", "desc"}
DUEL_KEYS = {"date", "register", "a", "b", "winner", "notes"}
ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRACTIONS = {0: "", 0.25: "¼", 0.5: "½", 0.75: "¾"}


class RecordError(Exception):
    """What is wrong with the record, as the author would look for it."""


# ---------------------------------------------------------------------------
# Reading and checking the record
# ---------------------------------------------------------------------------

def load(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as err:
        raise RecordError(f"{path}: not YAML: {err}") from err
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise RecordError(f"{path}: expected venues: and duels:, found {type(data).__name__}")
    unknown = set(data) - {"venues", "duels"}
    if unknown:
        raise RecordError(f"{path}: unknown key(s) {', '.join(sorted(unknown))}")
    return {"venues": data.get("venues") or [], "duels": data.get("duels") or []}


def text(value: object, where: str, required: bool = True) -> str:
    if value is None or value == "":
        if required:
            raise RecordError(f"{where}: missing")
        return ""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise RecordError(f"{where}: expected text, found {value!r}")
    return str(value).strip()


PASSIM = "passim"
PASSIM_TITLE = "Visited too often to date"


def day(value: object, where: str, passim: bool = False) -> datetime.date | str:
    """A date of the calendar; with `passim`, also the word passim."""
    if passim and isinstance(value, str) and value.strip().casefold() == PASSIM:
        return PASSIM
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(text(value, where))
    except ValueError as err:
        raise RecordError(f"{where}: {value!r} is not a date (YYYY-MM-DD)"
                          + (" or passim" if passim else "")) from err


TRANSCENDENT = "transcendent"
TRANSCENDENT_TITLE = "Beyond the scale"


def transcendent(value: object) -> bool:
    return value == TRANSCENDENT


def score(value: object, where: str) -> float | str:
    """A score out of 5 in quarter points, or transcendent."""
    if isinstance(value, str) and value.strip().casefold() in (TRANSCENDENT, "transcendental"):
        return TRANSCENDENT
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RecordError(f"{where}: {value!r} is not a score (a number, or transcendent)")
    if not 0 <= value <= 5 or (value * 4) != int(value * 4):
        raise RecordError(f"{where}: {value!r} is not a score out of 5 in quarter points")
    return float(value)


def closing(value: object, where: str) -> str | None:
    """When a venue closed, as the pages say it: None if it has not."""
    if value is None or value is False:
        return None
    if value is True:
        return "Closed"
    if isinstance(value, str):
        with contextlib.suppress(ValueError):
            value = datetime.date.fromisoformat(value.strip())
    if isinstance(value, datetime.date):
        return f"Closed {value:%B} {value.day}, {value.year}"
    if isinstance(value, int) and not isinstance(value, bool) and 1000 <= value <= 9999:
        return f"Closed {value}"
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(value).strip())
    if m and 1 <= int(m.group(2)) <= 12:
        return f"Closed {datetime.date(int(m.group(1)), int(m.group(2)), 1):%B} {m.group(1)}"
    raise RecordError(f"{where}: a day (YYYY-MM-DD), a month (YYYY-MM), a year, or true")


def check(data: dict) -> dict:
    """The record, checked, as the pages are made from it: venues keyed by
    id, each entry with its date and score parsed, and the duels' sides
    resolved to the units they compare."""
    if not isinstance(data["venues"], list):
        raise RecordError("venues: expected a list")
    venues: dict[str, dict] = {}
    for i, raw in enumerate(data["venues"], 1):
        where = f"venues[{i}]"
        if not isinstance(raw, dict):
            raise RecordError(f"{where}: expected a venue")
        unknown = set(raw) - VENUE_KEYS
        if unknown:
            raise RecordError(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
        vid = text(raw.get("id"), f"{where}.id")
        where = f"venue {vid}"
        if not ID.match(vid):
            raise RecordError(f"{where}: an id is lowercase words joined by hyphens")
        if vid in venues or vid in ("index", "trials", "methods"):
            raise RecordError(f"{where}: id taken")
        kind = text(raw.get("kind"), f"{where}.kind")
        if kind not in KINDS:
            raise RecordError(f"{where}.kind: one of {', '.join(KINDS)}, not {kind!r}")
        coords = raw.get("coords")
        if coords is not None:
            if (not isinstance(coords, list) or len(coords) != 2
                    or not all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in coords)
                    or not -90 <= coords[0] <= 90 or not -180 <= coords[1] <= 180):
                raise RecordError(f"{where}.coords: [lat, lon], in degrees")
        approximate = raw.get("approximate", False)
        if not isinstance(approximate, bool):
            raise RecordError(f"{where}.approximate: true or false")
        if approximate and coords is None:
            raise RecordError(f"{where}.approximate: there are no coords to be approximate")
        entries = raw.get("entries")
        if not isinstance(entries, list) or not entries:
            raise RecordError(f"{where}.entries: at least one")
        venue = {
            "id": vid, "kind": kind,
            "name": text(raw.get("name"), f"{where}.name"),
            "city": text(raw.get("city"), f"{where}.city"),
            "country": text(raw.get("country"), f"{where}.country"),
            "coords": [float(c) for c in coords] if coords is not None else None,
            "approximate": approximate,
            "closed": closing(raw.get("closed"), f"{where}.closed"),
            "entries": [],
        }
        for j, e in enumerate(entries, 1):
            ewhere = f"{where}.entries[{j}]"
            if not isinstance(e, dict):
                raise RecordError(f"{ewhere}: expected an entry")
            unknown = set(e) - ENTRY_KEYS
            if unknown:
                raise RecordError(f"{ewhere}: unknown key(s) {', '.join(sorted(unknown))}")
            entry = {
                "date": day(e.get("date"), f"{ewhere}.date", passim=True),
                "drink": text(e.get("drink"), f"{ewhere}.drink", required=kind == "cafe"),
                "bean": text(e.get("bean"), f"{ewhere}.bean", required=kind == "roaster"),
                "score": score(e.get("score"), f"{ewhere}.score"),
                "desc": text(e.get("desc"), f"{ewhere}.desc", required=False),
            }
            if kind == "roaster" and entry["drink"]:
                raise RecordError(f"{ewhere}.drink: a roaster's entries are bags, made one way")
            venue["entries"].append(entry)
        venues[vid] = venue

    units = standings(venues)
    duels = []
    if not isinstance(data["duels"], list):
        raise RecordError("duels: expected a list")
    for i, raw in enumerate(data["duels"], 1):
        where = f"duels[{i}]"
        if not isinstance(raw, dict):
            raise RecordError(f"{where}: expected a duel")
        unknown = set(raw) - DUEL_KEYS
        if unknown:
            raise RecordError(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
        register = text(raw.get("register"), f"{where}.register")
        if register not in REGISTERS:
            raise RecordError(f"{where}.register: one of {', '.join(REGISTERS)}, not {register!r}")
        sides = []
        for side in ("a", "b"):
            ref = text(raw.get(side), f"{where}.{side}")
            unit = units[register].get(unit_key(register, ref))
            if unit is None:
                hint = ("roaster-id/Bean name" if register == "bean"
                        else f"the id of a venue with a {'Mocha' if register == 'mocha' else 'Cappuccino'} entry")
                raise RecordError(f"{where}.{side}: {ref!r} is not in the {register} register ({hint})")
            sides.append(unit)
        if sides[0] is sides[1]:
            raise RecordError(f"{where}: a and b are the same")
        for side, unit in zip("ab", sides):
            if transcendent(unit["score"]):
                raise RecordError(f"{where}.{side}: hors concours, and so not tried blind")
        winner = text(raw.get("winner"), f"{where}.winner")
        if winner not in ("a", "b"):
            raise RecordError(f"{where}.winner: a or b, not {winner!r}")
        duels.append({
            "n": i, "date": day(raw.get("date"), f"{where}.date"), "register": register,
            "a": sides[0], "b": sides[1], "winner": sides[0] if winner == "a" else sides[1],
            "notes": text(raw.get("notes"), f"{where}.notes", required=False),
        })
    for d in duels:
        hi, lo = d["a"], d["b"]
        if hi["score"] == lo["score"]:
            d["verdict"] = "tie"
        else:
            favored = hi if hi["score"] > lo["score"] else lo
            d["verdict"] = "upheld" if d["winner"] is favored else "overturned"
    return {"venues": venues, "units": units, "duels": duels}


def unit_key(register: str, ref: str) -> str:
    """How a duel names what it compares: a venue's id, or for a bean,
    roaster-id/Bean name (case aside)."""
    if register == "bean":
        vid, _, bean = ref.partition("/")
        return f"{vid}/{bean.strip().casefold()}"
    return ref


def standings(venues: dict) -> dict:
    """Each register's units, by key: the cafés by their first cappuccino,
    the mochas by each venue's first mocha, the beans by each bag (one
    entry at a roaster), each with the entry that scores it."""
    units: dict[str, dict] = {r: {} for r in REGISTERS}
    for v in venues.values():
        if v["kind"] == "roaster":
            for e in v["entries"]:
                key = f"{v['id']}/{e['bean'].casefold()}"
                units["bean"].setdefault(key, {
                    "register": "bean", "key": key, "venue": v, "entry": e,
                    "name": e["bean"], "score": e["score"]})
            continue
        for register, drink in (("cafe", "cappuccino"), ("mocha", "mocha")):
            first = next((e for e in v["entries"] if e["drink"].casefold() == drink), None)
            if first:
                units[register][v["id"]] = {
                    "register": register, "key": v["id"], "venue": v, "entry": first,
                    "name": v["name"], "score": first["score"]}
    for register, table in units.items():
        # Hors concours first, unranked; then the scores, each rank one more
        # than the units scored above it.
        ordered = sorted(table.values(), key=lambda u: (
            (0, 0) if transcendent(u["score"]) else (1, -u["score"]), u["name"].casefold(), u["key"]))
        ranked = [u for u in ordered if not transcendent(u["score"])]
        counts: dict[float, int] = {}
        for u in ranked:
            counts[u["score"]] = counts.get(u["score"], 0) + 1
        above, rank_of = 0, {}
        for value in sorted(counts, reverse=True):
            rank_of[value] = above + 1
            above += counts[value]
        for u in ordered:
            u["rank"] = rank_of.get(u["score"])
            u["joint"] = counts.get(u["score"], 0) > 1
            u["of"] = len(ranked)
        units[register] = {u["key"]: u for u in ordered}
    return units


# ---------------------------------------------------------------------------
# Writing it out
# ---------------------------------------------------------------------------

def show_score(value: float | str, plain: bool = False, start: bool = False) -> str:
    """A score in quarters; hors concours in italics with its meaning on
    hover, or as plain text for the map."""
    if transcendent(value):
        word = "Hors concours" if start else "hors concours"
        return word if plain else f'[*{word}*]{{.coffee-hors title="{TRANSCENDENT_TITLE}"}}'
    whole = int(value)
    part = FRACTIONS[value - whole]
    return (str(whole) if whole or not part else "") + part


def show_rank(unit: dict) -> str:
    if unit["rank"] is None:
        return "—"
    return ("=" if unit["joint"] else "") + str(unit["rank"])


def dagger(v: dict) -> str:
    """After a closed venue's name: the reference works' mark of the dead."""
    return f' [†]{{.coffee-closed title="{v["closed"]}"}}' if v["closed"] else ""


def plain_name(v: dict) -> str:
    return v["name"] + (" †" if v["closed"] else "")


def show_day(d: datetime.date | str, start: bool = False) -> str:
    """A date as the pages give it; passim in italics, capitalized to begin
    a heading, its meaning on hover."""
    if d == PASSIM:
        word = "Passim" if start else "passim"
        return f'[*{word}*]{{.coffee-passim title="{PASSIM_TITLE}"}}'
    return f"{d:%B} {d.day}, {d.year}"


def cell(value: str) -> str:
    """Text safe inside a pipe table's cell."""
    return value.replace("|", "\\|").replace("\n", " ")


def page_url(vid: str) -> str:
    return f"{URL}/{vid}.html"


def bean_link(name: str, units: dict) -> str:
    """A bean's name, linked to its roaster's page when the beans register
    has it (by name, case aside)."""
    for u in units["bean"].values():
        if u["name"].casefold() == name.casefold():
            return f"[{cell(name)}]({page_url(u['venue']['id'])})"
    return cell(name)


def front(title: str, *, map_: bool = False) -> str:
    lines = ["---", f"title: {json.dumps(title, ensure_ascii=False)}", MARK,
             "noindex: true", "search-exclude: true", "portal: true",
             "stylesheets: [coffee]"]
    if map_:
        lines.append("place-map: true")
    return "\n".join(lines + ["---", ""]) + "\n"


def prose(name: str) -> str:
    path = PROSE / f"{name}.md"
    return path.read_text(encoding="utf-8").strip() + "\n\n" if path.is_file() else ""


def tally(duels: list) -> str:
    judged = [d for d in duels if d["verdict"] != "tie"]
    upheld = sum(1 for d in judged if d["verdict"] == "upheld")
    ties = len(duels) - len(judged)
    if not duels:
        return "No blind trial has yet been held."
    told = (f"Of {len(judged)} blind trial{'s' if len(judged) != 1 else ''} between unequal scores, "
            f"the sighted ranking was upheld in {upheld} and overturned in {len(judged) - upheld}.")
    if not judged:
        told = "No blind trial has yet set unequal scores against each other."
    if ties:
        told += f" {ties} more trial{'s' if ties != 1 else ''} broke {'a tie' if ties == 1 else 'ties'}."
    return told


def register_table(register: str, units: dict) -> str:
    rows = list(units[register].values())
    if not rows:
        return "None yet.\n"
    if register == "bean":
        head = "| Rank | Bean | Roaster | Score | Tasted |\n|--:|:--|:--|--:|:--|\n"
        body = "".join(
            f"| {show_rank(u)} | {cell(u['name'])} | [{cell(u['venue']['name'])}]({page_url(u['venue']['id'])}){dagger(u['venue'])} "
            f"| {show_score(u['score'])} | {show_day(u['entry']['date'])} |\n" for u in rows)
    else:
        head = "| Rank | Venue | City | Score | Tasted |\n|--:|:--|:--|--:|:--|\n"
        body = "".join(
            f"| {show_rank(u)} | [{cell(u['name'])}]({page_url(u['key'])}){dagger(u['venue'])} "
            f"| {cell(u['venue']['city'])}<span class=\"coffee-country\">, {cell(u['venue']['country'])}</span> "
            f"| {show_score(u['score'])} | {show_day(u['entry']['date'])} |\n" for u in rows)
    return head + body


def scroller(kind: str, label: str, table: str) -> str:
    """A table in a region that scrolls sideways where the page is too
    narrow for it, reachable by keyboard."""
    return f'::: {{.{kind} tabindex="0" role="region" aria-label="{label}"}}\n{table}:::\n\n'


def index_page(record: dict) -> str:
    units, duels = record["units"], record["duels"]
    out = [front(TITLE, map_=True),
           f'<div class="coffee-subtitle">{SUBTITLE}</div>\n\n',
           prose("preface"),
           f'<div class="coffee-tally">{tally(duels)} <a href="{URL}/trials.html">The trials</a>.</div>\n\n']
    if (PROSE / "methods.md").is_file():
        out.append(f'<div class="coffee-methods"><a href="{URL}/methods.html">Methods</a></div>\n\n')
    out.append('<div class="place-map coffee-map" data-place-map="/coffee/map.json" role="region" '
               'aria-label="Map of the venues" '
               'data-place-map-empty="No venue has coordinates yet."></div>\n\n')
    for register in REGISTERS:
        out.append(f"## {REGISTER_NAMES[register]} {{#{register}}}\n\n")
        out.append(scroller("coffee-register", REGISTER_NAMES[register], register_table(register, units)))
    return "".join(out)


def entry_block(e: dict, standard: str, units: dict) -> str:
    what = e["drink"] or "Bag"
    head = f"### {show_day(e['date'], start=True)}: {cell(what)}"
    facts = [show_score(e["score"], start=True) if transcendent(e["score"])
             else f"Score {show_score(e['score'])} of 5"]
    if e["bean"]:
        facts.append(f"Bean: {bean_link(e['bean'], units)}")
    if standard:
        facts.append(standard)
    # In a div, so that no entry's note takes the page's drop cap.
    block = (head + "\n\n:::: {.coffee-entry}\n::: {.coffee-facts}\n"
             + " · ".join(facts) + "\n:::\n\n")
    if e["desc"]:
        block += e["desc"] + "\n\n"
    return block + "::::\n\n"


def venue_page(v: dict, record: dict) -> str:
    units, duels = record["units"], record["duels"]
    closed = f" · {v['closed']}" if v["closed"] else ""
    out = [front(plain_name(v)),
           f'<div class="coffee-subtitle">{cell(v["city"])}, {cell(v["country"])}{closed}</div>\n\n']
    standing = []
    for register in REGISTERS:
        for u in units[register].values():
            if u["venue"] is v:
                label = REGISTER_NAMES[register] + (f" ({u['name']})" if register == "bean" else "")
                if transcendent(u["score"]):
                    standing.append(f"- [{label}]({URL}/#{register}): {show_score(u['score'])}, "
                                    f"above the {u['of']} ranked")
                else:
                    standing.append(f"- [{label}]({URL}/#{register}): {show_rank(u)} of {u['of']}, "
                                    f"scored {show_score(u['score'])}")
    if standing:
        out.append("## Standing\n\n" + "\n".join(standing) + "\n\n")
    out.append("## Entries\n\n")
    standards = {id(units["cafe"][v["id"]]["entry"]): "The standard"} if v["id"] in units["cafe"] else {}
    if v["id"] in units["mocha"]:
        standards[id(units["mocha"][v["id"]]["entry"])] = "The standard for mochas"
    for e in v["entries"]:
        out.append(entry_block(e, standards.get(id(e), ""), units))
    mine = [d for d in duels if d["a"]["venue"] is v or d["b"]["venue"] is v]
    if mine:
        out.append("## Trials\n\n" + scroller("coffee-trials", "Trials", trials_table(mine)))
    return "".join(out)


def unit_name(u: dict) -> str:
    if u["register"] == "bean":
        return f"[{cell(u['name'])}]({page_url(u['venue']['id'])})"
    return f"[{cell(u['name'])}]({page_url(u['key'])}){dagger(u['venue'])}"


def trials_table(duels: list) -> str:
    head = "| No. | Date | Register | Contest | Chosen blind | Verdict |\n|--:|:--|:--|:--|:--|:--|\n"
    verdicts = {"upheld": "Upheld", "overturned": "Overturned", "tie": "Tie broken"}
    rows = "".join(
        f"| {d['n']} | {show_day(d['date'])} | {REGISTER_NAMES[d['register']]} "
        f"| {unit_name(d['a'])} ({show_score(d['a']['score'])}) v. {unit_name(d['b'])} ({show_score(d['b']['score'])}) "
        f"| {unit_name(d['winner'])} | {verdicts[d['verdict']]} |\n" for d in duels)
    return head + rows


def trials_page(record: dict) -> str:
    duels = record["duels"]
    out = [front("The Trials"), f'<div class="coffee-subtitle">{TITLE}</div>\n\n',
           f'<div class="coffee-tally">{tally(duels)}</div>\n\n']
    if duels:
        out.append(scroller("coffee-trials", "Trials", trials_table(duels)))
        noted = [d for d in duels if d["notes"]]
        if noted:
            out.append("## Notes\n\n" + "".join(f"- Trial {d['n']}: {d['notes']}\n" for d in noted) + "\n")
    out.append(f"[Back to the compendium]({URL}/)\n")
    return "".join(out)


def methods_page() -> str:
    return (front("Methods") + f'<div class="coffee-subtitle">{TITLE}</div>\n\n'
            + prose("methods") + f"[Back to the compendium]({URL}/)\n")


def pins(record: dict) -> list:
    out = []
    for v in sorted(record["venues"].values(), key=lambda v: v["id"]):
        if not v["coords"]:
            continue
        cafe = record["units"]["cafe"].get(v["id"])
        if v["kind"] == "roaster":
            bags = len(v["entries"])
            meta = f"Roaster: {bags} bag{'s' if bags != 1 else ''}"
        elif cafe:
            meta = (f"Cappuccino: {show_score(cafe['score'], plain=True)}" if transcendent(cafe["score"])
                    else f"Cappuccino: {show_score(cafe['score'])} of 5")
        else:
            meta = ""
        out.append({"lat": v["coords"][0], "lon": v["coords"][1], "title": plain_name(v),
                    "url": page_url(v["id"]),
                    "location": f"{v['city']}, {v['country']}" + (" (city center)" if v["approximate"] else ""),
                    "meta": meta})
    return out


def pages(record: dict) -> dict[Path, str]:
    """Every file `write` makes, by path, with what it holds."""
    out = {PAGES / "index.md": index_page(record), PAGES / "trials.md": trials_page(record)}
    if (PROSE / "methods.md").is_file():
        out[PAGES / "methods.md"] = methods_page()
    for v in record["venues"].values():
        out[PAGES / f"{v['id']}.md"] = venue_page(v, record)
    out[PINS] = json.dumps(pins(record), ensure_ascii=False, indent=1) + "\n"
    return out


def put(path: Path, content: str) -> bool:
    """Write the file if it would change; whether it did."""
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp, path)
    return True


def made_here(path: Path) -> bool:
    """Whether a page's front matter carries this tool's mark."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---":
        return False
    for line in lines[1:]:
        if line == "---":
            return False
        if line == MARK:
            return True
    return False


def stale(wanted: dict) -> list[Path]:
    """Pages this tool made earlier that it would not make now."""
    if not PAGES.is_dir():
        return []
    return [p for p in sorted(PAGES.glob("*.md")) if p not in wanted and made_here(p)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("write", "check"))
    parser.add_argument("--data", type=Path, default=DATA,
                        help="the record to read (default: data/coffee.yaml)")
    args = parser.parse_args(argv)
    try:
        record = check(load(args.data))
    except (RecordError, OSError) as err:
        print(f"coffee: {err}", file=sys.stderr)
        return 1
    if args.command == "check":
        print(f"coffee: {len(record['venues'])} venues, {len(record['duels'])} trials; the record is sound")
        return 0
    wanted = pages(record)
    changed = [p for p, content in wanted.items() if put(p, content)]
    removed = stale(wanted)
    for p in removed:
        p.unlink()
    if changed or removed:
        print(f"coffee: {len(changed)} written, {len(removed)} removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
