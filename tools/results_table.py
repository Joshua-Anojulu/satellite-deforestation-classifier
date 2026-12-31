"""Read the per-site results table out of paper/results_summary.md.

The multi-site run writes multi_site_results.json next to the composites, which
are tens of gigabytes and live outside the repository, so that file is not
committed. The numbers it produced were copied into the Part 6 headline table of
paper/results_summary.md, and that table is the record this repository keeps.

Everything downstream (the README figure, the consistency tests) reads the table
through this module, so there is one source for the numbers and a test can prove
the README agrees with it.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_MD = REPO_ROOT / "paper" / "results_summary.md"

METHODS = ("cnn", "adabn", "ndvi")

# The table sits under this heading in paper/results_summary.md.
_HEADING = "### Headline table"
_CELL = re.compile(r"(-?\d+\.\d+)\s*\[\s*(-?\d+\.\d+)\s*-\s*(-?\d+\.\d+)\s*\]")


class Site:
    """One study area: its F1 and 95% bootstrap CI under each of the three detectors."""

    __slots__ = ("name", "biome", "f1", "ci")

    def __init__(self, name: str, biome: str, f1: dict, ci: dict):
        self.name = name
        self.biome = biome
        self.f1 = f1
        self.ci = ci

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Site({self.name!r}, {self.f1!r})"


def read_sites(path: Path = RESULTS_MD) -> list[Site]:
    """Parse the Part 6 headline table. Returns one Site per row, in table order."""
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.startswith(_HEADING))
    except StopIteration:
        raise ValueError(f"No '{_HEADING}' section in {path}") from None

    sites: list[Site] = []
    seen_header = False
    for ln in lines[start + 1:]:
        ln = ln.strip()
        if not ln.startswith("|"):
            # A blank line or prose after the first row ends the table. Before the
            # table starts, keep looking.
            if sites:
                break
            continue
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if len(cells) != 5:
            continue
        if set(cells[0]) <= set("- ") or cells[0].lower() == "site":
            seen_header = True
            continue
        if not seen_header:
            continue
        f1: dict[str, float] = {}
        ci: dict[str, tuple[float, float]] = {}
        for method, cell in zip(METHODS, cells[2:]):
            m = _CELL.search(cell)
            if not m:
                raise ValueError(f"Cannot read '{cell}' in row {cells[0]!r} of {path}")
            f1[method] = float(m.group(1))
            ci[method] = (float(m.group(2)), float(m.group(3)))
        sites.append(Site(cells[0], cells[1], f1, ci))

    if not sites:
        raise ValueError(f"Found the heading but no table rows in {path}")
    return sites


def mean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs)


def sample_sd(xs) -> float:
    """Sample standard deviation (n-1), matching what run_all_sites reports."""
    xs = list(xs)
    n = len(xs)
    if n < 2:
        return 0.0
    m = mean(xs)
    return (sum((x - m) ** 2 for x in xs) / (n - 1)) ** 0.5
