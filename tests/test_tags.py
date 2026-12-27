#!/usr/bin/env python3
"""The site's tags keep the shape decided in November 2026.

Every top-level tag is a portal (site.yaml's `portals`): a tag that is not
one gets a page whose "see also" lists every portal, unrelated to it, and
an essay whose tags name no portal was left off the Library. Research is
the one mode among the portals and stays flat: its only subtag is
`research/preprint`, a status, and subjects go under their own portals
(`mathematics/graph-theory`, not `research/graph-theory`).

The plan and its reasons are in the apocrypha vault, Passus/Site tags and
portals (2026-11-24). Nothing in the build fails on either rule, so this
suite reads the front matter of every page under content/ that ships and
fails instead. What ships is the generator's to say (`site list-unpublished`,
engine tools/unpublished.py): a draft flag in any spelling it takes, and a
draft series' or essay directory's whole contents, are withheld.

WRITING.md, the authoring manual, is held to the same: its front-matter
block is there to be copied, and it gave `nonfiction/philosophy` and
`research/epistemology` as example tags and listed two retired portals
among nine, of thirteen (audit 2026-12-24, X-3). Every tag in its YAML
examples keeps both rules, and its table of portals is site.yaml's.

Run with: ``make test`` (or ``python3 -m unittest tests.test_tags``).
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from tests._helpers import SITE_ROOT, load_tool, requires_cabal

try:
    import yaml
except ImportError:  # pragma: no cover - `make validate` requires .venv
    yaml = None

CONTENT = SITE_ROOT / "content"
front_matter = load_tool("front_matter.py")
unpublished = load_tool("unpublished.py")

# Research's subtags: statuses of a piece of research, not subjects.
RESEARCH_SUBTAGS = {"research/preprint"}


def tagged_pages(content=CONTENT):
    """(path under content/, its tags as written) for every page with tags
    that ships: not under content/drafts/, and not withheld by a production
    build (Drafts.hs), as the generator itself reports."""
    boundary = unpublished.load_boundary(content)
    pages = []
    for path in sorted(content.rglob("*.md")):
        rel = path.relative_to(content)
        if rel.parts[0] in ("drafts", "tag-meta") or unpublished.withheld(path, boundary):
            continue
        meta = front_matter.load(path.read_text(encoding="utf-8"))
        tags = meta.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        if tags:
            pages.append((rel.as_posix(), tags))
    return pages


@requires_cabal
@unittest.skipIf(yaml is None, "PyYAML is required (make validate uses .venv)")
class TagShape(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = yaml.safe_load((SITE_ROOT / "site.yaml").read_text(encoding="utf-8"))
        cls.portals = {p["tag"] for p in config["portals"]}
        cls.pages = tagged_pages()

    def test_there_are_tagged_pages(self):
        self.assertGreater(len(self.pages), 20)

    def test_every_top_level_tag_is_a_portal(self):
        stray = sorted({(rel, tag) for rel, tags in self.pages for tag in tags
                        if tag.split("/")[0] not in self.portals})
        self.assertEqual(stray, [], "tags whose top level is not a portal in site.yaml")

    def test_research_has_no_subjects_beneath_it(self):
        stray = sorted({(rel, tag) for rel, tags in self.pages for tag in tags
                        if tag.startswith("research/") and tag not in RESEARCH_SUBTAGS})
        self.assertEqual(stray, [], "subjects go under their own portal, not research/")


@unittest.skipIf(yaml is None, "PyYAML is required (make validate uses .venv)")
class WritingGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = yaml.safe_load((SITE_ROOT / "site.yaml").read_text(encoding="utf-8"))
        cls.portals = config["portals"]
        cls.guide = (SITE_ROOT / "WRITING.md").read_text(encoding="utf-8")

    def example_tags(self):
        """Every tag in a `tags:` list of the guide's YAML examples, with the
        line the list starts on."""
        found = []
        for block in re.finditer(r"^```yaml\n(.*?)^```", self.guide, re.S | re.M):
            line = self.guide.count("\n", 0, block.start(1)) + 1
            for lists in re.finditer(r"^tags:[^\n]*\n((?:[ \t]+-[^\n]*\n)+)", block.group(1), re.M):
                at = line + block.group(1).count("\n", 0, lists.start())
                found += [(at, tag) for tag in re.findall(r"^[ \t]+-[ \t]*([^\s#]+)", lists.group(1), re.M)]
        return found

    def test_its_example_tags_keep_the_rules(self):
        tags = self.example_tags()
        self.assertGreaterEqual(len(tags), 4, "the guide's tag examples were not found")
        portals = {p["tag"] for p in self.portals}
        stray = [(line, tag) for line, tag in tags
                 if tag.split("/")[0] not in portals
                 or (tag.startswith("research/") and tag not in RESEARCH_SUBTAGS)]
        self.assertEqual(stray, [], "WRITING.md (line, tag): not a portal's tag, or a subject under research/")

    def test_its_table_of_portals_is_site_yaml_s(self):
        section = self.guide[self.guide.index("\n## Tags\n"):]
        table = re.search(r"^\| Portal \| URL \|\n\|[-| ]+\|\n((?:\|[^\n]*\n)+)", section, re.M)
        self.assertIsNotNone(table, "the Tags section has no table of portals")
        listed = re.findall(r"^\| ([^|]+?) \| `([^`]+)` \|$", table.group(1), re.M)
        self.assertEqual(listed, [(p["name"], f"/{p['tag']}/") for p in self.portals])


@requires_cabal
class ShippedPages(unittest.TestCase):
    def test_what_a_production_build_withholds_is_not_checked(self):
        with tempfile.TemporaryDirectory(prefix="tag-shape-") as tmp:
            content = Path(tmp)
            pages = {
                "essays/quoted.md": 'title: Q\ndraft: "1"\ntags: [nowhere]',
                "photography/series/index.md": "title: S\ndraft: true\ntags: [nowhere]",
                "photography/series/frame.md": "title: F\ntags: [nowhere]",
                "essays/shipped.md": "title: P\ntags: [somewhere]",
            }
            for rel, front in pages.items():
                (content / rel).parent.mkdir(parents=True, exist_ok=True)
                (content / rel).write_text(f"---\n{front}\n---\n\nBody.\n", encoding="utf-8")
            self.assertEqual(tagged_pages(content), [("essays/shipped.md", ["somewhere"])])


if __name__ == "__main__":
    unittest.main()
