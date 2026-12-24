#!/usr/bin/env python3
"""Build the Coffee Compendium's pages from data/coffee.yaml.

  tools/coffee.py write      write the pages and the map's pins
  tools/coffee.py check      read and check the record, write nothing

The record's format is set out at the head of data/coffee.yaml. From it
`write` makes, under content/coffee/ (which Git ignores, for every file there
is made here):

  index.md       the compendium: the blind trials' tally, the map, and the
                 three registers, ranked by score: cafés (every
                 drink but a mocha), beans and mochas;
  <id>.md        a page per venue: its entries, its standing, its trials;
  trials.md      every blind trial and its verdict;
  methods.md     only when data/coffee/methods.md is there, which it holds.

and static/coffee/map.json, the venues with coordinates as the maps switch
draws them. A preface, when data/coffee/preface.md is there, opens the
compendium. Every page is open to search engines and the site's search,
and kept out of its related links (`portal`).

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

A venue, a café or a roaster, may give its `website:`, an http(s) address,
which its page links. One with coordinates has a map at its page's foot.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import html
import json
import os
import re
import stat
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
# The compendium's card on the New page (the engine lists a page that names
# its kind): the day it opened, and its line on the investigations page.
NEW = ("new-kind: Investigation", "date: 2026-12-21",
       'abstract: "A quest to conduct field research on all of the cafes on Earth."')

KINDS = ("cafe", "roaster")
REGISTERS = ("cafe", "bean", "mocha")
REGISTER_NAMES = {"cafe": "Cafés", "bean": "Beans", "mocha": "Mochas"}
VENUE_KEYS = {"id", "kind", "name", "city", "country", "coords", "approximate", "closed", "website", "entries"}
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
        website = text(raw.get("website"), f"{where}.website", required=False)
        if website and not re.fullmatch(r"https?://[^\s/]+\.[^\s]+", website):
            raise RecordError(f"{where}.website: an address beginning https://, not {website!r}")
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
            "website": website,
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
                        else f"the id of a venue with a {'Mocha entry' if register == 'mocha' else 'drink other than a mocha'}")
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
    """Each register's units, by key: the cafés by each drink they poured but
    a mocha (the first entry of each drink and bean at a venue), the mochas
    by each venue's first mocha, the beans by each bag (one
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
        def unit(register: str, key: str, e: dict) -> None:
            units[register][key] = {"register": register, "key": key, "venue": v, "entry": e,
                                    "name": v["name"], "score": e["score"]}

        mochas = [e for e in v["entries"] if e["drink"].casefold() == "mocha"]
        if mochas:
            unit("mocha", v["id"], mochas[0])
        poured: dict[tuple, dict] = {}
        for e in v["entries"]:
            if e["drink"].casefold() != "mocha":
                poured.setdefault((e["drink"].casefold(), (e["bean"] or "").casefold()), e)
        # The venue's id names the drink that stands for it, in a trial and
        # on the map: its first cappuccino, else the first it poured.
        own = next((k for k in poured if k[0] == "cappuccino"), next(iter(poured), None))
        for k, e in poured.items():
            unit("cafe", v["id"] if k == own else "/".join((v["id"], *k)), e)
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

def show_score(value: float | str, plain: bool = False) -> str:
    """A score in quarters; hors concours in italics with its meaning on
    hover, or as plain text for the map."""
    if transcendent(value):
        word = "hors concours"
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


def show_day(d: datetime.date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def cell(value: str) -> str:
    """Text safe inside a pipe table's cell."""
    return value.replace("|", "\\|").replace("\n", " ")


def show_city(v: dict) -> str:
    """A venue's city in a register, with its country, but for the United
    States, whose cities are given with their state."""
    return v["city"] if v["country"] == "United States" else f"{v['city']}, {v['country']}"


def page_url(vid: str) -> str:
    return f"{URL}/{vid}.html"


def front(title: str, *, map_: bool = False, initials: bool = False, more: tuple[str, ...] = ()) -> str:
    lines = ["---", f"title: {json.dumps(title, ensure_ascii=False)}", MARK,
             "portal: true", "stylesheets: [coffee]"]
    if map_:
        lines.append("place-map: true")
    if initials:
        lines.append("initials: /initials/coffee")
    return "\n".join([*lines, *more, "---", ""]) + "\n"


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


# The length a register gives a description, in characters.
OPENING = 150
# The least score whose description a register opens; one beyond the scale
# has its own on the tablet. The rest are read on their venues' pages.
QUOTED = 4
# Between particulars, held to the one before it where a line breaks.
DOT = "\u00a0· "


def escaped(value: str) -> str:
    """Text for the HTML written here, which Pandoc's typography passes by."""
    return html.escape(value.replace("'", "\u2019"), quote=False)


def roman(n: int) -> str:
    out = ""
    for value, letters in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                           (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        out += letters * (n // value)
        n %= value
    return out


def html_day(d: datetime.date | str) -> str:
    return f'<i class="coffee-passim" title="{PASSIM_TITLE}" lang="la">passim</i>' if d == PASSIM else show_day(d)


def html_link(name: str, v: dict) -> str:
    """A link to a venue's page, with the dagger if the venue has closed."""
    mark = f' <span class="coffee-closed" title="{escaped(v["closed"])}">†</span>' if v["closed"] else ""
    return f'<a href="{page_url(v["id"])}">{escaped(name)}</a>{mark}'


def paragraphs(desc: str) -> list[str]:
    """A description's paragraphs. Any line break in it is one: YAML's folded
    text (`>-`) gives a blank line as a single break, and its own wrapping as
    spaces."""
    return [p.strip() for p in desc.splitlines() if p.strip()]


def opening(desc: str) -> tuple[str, bool]:
    """A description's first sentences, as many as make a line or two and
    never less than one; and whether there is more."""
    pieces = [("\\\n" if n == 0 else " ", s)
              for paragraph in paragraphs(desc)
              for n, s in enumerate(re.split(r"""(?<=[.!?])\s+|(?<=[.!?]["\u201d'\u2019)*])\s+""", paragraph))]
    said = pieces[0][1]
    for gap, s in pieces[1:]:
        if len(said) + len(gap) + len(s) > OPENING:
            return said, True
        said += gap + s
    return said, False


def said(e: dict) -> str:
    """The opening of an entry's description, in Markdown between the raw
    HTML that holds it."""
    if not e["desc"]:
        return ""
    words, more = opening(e["desc"])
    return ("```\n\n::: {.coffee-said}\n" + words + ("\u00a0\u2026" if more else "") + "\n:::\n\n```{=html}\n")


def line(name: str, e: dict, under: list) -> str:
    """An entry as a register sets it: its name, leaders to its score, the
    particulars beneath, and, for the best, the opening of what was said of
    it."""
    words = said(e) if e["score"] >= QUOTED else ""
    return ('<div class="coffee-item">\n'
            f'<div class="coffee-line"><span class="coffee-name">{name}</span>'
            '<span class="coffee-leader" aria-hidden="true"></span>'
            f'<span class="coffee-score">{show_score(e["score"], plain=True)}</span></div>\n'
            f'<div class="coffee-under">{DOT.join(under)}</div>\n' + words + '</div>\n')


def show_drink(e: dict) -> str:
    return e["drink"] + (f" ({e['bean']})" if e["bean"] else "")


def html_drink(e: dict, units: dict) -> str:
    """What an entry was of, for its heading: the drink and its bean, the
    bean linked to its roaster's page when the beans register has it (by
    name, case aside); at a roaster, the bean."""
    if not e["drink"]:
        return escaped(e["bean"])
    if not e["bean"]:
        return escaped(e["drink"])
    bean = escaped(e["bean"])
    for u in units["bean"].values():
        if u["name"].casefold() == e["bean"].casefold():
            bean = f'<a href="{page_url(u["venue"]["id"])}">{bean}</a>'
            break
    return f"{escaped(e['drink'])} ({bean})"


def ordinal(n: int) -> str:
    return f"{n}{'th' if n % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def html_standing(u: dict) -> str:
    """Where an entry stands, linked to its register."""
    register = f'<a href="{URL}/#{u["register"]}">{REGISTER_NAMES[u["register"]]}</a>'
    if u["rank"] is None:
        return f"above the {u['of']} ranked in {register}"
    return f"{'joint ' if u['joint'] else ''}{ordinal(u['rank'])} of {u['of']} in {register}"


def particulars(u: dict) -> list:
    v = u["venue"]
    where = html_link(v["name"], v) if u["register"] == "bean" else escaped(show_city(v))
    drink = [escaped(show_drink(u["entry"]))] if u["register"] == "cafe" else []
    return [*drink, where, html_day(u["entry"]["date"])]


def unit_title(u: dict) -> str:
    return escaped(u["name"]) if u["register"] == "bean" else html_link(u["name"], u["venue"])


def memorial(u: dict) -> str:
    """A unit beyond the scale, framed above the ranks."""
    v = u["venue"]
    under = particulars(u)
    if v["closed"]:
        under.insert(-1, escaped(v["closed"]))
    return ('<div class="coffee-memorial">\n'
            f'<div class="coffee-memorial-class" title="{TRANSCENDENT_TITLE}" lang="fr">Hors concours</div>\n'
            f'<div class="coffee-name">{unit_title(u)}</div>\n'
            f'<div class="coffee-under">{DOT.join(under)}</div>\n' + said(u["entry"]) + '</div>\n')


def raw(body: str) -> str:
    return "```{=html}\n" + body + "```\n\n"


def register_list(register: str, units: dict) -> str:
    """A register: what is beyond the scale, then each rank under its
    numeral, those that share a score sharing it."""
    rows = list(units[register].values())
    if not rows:
        return "::: {.coffee-none}\nNone yet.\n:::\n\n"
    out = [memorial(u) for u in rows if u["rank"] is None]
    ranks: dict[int, list] = {}
    for u in rows:
        if u["rank"] is not None:
            ranks.setdefault(u["rank"], []).append(u)
    if ranks:
        out.append('<ol class="coffee-ranks">\n')
        for rank, tied in ranks.items():
            joint = len(tied) > 1
            out.append(f'<li class="coffee-rank{" coffee-joint" if joint else ""}">\n'
                       f'<span class="visually-hidden">{"Joint rank" if joint else "Rank"} {rank}</span>'
                       f'<span class="coffee-numeral" aria-hidden="true">{roman(rank)}</span>\n'
                       '<div class="coffee-items">\n'
                       + "".join(line(unit_title(u), u["entry"], particulars(u)) for u in tied)
                       + "</div>\n</li>\n")
        out.append("</ol>\n")
    return raw("".join(out))


def book(label: str, name: str, anchor: str) -> str:
    """A section's heading: its number among the books, then its name."""
    return f'## [{label}]{{.coffee-liber lang="la"}} {name} {{#{anchor} .coffee-book}}\n\n'


def of(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def counts(record: dict) -> str:
    """The title page's reckoning of what the record holds."""
    venues = record["venues"].values()
    return DOT.join((of(len(venues), "venue", "venues"),
                       of(len({v["country"] for v in venues}), "country", "countries"),
                       f'<a href="{URL}/trials.html">{of(len(record["duels"]), "blind trial", "blind trials")}</a>'))


def scroller(kind: str, label: str, table: str) -> str:
    """A table in a region that scrolls sideways where the page is too
    narrow for it, reachable by keyboard."""
    return f'::: {{.{kind} tabindex="0" role="region" aria-label="{label}"}}\n{table}:::\n\n'


def title_page(under: str, line_: str) -> str:
    """What stands beneath a page's title: a line, then another in rules."""
    return raw(f'<div class="coffee-title">\n<div class="coffee-summa">{under}</div>\n'
               f'<div class="coffee-counts">{line_}</div>\n</div>\n')


def index_page(record: dict) -> str:
    units, duels = record["units"], record["duels"]
    preface = prose("preface")
    out = [front(TITLE, map_=True, initials=bool(preface), more=NEW),
           title_page(f'<span lang="la">{SUBTITLE}</span>', counts(record)),
           preface]
    if duels:
        out.append(f'<div class="coffee-tally">{tally(duels)}</div>\n\n')
    if (PROSE / "methods.md").is_file():
        out.append(f'<div class="coffee-methods"><a href="{URL}/methods.html">Methods</a></div>\n\n')
    out.append('<div class="place-map coffee-map" data-place-map="/coffee/map.json" role="region" '
               'aria-label="Map of the venues" '
               'data-place-map-empty="No venue has coordinates yet."></div>\n\n')
    for n, register in enumerate(REGISTERS, 1):
        out.append(book(f"Liber {roman(n)}", REGISTER_NAMES[register], register))
        out.append(register_list(register, units))
    return "".join(out)


def entry_block(e: dict, unit: dict | None, units: dict) -> str:
    """An entry on its venue's page: what it was of, leaders to its score,
    when and where it stands (if a register ranks it), and all that was said
    of it. One beyond the scale is on a tablet."""
    name = f'<span class="coffee-name">{html_drink(e, units)}</span>'
    under = [html_day(e["date"])] + ([html_standing(unit)] if unit else [])
    if transcendent(e["score"]):
        kind = "coffee-memorial coffee-entry"
        head = (f'<div class="coffee-memorial-class" title="{TRANSCENDENT_TITLE}" lang="fr">Hors concours</div>\n'
                f'<h2 class="coffee-head">{name}</h2>\n')
    else:
        kind = "coffee-entry"
        head = (f'<h2 class="coffee-head coffee-line">{name}'
                '<span class="coffee-leader" aria-hidden="true"></span>'
                f'<span class="coffee-score"><span class="visually-hidden">, scored </span>'
                f'{show_score(e["score"], plain=True)}</span></h2>\n')
    block = raw(f'<section class="{kind}">\n{head}<div class="coffee-under">{DOT.join(under)}</div>\n')
    if e["desc"]:
        # In a div, so that no entry's note takes the page's drop cap.
        block += "::: {.coffee-note}\n" + "\n\n".join(paragraphs(e["desc"])) + "\n:::\n\n"
    return block + raw("</section>\n")


def venue_map(v: dict) -> str:
    """The venue on a map of its own, by street, or by city where its
    coordinates are the city's; and the way to a map that gives directions."""
    lat, lon = v["coords"]
    zoom = 12 if v["approximate"] else 16
    note = "The city center; the venue is not placed exactly." + DOT if v["approximate"] else ""
    return raw(f'<div class="place-map coffee-map coffee-venue-map" data-place-map="{URL}/map.json" '
               f'data-place-map-only="{page_url(v["id"])}" data-place-map-zoom="{zoom}" role="region" '
               f'aria-label="Map of {html.escape(v["name"])}"></div>\n'
               f'<div class="coffee-under coffee-map-note">{note}'
               f'<a href="https://www.openstreetmap.org/?mlat={lat}&amp;mlon={lon}#map={zoom}/{lat}/{lon}">'
               'Open in OpenStreetMap</a></div>\n')


def venue_page(v: dict, record: dict) -> str:
    units, duels = record["units"], record["duels"]
    line_ = [f'<a href="{URL}/">{TITLE}</a>', of(len(v["entries"]), "entry", "entries")]
    if v["closed"]:
        line_.append(escaped(v["closed"]))
    if v["website"]:
        line_.append(f'<a href="{html.escape(v["website"])}">Website</a>')
    out = [front(plain_name(v), map_=bool(v["coords"])), title_page(escaped(f"{v['city']}, {v['country']}"), DOT.join(line_))]
    scored = {id(u["entry"]): u for table in units.values() for u in table.values() if u["venue"] is v}
    for e in v["entries"]:
        out.append(entry_block(e, scored.get(id(e)), units))
    mine = [d for d in duels if d["a"]["venue"] is v or d["b"]["venue"] is v]
    if mine:
        out.append("## Trials {#trials .coffee-book}\n\n" + scroller("coffee-trials", "Trials", trials_table(mine)))
    if v["coords"]:
        out.append(venue_map(v))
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
    out = [front("The Trials"),
           title_page(f'<span lang="la">{SUBTITLE}</span>',
                      DOT.join((f'<a href="{URL}/">{TITLE}</a>', of(len(duels), "blind trial", "blind trials")))),
           f'<div class="coffee-tally">{tally(duels)}</div>\n\n']
    if duels:
        out.append(scroller("coffee-trials", "Trials", trials_table(duels)))
        noted = [d for d in duels if d["notes"]]
        if noted:
            out.append("## Notes\n\n" + "".join(f"- Trial {d['n']}: {d['notes']}\n" for d in noted) + "\n")
    return "".join(out)


def methods_page() -> str:
    return (front("Methods")
            + title_page(f'<span lang="la">{SUBTITLE}</span>', f'<a href="{URL}/">{TITLE}</a>')
            + prose("methods"))


def pins(record: dict) -> list:
    out = []
    for v in sorted(record["venues"].values(), key=lambda v: v["id"]):
        if not v["coords"]:
            continue
        if v["kind"] == "roaster":
            bags = len(v["entries"])
            meta = f"Roaster: {bags} bag{'s' if bags != 1 else ''}"
        else:
            # The drink that stands for it, else its mocha.
            unit = record["units"]["cafe"].get(v["id"]) or record["units"]["mocha"].get(v["id"])
            e = unit["entry"] if unit else v["entries"][0]
            meta = f"{e['drink']}: " + (show_score(e["score"], plain=True) if transcendent(e["score"])
                                        else f"{show_score(e['score'])} of 5")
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


def plain_mode() -> int:
    """The permissions `open` would give a new file here."""
    mask = os.umask(0)
    os.umask(mask)
    return 0o666 & ~mask


def put(path: Path, content: str) -> bool:
    """Write the file if it would change; whether it did.

    A file is left as `open` would have made it, not as `mkstemp` does
    (0600): the generator copies a static file with its permissions and the
    deploy's rsync keeps them, so the map's pins were published where the
    server could not read them, and answered 403 (audit 2026-12-24, M-1).
    One written so earlier is put right, and touched, so that the generator
    copies it again."""
    mode = plain_mode()
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        if stat.S_IMODE(path.stat().st_mode) == mode:
            return False
        path.chmod(mode)
        os.utime(path)
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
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
