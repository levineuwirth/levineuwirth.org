#!/usr/bin/env python3
"""Add tastings to the Coffee Compendium's record (data/coffee.yaml).

  tools/coffee-add.py                 one entry, asked for
  tools/coffee-add.py NOTES.txt       each note in the file, in turn
  tools/coffee-add.py -               notes pasted on standard input (end with Ctrl-D)
  tools/coffee-add.py --clipboard     notes from the clipboard

A note is written as on the phone, its labels in capitals, in any order,
on one line or several:

  DATE: 2026-08-14
  VENUE: mazelab, Prague, Czech Republic.
  COFFEE: Cappuccino, Kokose. SCORE: 5/5.
  DESC: Maddening, perplexing. ...

VENUE is the name, the city and the country, the last two after the last
two commas. COFFEE is the drink and, after a comma, the bean; at a roaster
it is the bean alone (BEAN: says the same). SCORE is out of 5 in quarter
points (4.25, 4¼, 4.25/5). DATE is 2026-08-14, 8/14/2026, 14.8.2026 or
August 14, 2026; without one, today. A file of several notes is split at
each VENUE.

For each, the venue is found in the record (by name and city), or chosen
from those like it, or started anew, which asks for its coordinates: two
numbers, or a map link with @lat,lon in it, or nothing. What a note lacks
is asked for; the description opens in $EDITOR. The block to be added is
shown with where the entry would rank, and written only when you say so.

The record is changed as text: the entry goes after the venue's last
entry, a new venue after the last venue, and every other byte, comments
included, is kept. Under a lock, the new record is read back and checked
(tools/coffee.py) before it replaces the old; nothing is written that
does not read back as the record plus this entry. --dry-run shows each
block and writes nothing. `make build` puts them on /coffee/.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import datetime
import difflib
import fcntl
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unicodedata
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coffee  # noqa: E402  (tools/coffee.py: the record's reader and checker)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "coffee.yaml"
LABELS = ("VENUE", "DATE", "COFFEE", "BEAN", "SCORE", "DESC")
LABEL = re.compile(r"(?<![A-Za-z])(" + "|".join(LABELS) + r")\s*:")
FRACTIONS = {"¼": 0.25, "½": 0.5, "¾": 0.75}
MONTHS = {m.casefold(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"], 1)}
WIDTH = 76


class Refused(Exception):
    """Why an entry was not added."""


# ---------------------------------------------------------------------------
# Reading notes
# ---------------------------------------------------------------------------

def notes(text: str) -> list[dict[str, str]]:
    """The notes in `text`, each its labels' values: a label's value runs
    to the next label. A note ends at a blank line followed by a label, or
    where a label it already has comes again (a second VENUE, or the next
    note's DATE written above its VENUE)."""
    found: list[dict[str, str]] = []
    starts = r"\n\s*\n(?=\s*(?:" + "|".join(LABELS) + r")\s*:)"
    for chunk in re.split(starts, text):
        marks = list(LABEL.finditer(chunk))
        current: dict[str, str] = {}
        for i, m in enumerate(marks):
            label = m.group(1)
            end = marks[i + 1].start() if i + 1 < len(marks) else len(chunk)
            if label in current:
                found.append(current)
                current = {}
            current[label] = chunk[m.end():end].strip()
        if current:
            found.append(current)
    return found


def bare(value: str) -> str:
    """A label's value less the full stop that ends it on the phone."""
    return value.strip().rstrip(".").strip()


def split_venue(value: str) -> tuple[str, str, str]:
    """VENUE's name, city and country: the last two comma-parts are the city
    and the country, so a name may hold a comma. What is not there is ''."""
    parts = [p.strip() for p in bare(value).split(",")]
    if len(parts) >= 3:
        return ", ".join(parts[:-2]), parts[-2], parts[-1]
    if len(parts) == 2:
        return parts[0], parts[1], ""
    return parts[0], "", ""


def split_coffee(value: str) -> tuple[str, str]:
    """COFFEE's drink and bean (after the first comma)."""
    drink, _, bean = bare(value).partition(",")
    return drink.strip(), bean.strip()


def parse_score(value: str) -> float | None:
    s = bare(value).replace(" ", "")
    s = re.sub(r"(/5|of5|outof5)$", "", s, flags=re.I)
    whole, part = s, 0.0
    if s and s[-1] in FRACTIONS:
        whole, part = s[:-1] or "0", FRACTIONS[s[-1]]
    try:
        n = float(whole) + part
    except ValueError:
        return None
    return n if 0 <= n <= 5 and n * 4 == int(n * 4) else None


def parse_day(value: str, today: datetime.date) -> datetime.date | None:
    """A date as the phone might have it; None when it is not one."""
    s = bare(value).replace(",", " ").strip()
    low = s.casefold()
    if low == "today":
        return today
    if low == "yesterday":
        return today - datetime.timedelta(days=1)
    try:
        return datetime.date.fromisoformat(s)
    except ValueError:
        pass

    def year(y: str) -> int:
        return int(y) + 2000 if len(y) == 2 else int(y)

    try:
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", s)
        if m:   # American: month first, unless the first cannot be a month
            a, b = int(m.group(1)), int(m.group(2))
            month, day = (b, a) if a > 12 else (a, b)
            return datetime.date(year(m.group(3)), month, day)
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})", s)
        if m:   # European, with full stops: day first
            return datetime.date(year(m.group(3)), int(m.group(2)), int(m.group(1)))
        words = s.split()
        if len(words) == 3:
            for month_at, day_at in ((0, 1), (1, 0)):
                name = words[month_at].rstrip(".").casefold()
                month = next((n for full, n in MONTHS.items() if len(name) >= 3 and full.startswith(name)), None)
                if month and words[day_at].isdigit() and words[2].isdigit():
                    return datetime.date(year(words[2]), month, int(words[day_at]))
    except ValueError:
        return None
    return None


def parse_coords(value: str) -> list[float] | None:
    """[lat, lon] from two numbers or a map link with @lat,lon; None when
    neither, or when they are not a place on the earth."""
    m = re.search(r"@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)", value)
    if not m:
        m = re.fullmatch(r"\s*\[?\s*(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)\s*\]?\s*", value)
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return [lat, lon] if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def slug(text: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_.casefold()).strip("-")


# ---------------------------------------------------------------------------
# Writing YAML as text
# ---------------------------------------------------------------------------

def scalar(value: str) -> str:
    """A string as YAML reads back unchanged: plain where that holds, else
    double-quoted (JSON's quoting is YAML's)."""
    try:
        if value and value == value.strip() and yaml.safe_load(value) == value and "\n" not in value:
            return value
    except yaml.YAMLError:
        pass
    return json.dumps(value, ensure_ascii=False)


def number(value: float) -> str:
    return str(int(value)) if value == int(value) else repr(value)


def folded(text: str, indent: int) -> list[str]:
    """A description as a folded block's lines: its paragraphs, wrapped,
    a blank line between them (which the block reads as one line break)."""
    paras = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    lines: list[str] = []
    for i, para in enumerate(paras):
        if i:
            lines.append("")
        lines += [" " * indent + line for line in
                  textwrap.wrap(para, width=max(30, WIDTH - indent), break_on_hyphens=False)]
    return lines


def desc_value(text: str) -> str:
    """What a folded block of `text` reads back as."""
    return "\n".join(" ".join(p.split()) for p in re.split(r"\n\s*\n", text.strip()) if p.strip())


def entry_lines(entry: dict, dash: int, key: int) -> list[str]:
    pad = " " * key
    lines = [" " * dash + "- " + " " * (key - dash - 2) + f"date: {entry['date'].isoformat()}"]
    if entry.get("drink"):
        lines.append(pad + f"drink: {scalar(entry['drink'])}")
    if entry.get("bean"):
        lines.append(pad + f"bean: {scalar(entry['bean'])}")
    lines.append(pad + f"score: {number(entry['score'])}")
    if entry.get("desc"):
        lines.append(pad + "desc: >-")
        lines += folded(entry["desc"], key + 2)
    return lines


def venue_lines(venue: dict, entry: dict, dash: int) -> list[str]:
    key = dash + 2
    pad = " " * key
    lines = [" " * dash + f"- id: {venue['id']}",
             pad + f"kind: {venue['kind']}",
             pad + f"name: {scalar(venue['name'])}",
             pad + f"city: {scalar(venue['city'])}",
             pad + f"country: {scalar(venue['country'])}"]
    if venue.get("coords"):
        lines.append(pad + f"coords: [{venue['coords'][0]}, {venue['coords'][1]}]")
    lines.append(pad + "entries:")
    return lines + entry_lines(entry, key + 2, key + 4)


def line_after(text: str, index: int, floor: int = 0) -> int:
    """The start of the line after the one `index` is on (or `index`, when
    it already starts a line), back over blank and comment lines to
    `floor`: a node's end takes in the blank lines and comments after it,
    which belong to what follows, and the new lines go before them."""
    start = text.rfind("\n", 0, index) + 1
    if text[start:index].strip():
        # The node ends inside a line: the new lines go after that line.
        nl = text.find("\n", index)
        index = len(text) if nl == -1 else nl + 1
    else:
        # It ends at the indent of what follows it: that line is not its.
        index = start
    while index > floor:
        start = text.rfind("\n", 0, index - 1) + 1
        line = text[start:index].strip()
        if line and not line.startswith("#"):
            break
        index = start
    return index


def dash_column(text: str, node: yaml.Node) -> int:
    """The column of the '-' that opens a block sequence's item `node`."""
    line = text.splitlines()[node.start_mark.line]
    before = line[:node.start_mark.column]
    return before.rfind("-") if before.strip() == "-" or before.rstrip().endswith("-") else node.start_mark.column - 2


def value_node(mapping: yaml.MappingNode, key: str) -> yaml.Node | None:
    for k, v in mapping.value:
        if isinstance(k, yaml.ScalarNode) and k.value == key:
            return v
    return None


def insert(text: str, venue_id: str, venue: dict | None, entry: dict) -> str:
    """The record's text with `entry` added: after the last entry of the
    venue `venue_id`, or, with `venue`, as a new venue after the last."""
    root = yaml.compose(text)
    if not isinstance(root, yaml.MappingNode):
        raise Refused("the record has no venues: list")
    venues = value_node(root, "venues")
    empty = (isinstance(venues, yaml.ScalarNode) and venues.tag.endswith(":null")) or \
            (isinstance(venues, yaml.SequenceNode) and not venues.value)
    if venues is None or not (empty or isinstance(venues, yaml.SequenceNode) and not venues.flow_style):
        raise Refused("the record's venues: is not a list to add to")

    if venue is not None:
        if empty:
            # venues: [] or venues: alone: the list is written in its place.
            block = "\n".join(venue_lines(venue, entry, 2))
            start, end = venues.start_mark.index, venues.end_mark.index
            return text[:start].rstrip(" ") + "\n" + block + text[end:]
        last = venues.value[-1]
        at = line_after(text, last.end_mark.index, last.start_mark.index)
        block = "\n".join(venue_lines(venue, entry, dash_column(text, last)))
        return text[:at] + block + "\n" + text[at:]

    for item in ([] if empty else venues.value):
        vid = value_node(item, "id") if isinstance(item, yaml.MappingNode) else None
        if vid is not None and vid.value == venue_id:
            entries = value_node(item, "entries")
            if not isinstance(entries, yaml.SequenceNode) or not entries.value or entries.flow_style:
                raise Refused(f"venue {venue_id}: its entries are not a block list to add to")
            last = entries.value[-1]
            at = line_after(text, last.end_mark.index, last.start_mark.index)
            dash = dash_column(text, last)
            block = "\n".join(entry_lines(entry, dash, last.start_mark.column))
            return text[:at] + block + "\n" + text[at:]
    raise Refused(f"no venue {venue_id} in the record")


# ---------------------------------------------------------------------------
# Adding, under a lock, read back before it replaces the record
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def locked(directory: Path):
    fd = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def raw_entry(entry: dict) -> dict:
    out = {"date": entry["date"]}
    for key in ("drink", "bean"):
        if entry.get(key):
            out[key] = entry[key]
    out["score"] = entry["score"]
    if entry.get("desc"):
        out["desc"] = desc_value(entry["desc"])
    return out


def raw_venue(venue: dict, entry: dict) -> dict:
    out = {k: venue[k] for k in ("id", "kind", "name", "city", "country")}
    if venue.get("coords"):
        out["coords"] = venue["coords"]
    out["entries"] = [raw_entry(entry)]
    return out


def expected(before: dict, venue_id: str, venue: dict | None, entry: dict) -> dict:
    want = copy.deepcopy(before)
    want["venues"] = list(want.get("venues") or [])
    if venue is not None:
        want["venues"].append(raw_venue(venue, entry))
    else:
        for v in want["venues"]:
            if v.get("id") == venue_id:
                v["entries"].append(raw_entry(entry))
    return want


def proposed(path: Path, venue_id: str, venue: dict | None, entry: dict) -> tuple[str, dict]:
    """The record's new text and what it reads as, refused unless it reads
    as the old record plus this entry and passes the record's checks."""
    text = path.read_text(encoding="utf-8")
    before = yaml.safe_load(text) or {}
    after_text = insert(text, venue_id, venue, entry)
    try:
        after = yaml.safe_load(after_text) or {}
    except yaml.YAMLError as err:
        raise Refused(f"the record would not read back: {err}") from err
    if after != expected(before, venue_id, venue, entry):
        raise Refused("the record would not read back as the record plus this entry")
    try:
        record = coffee.check({"venues": after.get("venues") or [], "duels": after.get("duels") or []})
    except coffee.RecordError as err:
        raise Refused(str(err)) from err
    return after_text, record


def add(path: Path, venue_id: str, venue: dict | None, entry: dict) -> dict:
    """Write the entry into the record; the record as checked."""
    with locked(path.parent):
        after_text, record = proposed(path, venue_id, venue, entry)
        fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                out.write(after_text)
                out.flush()
                os.fsync(out.fileno())
            shutil.copymode(path, tmp)
            if Path(tmp).read_text(encoding="utf-8") != after_text:
                raise Refused("the new record did not write as made")
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    return record


def standing(record: dict, venue_id: str, entry: dict) -> list[str]:
    """Where the entry stands, if it scores the venue in a register."""
    out = []
    for register, units in record["units"].items():
        for u in units.values():
            if u["venue"]["id"] == venue_id and u["entry"]["date"] == entry["date"] \
                    and u["entry"]["score"] == entry["score"]:
                out.append(f"{coffee.REGISTER_NAMES[register]}: {coffee.show_rank(u)} of {u['of']}")
    return out


# ---------------------------------------------------------------------------
# Asking
# ---------------------------------------------------------------------------

class Asker:
    """Questions, from the terminal even when notes came on standard input."""

    def __init__(self, stream=None):
        self.stream = stream

    def __call__(self, prompt: str, default: str = "", required: bool = False) -> str:
        shown = f"{prompt} [{default}]: " if default else f"{prompt}: "
        while True:
            if self.stream is None:
                value = input(shown)
            else:
                print(shown, end="", flush=True)
                line = self.stream.readline()
                if not line:
                    raise EOFError
                value = line.rstrip("\n")
            value = value.strip() or default
            if value or not required:
                return value


def completing(names: list[str]):
    """Tab completes a venue's name, when readline is there."""
    try:
        import readline
    except ImportError:
        return contextlib.nullcontext()

    def complete(text: str, state: int):
        hits = [n for n in names if n.casefold().startswith(text.casefold())]
        return hits[state] if state < len(hits) else None

    @contextlib.contextmanager
    def on():
        old, delims = readline.get_completer(), readline.get_completer_delims()
        readline.set_completer(complete)
        readline.set_completer_delims("\t\n")
        readline.parse_and_bind("tab: complete")
        try:
            yield
        finally:
            readline.set_completer(old)
            readline.set_completer_delims(delims)
    return on()


def edit(text: str) -> str:
    """`text` opened in $VISUAL or $EDITOR; what was saved."""
    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi"
    fd, tmp = tempfile.mkstemp(prefix="coffee-desc-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text.strip() + "\n" if text.strip() else "")
        subprocess.run(shlex.split(editor) + [tmp], check=True)
        return Path(tmp).read_text(encoding="utf-8").strip()
    finally:
        Path(tmp).unlink(missing_ok=True)


def choose_venue(ask: Asker, record: dict, name: str, city: str, country: str) -> tuple[str, dict | None]:
    """The venue's id, and the new venue's fields when it is new."""
    venues = record["venues"]
    if not name:
        with completing(sorted({v["name"] for v in venues.values()})):
            name = ask("Venue", required=True)
    same = [v for v in venues.values() if v["name"].casefold() == name.casefold()
            and (not city or v["city"].casefold() == city.casefold())]
    if len(same) == 1:
        print(f"  {same[0]['name']}, {same[0]['city']}: in the record ({same[0]['id']})")
        return same[0]["id"], None
    candidates = same or [v for v in venues.values()
                          if difflib.SequenceMatcher(None, v["name"].casefold(), name.casefold()).ratio() > 0.75]
    if candidates:
        print(f"  Not exactly in the record: {name}" + (f", {city}" if city else "") + ". Perhaps:")
        for i, v in enumerate(candidates, 1):
            print(f"    {i}. {v['name']}, {v['city']}, {v['country']} ({v['id']})")
        pick = ask("  Which, or n for a new venue", "n")
        if pick.isdigit() and 1 <= int(pick) <= len(candidates):
            return candidates[int(pick) - 1]["id"], None
    print(f"  A new venue: {name}")
    city = city or ask("  City", required=True)
    country = country or ask("  Country", required=True)
    kind = ""
    while kind not in coffee.KINDS:
        kind = ask("  Kind (cafe or roaster)", "cafe")
    vid = ""
    while not (coffee.ID.match(vid) and vid not in venues and vid not in ("index", "trials", "methods")):
        if vid:
            print("  An id is lowercase words joined by hyphens, and not one in use.")
        vid = ask("  Id", f"{slug(name)}-{slug(city)}")
    coords = None
    while True:
        raw = ask("  Coordinates (lat, lon, or a map link with @lat,lon; blank for none)")
        if not raw:
            break
        coords = parse_coords(raw)
        if coords:
            break
        print("  Not coordinates.")
    return vid, {"id": vid, "kind": kind, "name": name, "city": city, "country": country,
                 "coords": coords}


def gather(ask: Asker, record: dict, note: dict, today: datetime.date) -> tuple[str, dict | None, dict]:
    """A note's venue and entry, asking for what it lacks."""
    name, city, country = split_venue(note.get("VENUE", ""))
    vid, new = choose_venue(ask, record, name, city, country)
    kind = new["kind"] if new else record["venues"][vid]["kind"]

    date = parse_day(note["DATE"], today) if note.get("DATE") else None
    if note.get("DATE") and date is None:
        print(f"  The date is not one: {bare(note['DATE'])}")
    while date is None:
        date = parse_day(ask("  Date", today.isoformat()), today)

    drink, bean = split_coffee(note.get("COFFEE", ""))
    if kind == "roaster":
        bean, drink = bare(note.get("BEAN", "")) or bean or drink, ""
        bean = bean or ask("  Bean", required=True)
    else:
        bean = bare(note.get("BEAN", "")) or bean
        drink = drink or ask("  Drink", "Cappuccino")
        if "COFFEE" not in note and "BEAN" not in note:
            bean = ask("  Bean (blank if unknown)", "")

    score = parse_score(note["SCORE"]) if note.get("SCORE") else None
    if note.get("SCORE") and score is None:
        print(f"  The score is not one out of 5 in quarter points: {bare(note['SCORE'])}")
    while score is None:
        score = parse_score(ask("  Score (out of 5, in quarters)", required=True))

    desc = note.get("DESC", "").strip()
    if not desc and "DESC" not in note:
        if ask("  Write a description in the editor? (y/n)", "y").casefold().startswith("y"):
            desc = edit("")
    return vid, new, {"date": date, "drink": drink, "bean": bean, "score": score, "desc": desc}


def show(vid: str, new: dict | None, entry: dict) -> None:
    lines = venue_lines(new, entry, 2) if new else entry_lines(entry, 6, 8)
    print(("\n  New venue:\n" if new else f"\n  To {vid}:\n") + "\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("notes", nargs="?", help="a file of notes, or - for standard input")
    parser.add_argument("--clipboard", action="store_true", help="take the notes from the clipboard")
    parser.add_argument("--dry-run", action="store_true", help="show each entry; write nothing")
    parser.add_argument("--today", help=argparse.SUPPRESS)
    parser.add_argument("--data", type=Path, default=DATA, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()

    stream = None
    if args.clipboard:
        text = clipboard()
    elif args.notes == "-":
        text = sys.stdin.read()
        stream = open("/dev/tty", encoding="utf-8") if not sys.stdin.isatty() else None
    elif args.notes:
        text = Path(args.notes).read_text(encoding="utf-8")
    else:
        text = ""
    found = notes(text) if text else [{}]
    if text and not found:
        print("coffee-add: no notes (no VENUE:, DATE:, COFFEE:, SCORE: or DESC: label)", file=sys.stderr)
        return 1
    ask = Asker(stream)

    added = 0
    try:
        for n, note in enumerate(found, 1):
            if len(found) > 1:
                print(f"\nNote {n} of {len(found)}: {bare(note.get('VENUE', '')) or '(no venue)'}")
            try:
                record = coffee.check(coffee.load(args.data))
            except coffee.RecordError as err:
                print(f"coffee-add: the record is not sound, so nothing is added: {err}", file=sys.stderr)
                return 1
            vid, new, entry = gather(ask, record, note, today)
            while True:
                show(vid, new, entry)
                try:
                    _, after = proposed(args.data, vid, new, entry)
                except Refused as err:
                    print(f"  Cannot add it: {err}")
                    answer = ask("  [e]dit the description, [s]kip it", "s")
                    if answer.startswith("e"):
                        entry["desc"] = edit(entry["desc"])
                        continue
                    break
                for line in standing(after, vid, entry):
                    print(f"  Would rank {line}")
                if args.dry_run:
                    break
                answer = ask("  [a]dd it, [e]dit the description, [s]kip it, [q]uit", "a").casefold()
                if answer.startswith("e"):
                    entry["desc"] = edit(entry["desc"])
                    continue
                if answer.startswith("q"):
                    print(f"coffee-add: {added} added")
                    return 0
                if answer.startswith("a"):
                    try:
                        add(args.data, vid, new, entry)
                    except Refused as err:
                        print(f"  Not added: {err}; the record is as it was")
                        break
                    added += 1
                    print(f"  Added to {vid}.")
                break
    except (EOFError, KeyboardInterrupt):
        print(f"\ncoffee-add: stopped; {added} added")
        return 1
    if not args.dry_run:
        print(f"coffee-add: {added} added" + ("; make build puts them on /coffee/" if added else ""))
    return 0


def clipboard() -> str:
    for cmd in (["wl-paste", "--no-newline"], ["xclip", "-selection", "clipboard", "-o"], ["pbpaste"]):
        if shutil.which(cmd[0]):
            return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    raise SystemExit("coffee-add: no clipboard tool (wl-paste, xclip or pbpaste)")


if __name__ == "__main__":
    sys.exit(main())
