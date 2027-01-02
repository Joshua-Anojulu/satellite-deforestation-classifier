"""
Places that nobody chose, to try the kept layer on (docs/backbones.md, "A third test").

A box of 0.25 by 0.25 degrees is dropped anywhere on Earth between the latitudes of the northernmost and
the southernmost site of the study. It counts if Global Forest Watch has at least 3% of its squares as lost
from 2017 to 2024, which is true of every site of the study, and if it touches none of them. Most boxes
fall into the sea.

Run:  python -m deforestation.places 20     # the first twenty that count, in the order they were drawn
"""
import argparse
import io
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.windows import Window, bounds as window_bounds, from_bounds

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run as script OR as -m
from deforestation.download_open import METRES, grid
from deforestation.patchify import PATCH
from deforestation.run_all_sites import HEADLINE, STRIDE
from deforestation.sites import GFC_BASE, SITES
from deforestation.validate_gfw import build_reference

DRAWN = Path(__file__).resolve().parent / "places.json"
SIZE, LEAST, SEED = 0.25, 0.03, 2027
STUDY = [site["bbox"] for site in SITES.values()]             # with the one that was left out
SOUTH = min(site["bbox"]["south"] for site in SITES.values() if not site.get("exclude"))
NORTH = max(site["bbox"]["north"] for site in SITES.values() if not site.get("exclude"))


def tile(box):
    """The tile of the record that holds the box. They are ten degrees wide and named after their north-west corner."""
    north, west = math.ceil(box["north"] / 10) * 10, math.floor(box["west"] / 10) * 10
    if box["south"] < north - 10 or box["east"] > west + 10:
        raise ValueError("the box lies across two tiles of the record")
    return f"{abs(north):02d}{'N' if north >= 0 else 'S'}_{abs(west):03d}{'E' if west >= 0 else 'W'}"


def squares(box):
    """The grid that patchify.py would cut from a picture of the box, as a file that build_reference can read."""
    epsg, left, top, width, height = grid(box)
    lattice = from_origin(left, top, METRES, METRES)
    down, across = (range(0, pixels - PATCH + 1, STRIDE) for pixels in (height, width))
    place = [(r, c) for r in range(len(down)) for c in range(len(across))]
    bounds = [window_bounds(Window(across[c], down[r], PATCH, PATCH), lattice) for r, c in place]
    file = io.BytesIO()
    np.savez(file, grid_rc=place, geo_bounds=bounds, grid_shape=(len(down), len(across)), crs=f"EPSG:{epsg}")
    file.seek(0)
    return file


def share_lost(box):
    """The share of the box's squares that the record has as lost. 0 where so few pixels are that it can't be enough."""
    path = GFC_BASE.format(tile=tile(box))
    try:
        loss = rasterio.open(path)
    except rasterio.errors.RasterioIOError as no:
        if "404" in str(no):                         # the open sea has no tile
            return 0.0
        raise
    with loss:
        window = from_bounds(box["west"], box["south"], box["east"], box["north"], loss.transform)
        years = loss.read(1, window=window)
    if ((years > 16) & (years <= 24)).mean() < LEAST * HEADLINE / 4:       # a wide margin, and it saves most of the time
        return 0.0
    return float(build_reference(squares(box), path, 2016, 2024, min_loss_frac=HEADLINE).mean())


def touches(box, other):
    return not (box["east"] < other["west"] or other["east"] < box["west"] or box["north"] < other["south"] or other["north"] < box["south"])


def draw(seed=SEED):
    """Endless, in the order of the lot: (how many were drawn so far, box, share lost) for every box that counts."""
    luck, drawn, counted = random.Random(seed), 0, list(STUDY)
    while True:
        drawn += 1
        south, west = round(luck.uniform(SOUTH, NORTH - SIZE), 2), round(luck.uniform(-180, 180 - SIZE), 2)
        box = {"west": west, "south": south, "east": round(west + SIZE, 2), "north": round(south + SIZE, 2)}
        try:
            tile(box)
        except ValueError:
            continue
        if any(touches(box, other) for other in counted):
            continue
        share = share_lost(box)
        if share >= LEAST:
            counted.append(box)
            yield drawn, box, round(share, 4)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Draw places by lot.")
    ap.add_argument("count", type=int)
    lot, out = draw(), []
    for _ in range(ap.parse_args().count):
        drawn, box, share = next(lot)
        out.append({"number": drawn, "bbox": box, "share_lost": share, "gfc_tile": tile(box)})
        print(out[-1], flush=True)
    DRAWN.write_text("[\n " + ",\n ".join(json.dumps(one) for one in out) + "\n]\n")
