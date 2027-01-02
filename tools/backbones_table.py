"""The tables of docs/backbones.md, from the result files of a run.

    python -m tools.backbones_table collect scores/    # after the workflow "study": writes paper/backbones.json
    python -m tools.backbones_table                    # prints the tables from there

paper/backbones.json keeps counts for the forest and no scores: how many squares a classifier flagged, how
many of those were really lost, and how many were lost in all. Everything else follows by
arithmetic. For EuroSAT it keeps the share of the 2,700 test images that came out right.
tests/test_backbones_table.py does it all again and holds the page to it.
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
from deforestation.watch import BEST  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "paper" / "backbones.json"
PLACES = {"rondonia": "Rondônia", "sao_felix_xingu": "São Félix", "mato_grosso": "Mato Grosso", "riau_sumatra": "Riau",
          "tshopo_drc": "Tshopo", "mai_ndombe_drc": "Mai-Ndombe", "santa_cruz_bolivia": "Santa Cruz",
          "gran_chaco_paraguay": "Gran Chaco"}                      # in the order of the README
WAYS = {"cnn": "as it comes", "adabn": "with AdaBN", "taught": "taught the question"}
CLASSIFIERS = {"resnet50": "ResNet50, trained on EuroSAT", "resnet50_frozen": "ResNet50, frozen",
               "dinov2_small": "DINOv2 small, frozen", "dinov2_base": "DINOv2 base, frozen"}
TAUGHT = {"greenness": "greenness, no network", "colours": "colours, no network", "resnet50_frozen": "ResNet50, frozen",
          "dinov2_small": "DINOv2 small, frozen", "dinov2_base": "DINOv2 base, frozen"}
HEADS = {"study": "as in the study", "clear": "without the clouds", "eurosat": "in EuroSAT's light"}
LOT = {"place_14": "Maranhão, Brazil", "place_60": "western Amazon, Brazil", "place_126": "northern Minas Gerais, Brazil",
       "place_127": "southern Angola", "place_159": "Congo Basin", "place_160": "east coast of Madagascar",
       "place_197": "Madre de Dios, Peru", "place_220": "northern Mato Grosso, Brazil", "place_226": "foot of the Andes, Peru",
       "place_246": "central Angola", "place_256": "Central Kalimantan, Indonesia", "place_258": "Bahia, Brazil"}
RIVALS = {"dinov2_small": "the kept layer", "colours": "taught colours", "ndvi": "NDVI's rule",
          "ndvi, as in the study": "NDVI's rule, pictures as in the study"}
README = {"dinov2_small": "**this tool**", "colours": "the same layer on plain colours, without DINOv2", "ndvi": "NDVI, the usual greenness index",
          "ndvi, as in the study": "NDVI on the study's kind of pictures, at 11 of the places", "every square": "marking every square"}


def squares(site: str) -> int:
    *_, width, height = grid(SITES[site]["bbox"])
    across, down = (len(range(0, pixels - PATCH + 1, STRIDE)) for pixels in (width, height))
    return across * down


def f1(flagged: int, right: int, lost: int, all_: int = 0) -> float:
    return 2 * right / (flagged + lost) if flagged + lost else 0.0


def correlation(flagged: int, right: int, lost: int, all_: int) -> float:
    """Matthews' correlation between the flags and the losses. 1 is perfect. Guessing gets 0 however much was lost,
    and so does flagging every square, which F1 rewards the more was lost."""
    false, missed = flagged - right, lost - right
    quiet = all_ - flagged - missed
    below = sqrt(flagged * lost * (all_ - lost) * (all_ - flagged))
    return (right * quiet - false * missed) / below if below else 0.0


def collect(folder: Path) -> dict:
    """scores/<model>/<kind>/<site>.json as run_all_sites.py writes them, scores/taught-<features>/<kind>/<site>.json as
    learn_change.py does, scores/<model>/eurosat.json, and scores/places/<place>.json as watch.py does."""
    out = {"lost": {}, "eurosat": {}, "flagged": {}, "places": {}}
    share = f"{HEADLINE:.2f}"
    for path in sorted(folder.glob("*/eurosat.json")):
        told = json.loads(path.read_text())
        out["eurosat"][path.parent.name] = {"test_accuracy": round(told["test_accuracy"], 4), "test_images": 2700}
    for path in sorted(folder.glob("*/*/*.json")):
        model, kind, site = path.parts[-3], path.parts[-2], path.stem
        row = json.loads(path.read_text())
        for way in (way for way in (*WAYS, "ndvi") if way in row):
            name = "ndvi" if way == "ndvi" else f"{model.removeprefix('taught-')}, {WAYS[way]}"
            lost = row[way][share]["gfw_reference_cells"]
            assert out["lost"].setdefault(site, lost) == lost, f"{name} at {site} was held against another record"
            counts = [row[way][share]["model_detected_cells"], row[way][share]["true_positives"]]
            kept = out["flagged"].setdefault(kind, {}).setdefault(name, {})
            assert kept.setdefault(site, counts) == counts, f"{name} at {site} came out in two ways"
    for path in sorted(folder.glob("places/*.json")):
        row = json.loads(path.read_text())
        out["places"][path.stem] = {"squares": row["squares"], "lost": row[BEST]["gfw_reference_cells"], "flagged": {
            name: [row[name]["model_detected_cells"], row[name]["true_positives"]] for name in RIVALS if name in row},
            "smaller_losses": row["smaller_losses"]}
    return out


def scores(data: dict, kind: str, name: str, how=f1) -> dict[str, float]:
    """The score at each site."""
    lost = data["lost"]
    every = {site: [squares(site), lost[site]] for site in PLACES}
    counts = every if name == "every square" else data["flagged"][kind][name]
    return {site: how(*counts[site], lost[site], squares(site)) for site in PLACES}


def overall(data: dict, kind: str, name: str, how=f1) -> float:
    return mean(scores(data, kind, name, how).values())


def seeds(data: dict) -> list[str]:
    """The ResNet50s that were trained again, one for each seed."""
    return sorted(name for name in data["eurosat"] if name.startswith("resnet50-"))


def trained(data: dict, kind: str, way: str, how=f1) -> list[float]:
    """The mean over the sites for each of them, from the lowest to the highest."""
    return sorted(overall(data, kind, f"{seed}, {way}", how) for seed in seeds(data))


def cell(data, kind, model, way, how):
    if model != "resnet50":
        return f"{overall(data, kind, model + ', ' + way, how):.2f}"
    got = trained(data, kind, way, how)
    return f"{mean(got):.2f} ({got[0]:.2f} to {got[-1]:.2f})"


def table(head, rows):
    return "\n".join("| " + " | ".join(row) + " |" for row in ([*head], ["---"] * len(head), *rows))


def swapped(data, how=f1):
    """One row a classifier, one column a kind of pictures and a way to use it: the mean over the eight sites."""
    ways = ("as it comes", "with AdaBN")
    head = ["", *(f"{HEADS[kind]}, {way}" for kind in KINDS for way in ways)]
    rows = [[label, *(cell(data, kind, model, way, how) for kind in KINDS for way in ways)] for model, label in CLASSIFIERS.items()]
    rows[0][0] += f" ({len(seeds(data))} times)"
    ndvi, every = (["NDVI's rule", *(value for kind in KINDS for value in (f"{overall(data, kind, 'ndvi', how):.2f}", ""))],
                   ["every square called lost", *(value for kind in KINDS for value in (f"{overall(data, kind, 'every square', how):.2f}", ""))])
    return table(head, [*rows, ndvi, every])


def by_site(data, kind, names, how=f1):
    """One row a detector, one column a site. `names`: {what the data calls it: what the table calls it}."""
    rows = []
    for name, label in names.items():
        got = scores(data, kind, name, how)
        rows.append([label, *(f"{got[site]:.2f}" for site in PLACES), f"{mean(got.values()):.2f}"])
    return table(["", *PLACES.values(), "mean"], rows)


def taught(data, how=f1):
    names = {f"{name}, {WAYS['taught']}": label for name, label in TAUGHT.items()} | {"ndvi": "NDVI's rule, not taught"}
    return table(["", *HEADS.values()],
                 [[label, *(f"{overall(data, kind, name, how):.2f}" for kind in KINDS)] for name, label in names.items()])


def tried(data, place, name, how=f1):
    """The score of the kept layer or a rival at a place drawn by lot. None if there was no picture for it."""
    row = data["places"][place]
    if name == "every square":
        return how(row["squares"], row["lost"], row["lost"], row["squares"])
    return how(*row["flagged"][name], row["lost"], row["squares"]) if name in row["flagged"] else None


def drawn(data, how=f1):
    """One row a place, the mean over the twelve, and the ninth site of the study apart from them."""
    names = {**RIVALS, "every square": "every square"}

    def row(label, places):
        got = [[v for place in places if (v := tried(data, place, name, how)) is not None] for name in names]
        return [label, *(f"{mean(values):.2f}" if values else "" for values in got)]
    return table(["", *names.values()], [*(row(label, [place]) for place, label in LOT.items()), row("**mean of the twelve**", LOT),
                                         row("Kalimantan, the ninth site of the study", ["kalimantan"])])


def together(data, name):
    """(marked, marked and lost, lost) over the twelve places, or over those where there was a picture for it."""
    rows = [data["places"][place] for place in LOT]
    if name == "every square":
        return sum(row["squares"] for row in rows), *[sum(row["lost"] for row in rows)] * 2
    got = [(*row["flagged"][name], row["lost"]) for row in rows if name in row["flagged"]]
    return tuple(map(sum, zip(*got)))


def smaller(data, share):
    """Of 100 marks and of 100 squares in general, how many lost at least this share of their area, at all twelve places together."""
    rows = [data["places"][place] for place in LOT]
    marked, there = (sum(row["smaller_losses"][share][n] for row in rows) for n in (0, 1))
    return 100 * marked / sum(row["flagged"][BEST][0] for row in rows), 100 * there / sum(row["squares"] for row in rows)


def readme(data):
    """The table at the top of the README."""
    rows = []
    for name, label in README.items():
        marked, right, lost = together(data, name)
        scored = [v for place in LOT if (v := tried(data, place, name)) is not None]
        bold = "**" if name == "dinov2_small" else ""
        rows.append([label, *(f"{bold}{value}{bold}" for value in (f"{100 * right / lost:.0f}", f"{100 * right / marked:.0f}", f"{mean(scored):.2f}"))])
    return table(["", "finds, of 100 lost squares", "right, of 100 marks", "F1"], rows)


def page(data: dict) -> dict[str, str]:
    """Every table of docs/backbones.md, by name."""
    per_site = {f"{seed}, as it comes": f"ResNet50, seed {seed[-2:]}" for seed in seeds(data)}
    lessons = {f"{name}, {WAYS['taught']}": label for name, label in TAUGHT.items()}
    return {
        "swapped, F1": swapped(data),
        "swapped, correlation": swapped(data, correlation),
        "swapped, by site": by_site(data, "study", per_site | {"dinov2_small, as it comes": "DINOv2 small", "ndvi": "NDVI's rule",
                                                                "every square": "every square"}),
        "taught, F1": taught(data),
        "taught, correlation": taught(data, correlation),
        "taught, by site": by_site(data, "study", lessons | {"ndvi": "NDVI's rule, not taught"}),
        "drawn by lot": drawn(data),
        "with the infrared": by_site(data, "clear", {"dinov2_small, taught the question": "DINOv2 small",
                                                     "dinov2_small+colours, taught the question": "DINOv2 small and the colours"}),
    }


if __name__ == "__main__":
    if sys.argv[1:2] == ["collect"]:
        DATA.write_text(json.dumps(collect(Path(sys.argv[2])), indent=1) + "\n")
    for name, text in {**page(json.loads(DATA.read_text())), "README": readme(json.loads(DATA.read_text()))}.items():
        print(f"\n{name}\n\n{text}")
