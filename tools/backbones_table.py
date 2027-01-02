"""The comparison of docs/backbones.md, from the result files of a run to the tables.

    python -m tools.backbones_table collect scores/    # after the workflow "study": writes paper/backbones.json
    python -m tools.backbones_table                    # prints the tables from there

paper/backbones.json keeps counts and no scores: how many squares a classifier flagged, how
many of those were really lost, and how many were lost in all. Everything else follows by
arithmetic, so anybody can do it again, and tests/test_backbones_table.py does.
"""
from __future__ import annotations

import json
import sys
from math import sqrt
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deforestation.download_open import KINDS, grid  # noqa: E402
from deforestation.patchify import PATCH  # noqa: E402
from deforestation.run_all_sites import HEADLINE, STRIDE  # noqa: E402
from deforestation.sites import SITES  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "paper" / "backbones.json"
PLACES = [key for key in SITES if not SITES[key].get("exclude")]
WAYS = {"cnn": "as it comes", "adabn": "with AdaBN", "taught": "taught the question"}


def squares(site: str) -> int:
    *_, width, height = grid(SITES[site]["bbox"])
    across, down = (len(range(0, pixels - PATCH + 1, STRIDE)) for pixels in (width, height))
    return across * down


def f1(flagged: int, right: int, lost: int) -> float:
    return 2 * right / (flagged + lost) if flagged + lost else 0.0


def correlation(flagged: int, right: int, lost: int, all_: int) -> float:
    """Matthews' correlation between the flags and the losses. 1 is perfect. Guessing gets 0 however much was lost,
    and so does flagging every square, which F1 rewards the more was lost."""
    false, missed = flagged - right, lost - right
    quiet = all_ - flagged - missed
    below = sqrt(flagged * lost * (all_ - lost) * (all_ - flagged))
    return (right * quiet - false * missed) / below if below else 0.0


def collect(folder: Path) -> dict:
    """scores/<model>/<kind>/<site>.json, as run_all_sites.py and learn_change.py write them, and scores/<model>/eurosat.json."""
    out = {"lost": {}, "eurosat": {}, "flagged": {}}
    share = f"{HEADLINE:.2f}"
    for path in sorted(folder.glob("*/eurosat.json")):
        told = json.loads(path.read_text())
        out["eurosat"][path.parent.name] = {"test_accuracy": round(told["test_accuracy"], 4), "test_images": 2700}
    for path in sorted(folder.glob("*/*/*.json")):
        model, kind, site = path.parts[-3], path.parts[-2], path.stem
        row = json.loads(path.read_text())
        for way in (way for way in (*WAYS, "ndvi") if way in row):
            name = "ndvi" if way == "ndvi" else f"{model}, {WAYS[way]}"
            lost = row[way][share]["gfw_reference_cells"]
            assert out["lost"].setdefault(site, lost) == lost, f"{name} at {site} was held against another record"
            counts = [row[way][share]["model_detected_cells"], row[way][share]["true_positives"]]
            kept = out["flagged"].setdefault(kind, {}).setdefault(name, {})
            assert kept.setdefault(site, counts) == counts, f"{name} at {site} came out in two ways"
    return out


def scores(data: dict, kind: str, name: str, how=f1) -> dict[str, float]:
    lost = data["lost"]
    if name == "every square":
        counts = {site: [squares(site), lost[site]] for site in PLACES}
    else:
        counts = data["flagged"][kind][name]
    more = (lambda site: ()) if how is f1 else (lambda site: (squares(site),))
    return {site: how(*counts[site], lost[site], *more(site)) for site in PLACES if site in counts}


def table(data: dict, kind: str, how=f1) -> str:
    names = ["every square", *data["flagged"][kind]]
    rows = ["| | " + " | ".join(SITE for SITE in PLACES) + " | mean |", "|---" * (len(PLACES) + 2) + "|"]
    for name in names:
        got = scores(data, kind, name, how)
        cells = [f"{got[site]:.3f}" if site in got else "" for site in PLACES]
        rows.append(f"| {name} | " + " | ".join(cells) + f" | {mean(got.values()):.3f} |" if got else f"| {name} |")
    return "\n".join(rows)


if __name__ == "__main__":
    if sys.argv[1:2] == ["collect"]:
        DATA.write_text(json.dumps(collect(Path(sys.argv[2])), indent=1) + "\n")
    told = json.loads(DATA.read_text())
    for kind in KINDS:
        if kind in told["flagged"]:
            print(f"\nF1 on the pictures \"{kind}\"\n{table(told, kind)}\n\nCorrelation\n{table(told, kind, correlation)}")
