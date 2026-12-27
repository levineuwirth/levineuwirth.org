#!/usr/bin/env python3
"""Front-matter values the build would silently drop or misrender.

The epistemic footer reads a dozen front-matter fields, and almost every one
fails soft. build/Marks.hs maps an unknown scope, novelty, practicality or
result-shape to Nothing, so a typo makes that row vanish; Contexts.dotsField
clamps an importance of 7 to five dots and drops a 0; a confidence of "85%"
leaves the trust score blank; an unknown peer-status is a line on stderr; a
history entry without a date disappears from the version history. And
`status` takes any string at all, which is how "Working system", a value the
colophon never defined, shipped on the Proof Broker essay until 2026-10-01.

None of these fail a build, so this suite reads the front matter of every
page under content/ (drafts excepted: they never ship) and fails instead.

Each vocabulary is read from where the site defines it rather than copied
here: status from the colophon, which is the published contract; the
orientation fields, peer-status and the words for a proof from the
generator, which prints its lists (`site shared-rules`). They were read
out of build/Marks.hs with a regular expression until 2026-12-27, which a
reformatting of that file would have broken (audit 2026-12-24, X-11).

Run with: ``make test`` (or ``python3 -m unittest tests.test_frontmatter``).
"""

from __future__ import annotations

import datetime
import json
import re
import subprocess
import unittest
from functools import lru_cache
from tests._helpers import SITE_ROOT, load_tool, requires_cabal, site_binary

try:
    import yaml
except ImportError:  # pragma: no cover - `make validate` requires .venv
    yaml = None

CONTENT = SITE_ROOT / "content"
COLOPHON = CONTENT / "colophon.md"


# Hakyll's split (a fence of three or more dashes, closed by as many dashes
# or dots), shared with the tools.
front_matter = load_tool("front_matter.py")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# The fields that only render inside the epistemic footer, which appears
# only when `status` is set (colophon, "Epistemic profile").
FOOTER_ONLY = (
    "confidence", "importance", "evidence", "scope", "novelty",
    "practicality", "result-shape", "confidence-history",
)

# The fields whose values the generator checks against a list (Marks.hs
# epistemicVocabulary; `stability` is computed, not written).
VOCABULARY_FIELDS = ("scope", "novelty", "practicality", "result-shape", "peer-status")


# ---------------------------------------------------------------------------
# Vocabularies, read from their definitions
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def shared_rules() -> dict:
    """The lists the generator shares with the tools (engine/build/Main.hs
    sharedRules)."""
    done = subprocess.run([str(site_binary()), "shared-rules"], cwd=SITE_ROOT,
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def vocabulary(field: str) -> list[str]:
    """The values the generator keeps for `field`."""
    return shared_rules()["epistemic-vocabulary"][field]


def proved() -> list[str]:
    """The words that opt a `confidence` out of a number, lowercase
    (Utils.isProvedConfidence)."""
    return shared_rules()["proved-confidence"]


def colophon_statuses() -> list[str]:
    """The italicised values in the colophon's **Status** definition."""
    text = COLOPHON.read_text(encoding="utf-8")
    m = re.search(r"^- \*\*Status\*\*[^:\n]*:\s*([^\n]*?\*)\.", text, re.M)
    if not m:
        raise AssertionError("colophon.md: no **Status** vocabulary line")
    return re.findall(r"\*([^*]+)\*", m.group(1))


# ---------------------------------------------------------------------------
# The corpus
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def published_front_matter() -> tuple[list[tuple[str, dict]], list[str]]:
    """(page, front matter) for every published Markdown page, plus any
    front matter that does not parse."""
    pages: list[tuple[str, dict]] = []
    unparsable: list[str] = []
    for path in sorted(CONTENT.rglob("*.md")):
        rel = path.relative_to(SITE_ROOT).as_posix()
        if "drafts" in path.relative_to(CONTENT).parts:
            continue
        try:
            pages.append((rel, front_matter.load(path.read_text(encoding="utf-8"))))
        except yaml.YAMLError as exc:
            unparsable.append(f"{rel}: {exc}".splitlines()[0])
    return pages, unparsable


def as_int(value) -> int | None:
    """An integer the way Hakyll's lookupString + readMaybe sees one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"\s*-?\d+\s*", value):
        return int(value)
    return None


def is_iso_date(value) -> bool:
    if isinstance(value, datetime.date):
        return True
    return isinstance(value, str) and bool(ISO_DATE_RE.match(value.strip()))


@unittest.skipIf(yaml is None, "PyYAML not installed — run `make venv`")
class FrontMatterTests(unittest.TestCase):
    """Every published page's front matter speaks the site's vocabulary."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.pages, cls.unparsable = published_front_matter()

    def assertNoViolations(self, violations: list[str], what: str) -> None:
        self.assertEqual(
            violations, [],
            f"{len(violations)} page(s) with {what}:\n  " + "\n  ".join(violations),
        )

    def values(self, key: str):
        for rel, meta in self.pages:
            if key in meta and meta[key] is not None:
                yield rel, meta[key]

    # -- the readers themselves -------------------------------------------

    def test_corpus_and_vocabularies_are_found(self) -> None:
        # A parser that silently finds nothing would pass every test below.
        self.assertGreater(len(self.pages), 100)
        self.assertIn("Working model", colophon_statuses())
        self.assertIn("Durable", colophon_statuses())

    @requires_cabal
    def test_the_generator_s_lists_are_found(self) -> None:
        for field in VOCABULARY_FIELDS:
            with self.subTest(field=field):
                self.assertGreaterEqual(len(vocabulary(field)), 3, field)
        self.assertIn("proved", proved())

    def test_front_matter_parses(self) -> None:
        self.assertNoViolations(self.unparsable, "front matter that is not YAML")

    # -- epistemic fields -------------------------------------------------

    def test_status_is_in_the_colophon_vocabulary(self) -> None:
        # Exact spelling: the footer prints the value verbatim.
        allowed = colophon_statuses()
        bad = [f"{rel}: status {v!r} (colophon: {', '.join(allowed)})"
               for rel, v in self.values("status") if v not in allowed]
        self.assertNoViolations(bad, "an undefined status")

    @requires_cabal
    def test_confidence_is_a_percentage_or_proved(self) -> None:
        bad = []
        for rel, v in self.values("confidence"):
            n = as_int(v)
            if n is None and not (isinstance(v, str) and v.strip().lower() in proved()):
                bad.append(f"{rel}: confidence {v!r}")
            elif n is not None and not 0 <= n <= 100:
                bad.append(f"{rel}: confidence {v!r} outside 0–100")
        self.assertNoViolations(bad, "an unreadable confidence")

    @requires_cabal
    def test_confidence_history_is_percentages_and_not_beside_proved(self) -> None:
        bad = []
        for rel, v in self.values("confidence-history"):
            if not isinstance(v, list) or not all(
                (n := as_int(x)) is not None and 0 <= n <= 100 for x in v
            ):
                bad.append(f"{rel}: confidence-history {v!r}")
        for rel, meta in self.pages:
            conf = meta.get("confidence")
            if (isinstance(conf, str) and conf.strip().lower() in proved()
                    and meta.get("confidence-history") is not None):
                # Contexts.confidenceTrendField ignores the history with a
                # warning nobody reads.
                bad.append(f"{rel}: confidence-history beside confidence: {conf}")
        self.assertNoViolations(bad, "a confidence history the trend cannot use")

    def test_importance_and_evidence_are_on_the_five_point_scale(self) -> None:
        bad = []
        for key in ("importance", "evidence"):
            for rel, v in self.values(key):
                n = as_int(v)
                if n is None or not 1 <= n <= 5:
                    bad.append(f"{rel}: {key} {v!r}")
        self.assertNoViolations(bad, "a dot value off the 1–5 scale")

    @requires_cabal
    def test_orientation_fields_use_the_build_vocabulary(self) -> None:
        bad = []
        for key in VOCABULARY_FIELDS:
            allowed = vocabulary(key)
            for rel, v in self.values(key):
                # Marks.validate trims and lowercases before matching.
                if not isinstance(v, str) or v.strip().lower() not in allowed:
                    bad.append(f"{rel}: {key} {v!r} (one of: {', '.join(allowed)})")
        self.assertNoViolations(bad, "a value the build drops")

    def test_footer_fields_have_a_status_to_render_in(self) -> None:
        bad = []
        for rel, meta in self.pages:
            if meta.get("status") is None:
                orphans = [k for k in FOOTER_ONLY if meta.get(k) is not None]
                if orphans:
                    bad.append(f"{rel}: {', '.join(orphans)} without a status")
        self.assertNoViolations(bad, "epistemic fields that never render")

    # -- version history --------------------------------------------------

    def test_history_entries_carry_iso_dates(self) -> None:
        # Stability.parseFmHistory drops an entry without a date.
        bad = []
        for rel, v in self.values("history"):
            if not isinstance(v, list):
                bad.append(f"{rel}: history is a {type(v).__name__}, not a list")
                continue
            for entry in v:
                if not isinstance(entry, dict) or not is_iso_date(entry.get("date")):
                    bad.append(f"{rel}: history entry {entry!r}")
                elif entry.get("note") is not None and not isinstance(entry["note"], str):
                    bad.append(f"{rel}: history note {entry['note']!r} is not text")
        self.assertNoViolations(bad, "history entries the build drops")

    def test_revised_is_a_date_or_dated_entries(self) -> None:
        # Contexts.getRevisions accepts a bare date or a list of
        # {date, note}; anything else is dropped without a word.
        bad = []
        for rel, v in self.values("revised"):
            if is_iso_date(v):
                continue
            if not isinstance(v, list):
                bad.append(f"{rel}: revised {v!r}")
                continue
            for entry in v:
                if not isinstance(entry, dict) or not is_iso_date(entry.get("date")):
                    bad.append(f"{rel}: revised entry {entry!r}")
        self.assertNoViolations(bad, "revisions the build drops")

    @requires_cabal
    def test_draft_flags_are_ones_the_build_reads(self) -> None:
        # build/Drafts.hs withholds any page whose `draft:` is true (YAML
        # true, or a true spelling of Utils.boolSpellings) and publishes it
        # otherwise. A value it does not read as either — `draft: maybe`,
        # `draft: [x]` — would publish the page while looking like it holds
        # it back (audit C06).
        spellings = shared_rules()["boolean-spellings"]
        truthy, falsy = set(spellings["true"]), set(spellings["false"])
        bad = []
        for rel, value in self.values("draft"):
            if isinstance(value, bool):
                continue
            if isinstance(value, int) and value in (0, 1):
                continue
            if isinstance(value, str) and "".join(value.split()).lower() in truthy | falsy:
                continue
            bad.append(f"{rel}: draft: {value!r} is neither true nor false to the build")
        self.assertNoViolations(bad, "a draft flag the build cannot read")

if __name__ == "__main__":
    unittest.main()
