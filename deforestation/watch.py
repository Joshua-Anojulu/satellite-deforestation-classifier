"""
Where was forest lost? For any box between the tropics, without an account and without a graphics card.

    python -m deforestation.watch -63.10 -10.00 -62.85 -9.78          # west south east north

It fetches the pictures of two dry seasons (June to September 2016 and 2024), takes the clouds out, lets a
frozen DINOv2 look at every square and asks the one layer that was taught at the eight sites of the study.
It writes a picture and the flagged squares as GeoJSON, next to the composites.

Run:  python -m deforestation.watch --places     # the third test of docs/backbones.md, on the places drawn by lot
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import transform_geom

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run as script OR as -m
from deforestation import learn_change, ndvi_baseline
from deforestation.download_open import METRES, download
from deforestation.download_sites import PERIOD_A, PERIOD_B
from deforestation.patchify import PATCH
from deforestation.places import DRAWN
from deforestation.run_all_sites import HEADLINE, SITES_DIR, STRIDE, folder
from deforestation.sites import SITES
from deforestation.validate_gfw import score

BEST = "dinov2_small"


def fetch(key):
    """Both pictures of a place, without the clouds. Returns the larger of the two shares that no day saw."""
    SITES_DIR.mkdir(parents=True, exist_ok=True)
    empty = []
    for period, tag in ((PERIOD_A, "2016"), (PERIOD_B, "2024")):
        if not (SITES_DIR / f"{key}_{tag}.json").exists():           # written last, so the picture is whole
            download(key, period, tag, SITES_DIR, "clear")
        with rasterio.open(SITES_DIR / f"{key}_{tag}.tif") as scene:
            empty.append(float((scene.read(1) == 0).mean()))
    return max(empty)


def ask(key, name, work):
    """Which squares of a place the kept layer calls lost, and where they lie on the grid."""
    features, layer, limit = learn_change.read(name)
    seen = learn_change.gather(features, key, work)
    return layer.says(seen["sides"]) >= limit, seen["place"]


def union(flags, place):
    """The flagged squares as a map of cells half as wide, because they overlap by half."""
    cells = np.zeros(place.max(0) + 2, bool)
    for r, c in place[flags]:
        cells[r:r + 2, c:c + 2] = True
    return cells


def outline(key, flags, place):
    """The flagged squares as GeoJSON, in longitude and latitude."""
    with rasterio.open(SITES_DIR / f"{key}_2024.tif") as scene:
        left, top, crs = scene.transform.c, scene.transform.f, scene.crs
    shapes = []
    for r, c in place[flags].tolist():
        x, y, side = left + c * STRIDE * METRES, top - r * STRIDE * METRES, PATCH * METRES
        square = {"type": "Polygon", "coordinates": [[(x, y), (x, y - side), (x + side, y - side), (x + side, y), (x, y)]]}
        shapes.append({"type": "Feature", "properties": {}, "geometry": transform_geom(crs, "EPSG:4326", square, precision=6)})
    return {"type": "FeatureCollection", "features": shapes}


def paint(key, cells, width=900):
    """Both pictures side by side in true colours, the flagged part of the second one under a tint."""
    from PIL import Image
    bands = []
    for year in (2016, 2024):
        with rasterio.open(SITES_DIR / f"{key}_{year}.tif") as scene:
            bands.append(scene.read([1, 2, 3]).astype(np.float32))
    low, high = (np.percentile(np.stack(bands), share, axis=(0, 2, 3))[:, None, None] for share in (1, 99))
    first, second = ((255 * np.clip((b - low) / (high - low), 0, 1) ** 0.8).astype(np.uint8).transpose(1, 2, 0) for b in bands)
    mask = np.zeros(second.shape[:2], bool)
    fine = cells.repeat(STRIDE, 0).repeat(STRIDE, 1)[:mask.shape[0], :mask.shape[1]]
    mask[:fine.shape[0], :fine.shape[1]] = fine
    inside = mask.copy()
    for axis in (0, 1):                              # only the rim gets the full colour
        for step in (-8, 8):
            inside &= np.roll(mask, step, axis)
    shown = second.astype(np.float32)
    shown[mask] = 0.75 * shown[mask] + 0.25 * np.array([238, 60, 130])
    shown[mask & ~inside] = (238, 60, 130)
    size = width, round(width * mask.shape[0] / mask.shape[1])
    sides = [Image.fromarray(a.astype(np.uint8)).resize(size, Image.LANCZOS) for a in (first, second, shown)]
    out = Image.new("RGB", (3 * width + 40, size[1]), "white")
    for n, side in enumerate(sides):
        out.paste(side, (n * (width + 20), 0))
    return out


def look_at(box):
    key = "_".join(f"{v:g}" for v in box)
    SITES[key] = {"bbox": dict(zip(("west", "south", "east", "north"), box)), "biome": "asked for"}
    work = folder("watch")
    work.mkdir(parents=True, exist_ok=True)
    fetch(key)
    flags, place = ask(key, BEST, work)
    cells = union(flags, place)
    (work / f"{key}.geojson").write_text(json.dumps(outline(key, flags, place)))
    paint(key, cells).save(work / f"{key}.png")
    area = (STRIDE * METRES / 1000) ** 2
    print(f"{flags.sum()} of {len(flags)} squares are flagged, {cells.sum() * area:.0f} of {cells.size * area:.0f} square kilometres")
    print(f"picture and map: {work / key}.png and .geojson")


def try_places(names):
    """The layer and its rivals at places where none of them has been, against the record."""
    work, results = folder("places"), {}
    work.mkdir(parents=True, exist_ok=True)
    for key in names:
        try:
            empty = fetch(key)
        except RuntimeError as no:                   # not one scene in one of the two years
            empty = str(no)
        if isinstance(empty, str) or empty > 0.01:
            print("PLACE", key, json.dumps({"no_picture": empty}), flush=True)
            continue
        flags = {name: ask(key, name, work) for name in (BEST, "colours")}
        place = flags[BEST][1]
        ndvi_baseline.baseline(str(SITES_DIR / f"{key}_2016.tif"), str(SITES_DIR / f"{key}_2024.tif"), str(work / f"{key}_ndvi.npz"))
        flags["ndvi"] = np.load(work / f"{key}_ndvi.npz")["change"][place[:, 0], place[:, 1]], place
        lost = learn_change.record(key, work, place)
        results[key] = {"squares": len(lost), **{name: score(said, lost, 2016, 2024, HEADLINE) for name, (said, _) in flags.items()}}
        print("PLACE", key, json.dumps(results[key]), flush=True)
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Show where forest was lost between 2016 and 2024.")
    ap.add_argument("box", type=float, nargs="*", help="west south east north, in degrees")
    ap.add_argument("--places", nargs="*", help="Try the kept layer on these places of places.json, or on a site of the study.")
    args = ap.parse_args()
    if args.places is not None:
        drawn = {f"place_{one['number']}": {"bbox": one["bbox"], "gfc_tile": one["gfc_tile"], "biome": "drawn by lot"}
                 for one in json.loads(DRAWN.read_text())}
        SITES.update(drawn)
        try_places([n if n in SITES else f"place_{n}" for n in args.places] or drawn)
    elif len(args.box) == 4:
        look_at(args.box)
    else:
        ap.error("four numbers are needed: west south east north")
