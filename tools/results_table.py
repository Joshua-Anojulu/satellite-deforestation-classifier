"""Read the committed result tables out of paper/results_summary.md.

The multi-site run writes multi_site_results.json next to the composites, which
are tens of gigabytes and live outside the repository, so that file is not
committed. The numbers it produced were copied into the Part 6 headline table of
paper/results_summary.md, and that table is the record this repository keeps.

The same page carries the two EuroSAT confusion matrices as count tables, read off
the committed figures in paper/figures/. Those are the one set of numbers the
repository can still check against its own evidence.

Everything downstream (the README figure, the consistency tests) reads the tables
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


# --- confusion matrices ----------------------------------------------------

CONFUSION_HEADINGS = {
    "rgb": "### Confusion matrix (counts) - RGB model",
    "ms": "### Confusion matrix (counts) - 13-band model",
}


class Confusion:
    """A 10x10 count matrix: rows are the true class, columns the predicted one."""

    __slots__ = ("classes", "counts")

    def __init__(self, classes: list[str], counts: list[list[int]]):
        self.classes = classes
        self.counts = counts

    @property
    def total(self) -> int:
        return sum(sum(row) for row in self.counts)

    @property
    def correct(self) -> int:
        return sum(self.counts[i][i] for i in range(len(self.classes)))

    @property
    def accuracy(self) -> float:
        return self.correct / self.total

    def support(self, name: str) -> int:
        """How many test images really belong to this class (its row sum)."""
        return sum(self.counts[self.classes.index(name)])

    def predicted(self, name: str) -> int:
        """How many test images were given this label (its column sum)."""
        j = self.classes.index(name)
        return sum(row[j] for row in self.counts)

    def recall(self, name: str) -> float:
        i = self.classes.index(name)
        return self.counts[i][i] / self.support(name)

    def f1(self, name: str) -> float:
        """2*TP / (support + predicted), which is the usual F1 written out."""
        i = self.classes.index(name)
        return 2 * self.counts[i][i] / (self.support(name) + self.predicted(name))

    def macro_f1(self) -> float:
        return mean(self.f1(c) for c in self.classes)

    def off_diagonal(self) -> list[tuple[int, str, str]]:
        """Every mistake as (count, true class, predicted class), biggest first."""
        out = [(self.counts[i][j], self.classes[i], self.classes[j])
               for i in range(len(self.classes))
               for j in range(len(self.classes))
               if i != j and self.counts[i][j]]
        return sorted(out, reverse=True)


def read_confusion(which: str = "rgb", path: Path = RESULTS_MD) -> Confusion:
    """Parse one of the two count matrices transcribed from the committed figures."""
    heading = CONFUSION_HEADINGS[which]
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.startswith(heading))
    except StopIteration:
        raise ValueError(f"No '{heading}' section in {path}") from None

    classes: list[str] = []
    counts: list[list[int]] = []
    for ln in lines[start + 1:]:
        ln = ln.strip()
        if not ln.startswith("|"):
            if counts:
                break
            continue
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if set("".join(cells)) <= set("- :"):      # the header underline
            continue
        if not classes:                            # the header row names the columns
            classes = cells[1:]
            continue
        counts.append([int(c) for c in cells[1:]])
        if cells[0] != classes[len(counts) - 1]:
            raise ValueError(
                f"Row {len(counts)} of the {which} matrix is {cells[0]!r} but column "
                f"{len(counts)} is {classes[len(counts) - 1]!r}; rows and columns must "
                "be in the same order")

    if len(counts) != len(classes):
        raise ValueError(f"The {which} matrix is {len(counts)}x{len(classes)}, not square")
    return Confusion(classes, counts)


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
