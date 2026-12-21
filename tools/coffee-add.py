#!/usr/bin/env python3
"""Add tastings to the Coffee Compendium's record (data/coffee.yaml).

  tools/coffee-add.py                 one entry, asked for
  tools/coffee-add.py NOTES.txt       each note in the file, in turn
  tools/coffee-add.py -               notes pasted on standard input (end with Ctrl-D)
  tools/coffee-add.py --clipboard     notes from the clipboard
  tools/coffee-add.py --locate        coordinates for the venues without them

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
August 14, 2026; without one, today. For a venue visited too often to
date, DATE: passim (or NaN, uncountable, indeterminate, innumerable, ∞),
which the record keeps as passim. For a score beyond the scale, SCORE:
transcendent (or transcendental, hors concours, ∞, NaN). A file of several notes is split at
each VENUE.

For each, the venue is found in the record (by name and city), or chosen
from those like it, or started anew. A new venue is searched for on
OpenStreetMap, as --locate does (below), unless --no-search; skipping it
leaves it for --locate. What a note lacks
is asked for; the description opens in $EDITOR. The block to be added is
shown with where the entry would rank, and written only when you say so.

The record is changed as text: the entry goes after the venue's last
entry, a new venue after the last venue, and every other byte, comments
included, is kept. Under a lock, the new record is read back and checked
(tools/coffee.py) before it replaces the old; nothing is written that
does not read back as the record plus this entry. --dry-run shows each
block and writes nothing. `make build` puts them on /coffee/.

--locate goes through the venues without coordinates (with --approximate,
those at their city's center too; --venue ID for one) and searches
OpenStreetMap for each, which sends it the venue's name, city and country.
Pick a result by its number, c for the city's center (marked approximate,
and shown on the map as such), or paste a map link or lat, lon. A phone's
short map link is followed to the address that holds its coordinates.
Each venue is written as it is placed, the same way as an entry.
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
USER_AGENT = "coffee-compendium-locate/1 (a personal site's record of cafes)"
SEARCH = "https://nominatim.openstreetmap.org/search"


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


def split_venue(value: str, places: list[tuple[str, str]] = ()) -> tuple[str, str, str]:
    """VENUE's name, city and country. A city and country already in the
    record are recognized at its end, commas and all ("Providence, Rhode
    Island, United States"); otherwise the last two comma-parts are the
    city and the country, so a name may hold a comma. What is not there is
    ''."""
    text = bare(value)
    low = text.casefold()
    for city, country in sorted(places, key=lambda p: -len(p[0]) - len(p[1])):
        tail = f", {city}, {country}".casefold()
        if low.endswith(tail) and len(text) > len(tail):
            return text[:-len(tail)].strip(), city, country
    parts = [p.strip() for p in text.split(",")]
    if len(parts) >= 3:
        return ", ".join(parts[:-2]), parts[-2], parts[-1]
    if len(parts) == 2:
        return parts[0], parts[1], ""
    return parts[0], "", ""


def split_coffee(value: str) -> tuple[str, str]:
    """COFFEE's drink and bean (after the first comma)."""
    drink, _, bean = bare(value).partition(",")
    return drink.strip(), bean.strip()


TRANSCENDENT_WORDS = {"transcendent", "transcendental", "horsconcours", "∞", "infinity", "nan"}


def parse_score(value: str) -> float | str | None:
    """A score out of 5 in quarter points, or transcendent; None when it is
    neither."""
    s = bare(value).replace(" ", "")
    s = re.sub(r"(/5|of5|outof5)$", "", s, flags=re.I)
    if s.casefold() in TRANSCENDENT_WORDS:
        return coffee.TRANSCENDENT
    whole, part = s, 0.0
    if s and s[-1] in FRACTIONS:
        whole, part = s[:-1] or "0", FRACTIONS[s[-1]]
    try:
        n = float(whole) + part
    except ValueError:
        return None
    return n if 0 <= n <= 5 and n * 4 == int(n * 4) else None


PASSIM_WORDS = {"passim", "nan", "uncountable", "indeterminate", "innumerable", "∞", "infinity"}


def parse_day(value: str, today: datetime.date) -> datetime.date | str | None:
    """A date as the phone might have it, or passim for a venue visited too
    often to date; None when it is neither."""
    s = bare(value).replace(",", " ").strip()
    low = s.casefold()
    if low in PASSIM_WORDS:
        return coffee.PASSIM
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


COORD_FORMS = [
    r"!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)",                  # Google: the place's own pin
    r"@(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)",                  # Google: the view's center
    r"[?&](?:ll|q|query|coordinate|sll|center)=(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)",
    r"mlat=(-?\d+(?:\.\d+)?)&mlon=(-?\d+(?:\.\d+)?)",              # OpenStreetMap marker
    r"#map=\d+(?:\.\d+)?/(-?\d+(?:\.\d+)?)/(-?\d+(?:\.\d+)?)",   # OpenStreetMap view
    r"/search/(-?\d+(?:\.\d+)?),\s*\+?(-?\d+(?:\.\d+)?)",
]


def parse_coords(value: str) -> list[float] | None:
    """[lat, lon] from two numbers or a map link (Google, Apple or
    OpenStreetMap); None when neither, or when they are not a place on the
    earth."""
    from urllib.parse import unquote
    value = unquote(unquote(value.strip()))
    m = None
    for form in COORD_FORMS:
        m = re.search(form, value)
        if m:
            break
    if not m:
        m = re.fullmatch(r"\s*\[?\s*(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)\s*\]?\s*", value)
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return [lat, lon] if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def fetch(url: str, headers: dict) -> tuple[str, bytes]:
    """The address a request ends at, and its body. Certificates are the
    system's: a Python built elsewhere (uv's, the venv's) looks for them in
    a place this machine may not have, so the usual bundles are tried, then
    certifi's, unless SSL_CERT_FILE names one."""
    import ssl
    import urllib.request
    cafile = None
    if not os.environ.get("SSL_CERT_FILE"):
        for candidate in ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
                          "/etc/ssl/cert.pem"):
            if Path(candidate).exists():
                cafile = candidate
                break
        else:
            with contextlib.suppress(ImportError):
                import certifi
                cafile = certifi.where()
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=cafile)))
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    with opener.open(request, timeout=20) as response:
        return response.geturl(), response.read()


def follow(url: str) -> str:
    """Where a link leads: a phone's short map link has its coordinates only
    in the address it redirects to."""
    return fetch(url, {})[0]


def coords_from(value: str) -> list[float] | None:
    """Coordinates from what was pasted, following a link when it has none."""
    coords = parse_coords(value)
    if coords or not re.match(r"https?://", value.strip()):
        return coords
    try:
        return parse_coords(follow(value.strip()))
    except OSError as err:
        print(f"  Could not follow the link: {err}")
        return None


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


def day_text(d: datetime.date | str) -> str:
    return d if isinstance(d, str) else d.isoformat()


def entry_lines(entry: dict, dash: int, key: int) -> list[str]:
    pad = " " * key
    lines = [" " * dash + "- " + " " * (key - dash - 2) + f"date: {day_text(entry['date'])}"]
    if entry.get("drink"):
        lines.append(pad + f"drink: {scalar(entry['drink'])}")
    if entry.get("bean"):
        lines.append(pad + f"bean: {scalar(entry['bean'])}")
    lines.append(pad + f"score: {entry['score'] if isinstance(entry['score'], str) else number(entry['score'])}")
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
        lines.append(pad + f"coords: {coords_text(venue['coords'])}")
        if venue.get("approximate"):
            lines.append(pad + "approximate: true")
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
        out["coords"] = [round(c, 6) for c in venue["coords"]]
        if venue.get("approximate"):
            out["approximate"] = True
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


def adding(venue_id: str, venue: dict | None, entry: dict):
    """The change that adds an entry: the new text, and what it must read as."""
    def change(text: str, before: dict) -> tuple[str, dict]:
        return insert(text, venue_id, venue, entry), expected(before, venue_id, venue, entry)
    return change


def proposed(path: Path, venue_id: str, venue: dict | None = None, entry: dict | None = None,
             *, change=None) -> tuple[str, dict]:
    """The record's new text and what it reads as, refused unless it reads
    as the old record with the change made and passes the record's checks."""
    change = change or adding(venue_id, venue, entry)
    text = path.read_text(encoding="utf-8")
    before = yaml.safe_load(text) or {}
    after_text, want = change(text, before)
    try:
        after = yaml.safe_load(after_text) or {}
    except yaml.YAMLError as err:
        raise Refused(f"the record would not read back: {err}") from err
    if after != want:
        raise Refused("the record would not read back as the record with this change")
    try:
        record = coffee.check({"venues": after.get("venues") or [], "duels": after.get("duels") or []})
    except coffee.RecordError as err:
        raise Refused(str(err)) from err
    return after_text, record


def add(path: Path, venue_id: str, venue: dict | None = None, entry: dict | None = None,
        *, change=None) -> dict:
    """Make the change (by default, add the entry) in the record; the record
    as checked."""
    with locked(path.parent):
        after_text, record = proposed(path, venue_id, venue, entry, change=change)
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
    def poured(e: dict) -> tuple:
        return tuple((e.get(k) or "").casefold() for k in ("drink", "bean"))

    out = []
    for register, units in record["units"].items():
        for u in units.values():
            if u["venue"]["id"] == venue_id and u["entry"]["date"] == entry["date"] \
                    and u["entry"]["score"] == entry["score"] and poured(u["entry"]) == poured(entry):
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


def choose_venue(ask: Asker, record: dict, name: str, city: str, country: str,
                 search_on: bool = True) -> tuple[str, dict | None]:
    """The venue's id, and the new venue's fields when it is new."""
    venues = record["venues"]
    if not name:
        with completing(sorted({v["name"] for v in venues.values()})):
            name = ask("Venue", required=True)
    # Every venue of that name (in that city, when the note gives one), then
    # those named like it; never taken without asking, for a chain has many.
    same = [v for v in venues.values() if v["name"].casefold() == name.casefold()
            and (not city or v["city"].casefold() == city.casefold())]
    like = [v for v in venues.values() if v not in same
            and (name.casefold() in v["name"].casefold()
                 or difflib.SequenceMatcher(None, v["name"].casefold(), name.casefold()).ratio() > 0.75)]
    candidates = same + like
    if candidates:
        print(f"  In the record, for {name}" + (f", {city}" if city else "") + ":")
        for i, v in enumerate(candidates, 1):
            print(f"    {i}. {v['name']}, {v['city']}, {v['country']} ({v['id']})")
        while True:
            # Enter takes the one match only when nothing else is like it.
            default = "1" if len(same) == 1 and not like else ("" if like else "n")
            pick = ask("  Which, or n for a new venue", default, required=True).casefold()
            if pick.isdigit() and 1 <= int(pick) <= len(candidates):
                return candidates[int(pick) - 1]["id"], None
            if pick == "n":
                break
    print("  A new venue:")
    name = ask("  Name", name, required=True)
    city = ask("  City", city, required=True)
    country = ask("  Country", country, required=True)
    kind = ""
    while kind not in coffee.KINDS:
        kind = ask("  Kind (cafe or roaster)", "cafe")
    vid = ""
    while not (coffee.ID.match(vid) and vid not in venues and vid not in ("index", "trials", "methods")):
        if vid:
            print("  An id is lowercase words joined by hyphens, and not one in use.")
        base = f"{slug(name)}-{slug(city)}"
        free = next(c for c in [base] + [f"{base}-{n}" for n in range(2, 1000)] if c not in venues)
        vid = ask("  Id", free)
    coords, approximate = None, False
    if search_on:
        print("  Searching OpenStreetMap for it (its name, city and country are sent):")
        place = pick_place(ask, name, city, country)
        if place:
            coords, approximate = place
    else:
        while True:
            raw = ask("  Coordinates (lat, lon, or a map link; blank for none)")
            if not raw:
                break
            coords = coords_from(raw)
            if coords:
                break
            print("  Not coordinates.")
    return vid, {"id": vid, "kind": kind, "name": name, "city": city, "country": country,
                 "coords": coords, "approximate": approximate}


def gather(ask: Asker, record: dict, note: dict, today: datetime.date,
           search_on: bool = True) -> tuple[str, dict | None, dict]:
    """A note's venue and entry, asking for what it lacks."""
    places = sorted({(v["city"], v["country"]) for v in record["venues"].values()})
    name, city, country = split_venue(note.get("VENUE", ""), places)
    vid, new = choose_venue(ask, record, name, city, country, search_on)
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


# ---------------------------------------------------------------------------
# Locating: coordinates for the venues without them
# ---------------------------------------------------------------------------

def coords_text(coords: list[float]) -> str:
    return f"[{number(round(coords[0], 6))}, {number(round(coords[1], 6))}]"


def placing(venue_id: str, coords: list[float], approximate: bool):
    """The change that gives a venue its coordinates: its coords and
    approximate lines, if any, are taken out, and the new ones go just above
    its entries."""
    coords = [round(coords[0], 6), round(coords[1], 6)]

    def change(text: str, before: dict) -> tuple[str, dict]:
        root = yaml.compose(text)
        venues = value_node(root, "venues") if isinstance(root, yaml.MappingNode) else None
        item = next((v for v in (venues.value if isinstance(venues, yaml.SequenceNode) else [])
                     if isinstance(v, yaml.MappingNode)
                     and getattr(value_node(v, "id"), "value", None) == venue_id), None)
        if item is None:
            raise Refused(f"no venue {venue_id} in the record")
        lines = text.splitlines(keepends=True)
        drop, entries_at, indent = [], None, 0
        for k, v in item.value:
            if k.value in ("coords", "approximate"):
                last = v.end_mark.line - (1 if v.end_mark.column == 0 else 0)
                if last != k.start_mark.line:
                    raise Refused(f"{venue_id}: its {k.value} is not on one line")
                drop.append(k.start_mark.line)
            if k.value == "entries":
                entries_at, indent = k.start_mark.line, k.start_mark.column
        if entries_at is None:
            raise Refused(f"{venue_id}: no entries")
        new = [" " * indent + f"coords: {coords_text(coords)}\n"]
        if approximate:
            new.append(" " * indent + "approximate: true\n")
        at = entries_at - sum(1 for d in drop if d < entries_at)
        kept = [line for n, line in enumerate(lines) if n not in drop]
        after_text = "".join(kept[:at] + new + kept[at:])

        want = copy.deepcopy(before)
        for v in want.get("venues") or []:
            if v.get("id") == venue_id:
                v["coords"] = coords
                v.pop("approximate", None)
                if approximate:
                    v["approximate"] = True
        return after_text, want
    return change


_last_search = 0.0


def search(query: str, limit: int = 5) -> list[dict]:
    """OpenStreetMap's places for `query`, at most one search a second, as
    its usage policy asks."""
    import time
    import urllib.parse
    global _last_search
    wait = _last_search + 1.1 - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    url = SEARCH + "?" + urllib.parse.urlencode({"q": query, "format": "jsonv2", "limit": limit})
    try:
        return json.loads(fetch(url, {"Accept-Language": "en"})[1])
    finally:
        _last_search = time.monotonic()


def shorten(text: str, width: int = 88) -> str:
    return text if len(text) <= width else text[:width - 1].rstrip(", ") + "…"


def pick_place(ask: Asker, name: str, city: str, country: str, quit_: bool = False):
    """Coordinates for a venue, from OpenStreetMap's matches, the city's
    center, or a pasted link or pair: (coords, approximate), None to go
    without, or "quit"."""
    try:
        hits = search(f"{name}, {city}, {country}") or search(f"{name} {city}")
    except (OSError, ValueError) as err:
        print(f"  The search failed: {err}")
        hits = []
    for n, h in enumerate(hits, 1):
        kind = h.get("type", "")
        print(f"  {n}. {shorten(h.get('display_name', ''))}" + (f" ({kind})" if kind else ""))
    if not hits:
        print("  OpenStreetMap has nothing by that name there.")
    prompt = ("  Which number, c for the city's center, a map link or lat, lon; s to skip"
              + (", q to quit" if quit_ else ""))
    while True:
        answer = ask(prompt, "s")
        low = answer.casefold()
        if low == "q" and quit_:
            return "quit"
        if low == "s":
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(hits):
            hit = hits[int(answer) - 1]
            return [float(hit["lat"]), float(hit["lon"])], False
        if low == "c":
            try:
                center = search(f"{city}, {country}", limit=1)
            except (OSError, ValueError) as err:
                print(f"  The search failed: {err}")
                continue
            if center:
                return [float(center[0]["lat"]), float(center[0]["lon"])], True
            print("  OpenStreetMap has no such city.")
            continue
        coords = coords_from(answer)
        if coords:
            return coords, False
        print("  Not one of those.")


def locate(args, ask: Asker) -> int:
    try:
        record = coffee.check(coffee.load(args.data))
    except coffee.RecordError as err:
        print(f"coffee-add: the record is not sound, so nothing is located: {err}", file=sys.stderr)
        return 1
    todo = [v for v in record["venues"].values()
            if (v["coords"] is None or (args.approximate and v["approximate"]))
            and (not args.venue or v["id"] in args.venue)]
    if not todo:
        print("coffee-add: no venue to locate")
        return 0
    print(f"{len(todo)} venue{'s' if len(todo) != 1 else ''} to locate. Each search sends the venue's name, "
          "city and country to OpenStreetMap (nominatim.openstreetmap.org), one a second.")
    placed = 0
    try:
        for i, v in enumerate(todo, 1):
            print(f"\n{v['name']}, {v['city']}, {v['country']} ({i} of {len(todo)})")
            place = pick_place(ask, v["name"], v["city"], v["country"], quit_=True)
            if place == "quit":
                print(f"coffee-add: {placed} located")
                return 0
            coords, approximate = place if place else (None, False)
            if coords is None:
                continue
            shown = coords_text([round(c, 6) for c in coords]) + (" (the city's center)" if approximate else "")
            if args.dry_run:
                print(f"  Would place it at {shown}")
                continue
            try:
                add(args.data, v["id"], change=placing(v["id"], coords, approximate))
            except Refused as err:
                print(f"  Not placed: {err}; the record is as it was")
                continue
            placed += 1
            print(f"  Placed at {shown}.")
    except (EOFError, KeyboardInterrupt):
        print(f"\ncoffee-add: stopped; {placed} located")
        return 1
    if not args.dry_run:
        print(f"coffee-add: {placed} located")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("notes", nargs="?", help="a file of notes, or - for standard input")
    parser.add_argument("--clipboard", action="store_true", help="take the notes from the clipboard")
    parser.add_argument("--dry-run", action="store_true", help="show each entry; write nothing")
    parser.add_argument("--locate", action="store_true",
                        help="find coordinates for the venues without them, on OpenStreetMap")
    parser.add_argument("--approximate", action="store_true",
                        help="with --locate, also the venues placed at their city's center")
    parser.add_argument("--no-search", action="store_true",
                        help="for a new venue, ask for coordinates without searching OpenStreetMap")
    parser.add_argument("--venue", action="append", metavar="ID", help="with --locate, only this venue")
    parser.add_argument("--today", help=argparse.SUPPRESS)
    parser.add_argument("--data", type=Path, default=DATA, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
    if args.locate:
        return locate(args, Asker())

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
            vid, new, entry = gather(ask, record, note, today, not args.no_search)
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
