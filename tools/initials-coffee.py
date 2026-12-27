#!/usr/bin/env python3
"""Draw static/initials/coffee/: a capital with a coffee branch through it.

The compendium's introduction opens with it (initials: in the front matter
tools/coffee.py writes; see the engine's docs/marks.md 2.6). One letter is drawn,
W, for that is what the introduction opens with; any other keeps the
stylesheet's dropcap. The capital is Spectral's, its outline as
initials/logos-hand/W.svg has it. The branch is a curve with nodes on it, each
bearing a pair of leaves and three cherries, and it passes before the letter's
stems and behind one. What is in front is cut clear of what it crosses with
masks, not painted over in the page's color, so the drawing sits on any ground.

    python3 tools/initials-coffee.py
"""

from __future__ import annotations

import math
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "static/initials/coffee/W.svg"

# Font units, y down: the cap line at 0, the baseline at 660.
LETTER = ("M259 665 75 52 0 16V0H254V16L169 53L294 486H299L472 -5H509L686 486H692L815 54L730 16V0H951V16"
          "L884 53L698 665H663L481 175H476L294 665Z")
VIEW = "-25 0 1072 660"
AREA = 'x="-160" y="-120" width="1300" height="920"'

BRANCH = [(-85, 640), (5, 540), (100, 400), (222, 300), (350, 290), (450, 350),
          (545, 430), (650, 410), (745, 310), (840, 235), (915, 190), (968, 120)]
# Where along the branch the leaves and cherries are, and the leaves' length.
NODES = [(0.122, 176), (0.345, 196), (0.63, 196), (0.835, 170)]
# The part of the branch that passes behind the letter.
BEHIND = (0.425, 0.58)
CHERRY = 35
CLUSTER = [(-33, -20), (33, -26), (4, 35)]

INK = 'fill="url(#initial-ink)"'
GROWN = 'class="initial-ink initial-growth"'


def n(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def spline(points: list, steps: int = 24) -> list:
    """The Catmull-Rom curve through the points."""
    ends = [points[0], *points, points[-1]]
    out = []
    for p0, p1, p2, p3 in zip(ends, ends[1:], ends[2:], ends[3:]):
        for k in range(steps):
            t = k / steps
            out.append(tuple(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                                    + (3 * b - a - 3 * c + d) * t ** 3)
                             for a, b, c, d in zip(p0, p1, p2, p3)))
    return [*out, points[-1]]


CURVE = spline(BRANCH)
LENGTHS = [0.0]
for _a, _b in zip(CURVE, CURVE[1:]):
    LENGTHS.append(LENGTHS[-1] + math.dist(_a, _b))


def at(share: float) -> tuple[float, float, float]:
    """The point a share of the way along the branch, and its heading."""
    s = share * LENGTHS[-1]
    i = max(1, next((j for j, length in enumerate(LENGTHS) if length >= s), len(LENGTHS) - 1))
    (ax, ay), (bx, by) = CURVE[i - 1], CURVE[i]
    u = (s - LENGTHS[i - 1]) / (LENGTHS[i] - LENGTHS[i - 1])
    return ax + u * (bx - ax), ay + u * (by - ay), math.atan2(by - ay, bx - ax)


def leaf(x: float, y: float, heading: float, length: float, width: float) -> tuple[str, str]:
    """A leaf's outline, drawn to a drip tip, and its veins."""
    c, s = math.cos(heading), math.sin(heading)

    def q(u: float, v: float) -> str:
        return f"{n(x + length * u * c - width * v * s)},{n(y + length * u * s + width * v * c)}"

    outline = (f"M{q(0, 0)}C{q(.12, .34)} {q(.3, .56)} {q(.5, .5)}S{q(.8, .16)} {q(1, .04)}"
               f"C{q(.84, -.12)} {q(.7, -.42)} {q(.46, -.5)}S{q(.1, -.3)} {q(0, 0)}Z")
    veins = f"M{q(.06, 0)}Q{q(.5, .05)} {q(.88, .02)}"
    for u in (.34, .56):
        h = .33 * (1 - abs(u - .4))
        for side in (h, -h):
            veins += f"M{q(u, .02)}Q{q(u + .07, side * .7)} {q(u + .15, side)}"
    return outline, veins


def stem(start: float, end: float) -> str:
    pts = [at(start + (end - start) * k / 30)[:2] for k in range(31)]
    return "M" + "L".join(f"{n(x)},{n(y)}" for x, y in pts)


def draw() -> str:
    leaves, cherries = [], []
    for share, length in NODES:
        x, y, a = at(share)
        leaves += [(leaf(x, y, a + turn, length, length * .5), .3 + share * .9) for turn in (.95, -.95)]
        c, s = math.cos(a), math.sin(a)
        cherries += [(x + dx * c - dy * s, y + dx * s + dy * c, .55 + share * .9) for dx, dy in CLUSTER]
    x, y, a = at(.995)
    leaves.append((leaf(x, y, a, 105, 56), 1.2))
    x, y, _ = at(.95)
    leaves += [(leaf(x, y, a + turn, 84, 46), 1.15) for turn in (.85, -.85)]

    def grown(start: float, end: float) -> str:
        return (f'<path class="initial-cut initial-growth" pathLength="1" style="--t:{.2 + start * .9:.2f}s;'
                f'--d:{(end - start) * .9:.2f}s" fill="none" stroke="url(#initial-ink)" stroke-width="13" '
                f'stroke-linecap="round" d="{stem(start, end)}"/>')

    before = [(0, BEHIND[0]), (BEHIND[1], 1)]
    front = "".join(grown(*part) for part in before)
    front += "".join(f'<path {GROWN} style="--t:{t:.2f}s;--d:.35s" {INK} d="{d}"/>' for (d, _), t in leaves)
    front += "".join(f'<circle {GROWN} style="--t:{t:.2f}s;--d:.35s" {INK} cx="{n(x)}" cy="{n(y)}" r="{CHERRY}"/>'
                     for x, y, t in cherries)
    # What is in front, its edge widened: cut from the letter.
    clear = "".join(f'<path fill="none" stroke-width="36" d="{stem(*part)}"/>' for part in before)
    clear += "".join(f'<path d="{d}"/>' for (d, _), _t in leaves)
    clear += "".join(f'<circle cx="{n(x)}" cy="{n(y)}" r="{CHERRY}"/>' for x, y, _t in cherries)
    # The veins, each cherry's edge, and the navel at its end: cut from the front.
    lines = ('<g fill="none" stroke="#000" stroke-width="8" stroke-linecap="round">'
             + "".join(f'<path d="{v}"/>' for (_, v), _t in leaves) + "</g>")
    for x, y, _t in cherries:
        lines += (f'<circle cx="{n(x)}" cy="{n(y)}" r="{CHERRY + 5}"/>'
                  f'<circle cx="{n(x)}" cy="{n(y)}" r="{CHERRY - 2}" fill="#fff"/>'
                  f'<circle cx="{n(x + 9)}" cy="{n(y - 9)}" r="8.5"/>')

    def mask(name: str, body: str) -> str:
        return f'<mask id="{name}" maskUnits="userSpaceOnUse" {AREA}><rect {AREA} fill="#fff"/>{body}</mask>'

    halo = 'fill="#000" stroke="#000" stroke-width="20" stroke-linejoin="round"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{VIEW}" focusable="false">'
        "<!-- W in a coffee branch: Spectral's capital (The Spectral Project Authors; SIL Open Font License "
        "1.1), with a branch drawn through it by tools/initials-coffee.py. -->"
        '<defs><linearGradient id="initial-ink" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="951" y2="660">'
        '<stop offset="0" style="stop-color:var(--initial-ink-lo, currentColor)"/>'
        '<stop offset="1" style="stop-color:var(--initial-ink-hi, currentColor)"/></linearGradient>'
        + mask("coffee-letter", f"<g {halo}>{clear}</g>")
        + mask("coffee-behind", f'<path {halo} d="{LETTER}"/>')
        + mask("coffee-front", lines)
        + "</defs>"
        f'<g mask="url(#coffee-behind)">{grown(*BEHIND)}</g>'
        '<g mask="url(#coffee-letter)">'
        '<path class="initial-cut" pathLength="1" style="--t:0s;--d:0.6s" fill="none" '
        f'stroke="url(#initial-ink)" stroke-width="0.6" d="{LETTER}"/>'
        f'<path class="initial-ink" style="--t:0s;--d:0.45s" {INK} d="{LETTER}"/></g>'
        f'<g mask="url(#coffee-front)">{front}</g></svg>\n')


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(draw(), encoding="utf-8")
    print(f"initials-coffee: {OUT.name}, {OUT.stat().st_size} bytes")
