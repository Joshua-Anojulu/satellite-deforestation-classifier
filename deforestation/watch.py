"""
Where was forest lost? For a box in the tropics, without an account and without a graphics card.

    python -m deforestation.watch -63.10 -10.00 -62.85 -9.78          # west south east north

It fetches the pictures from June to September 2016 and 2024, takes the clouds out, lets a frozen DINOv2 look
at every square and asks the one layer that was taught at the eight sites of the study. It writes a picture, and
the marked squares as GeoJSON, into data/deforestation/multi/watch.

Run:  python -m deforestation.watch --places     # the third test of docs/backbones.md, on the first twelve places of the lot
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import transform_geom

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run as script OR as -m
from deforestation import learn_change, ndvi_baseline
from deforestation.download_open import METRES, NoScene, download, there
from deforestation.download_sites import PERIOD_A, PERIOD_B
from deforestation.patchify import PATCH
from deforestation.places import DRAWN, NORTH, SOUTH
from deforestation.run_all_sites import HEADLINE, SITES_DIR, STRIDE, folder
from deforestation.sites import SITES
from deforestation.validate_gfw import score

BEST = "dinov2_small"
SMALLER = (0.01, 0.05, 0.10)               # a square counts as lost from a quarter on. How many marks have at least this much?
LEAST, MOST, TRIED = 0.1, 0.3, 12          # degrees a side may have, and how many places of the lot the third test takes
HOLE = 0.1                                 # a square with more of it missing in one of the pictures isn't judged
TINT, RIM = (238, 60, 130), 8              # the colour of what is flagged, and how many pixels of its edge are solid


def fetch(key, where=None, kind="clear"):
    """Both pictures of a place, without the clouds. Returns the larger of the two shares that no day saw."""
    where = where or SITES_DIR
    where.mkdir(parents=True, exist_ok=True)
    empty = []
    for period, tag in ((PERIOD_A, "2016"), (PERIOD_B, "2024")):
        if not there(key, tag, where, kind):
            download(key, period, tag, where, kind)
        with rasterio.open(where / f"{key}_{tag}.tif") as scene:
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


def paint(key, flagged, width=900, across=3, gap=16):
    """Both pictures in true colours, and after them the second one again for every map of flagged cells, tinted there.
    `flagged`: {what to write on the panel: the map}."""
    from PIL import Image, ImageDraw, ImageFont
    bands = []
    for year in (2016, 2024):
        with rasterio.open(SITES_DIR / f"{key}_{year}.tif") as scene:
            bands.append(scene.read([1, 2, 3]).astype(np.float32))
    low, high = (np.percentile(np.stack(bands), share, axis=(0, 2, 3))[:, None, None] for share in (1, 99))
    sides = [(255 * np.clip((b - low) / (high - low), 0, 1) ** 0.8).transpose(1, 2, 0) for b in bands]
    for cells in flagged.values():
        mask = np.zeros(sides[1].shape[:2], bool)
        fine = cells.repeat(STRIDE, 0).repeat(STRIDE, 1)
        mask[:fine.shape[0], :fine.shape[1]] = fine
        inside = np.logical_and.reduce([np.roll(mask, step, axis) for axis in (0, 1) for step in (-RIM, RIM)])
        shown = np.where(mask[..., None], 0.75 * sides[1] + 0.25 * np.array(TINT), sides[1])
        shown[mask & ~inside] = TINT
        sides.append(shown)
    height = round(width * sides[0].shape[0] / sides[0].shape[1])
    down = -(-len(sides) // across)
    out = Image.new("RGB", (across * (width + gap) - gap, down * (height + gap) - gap), "white")
    pen, letters = ImageDraw.Draw(out), ImageFont.load_default(size=width / 28)
    for n, (side, label) in enumerate(zip(sides, ("2016", "2024", *flagged))):
        x, y = n % across * (width + gap), n // across * (height + gap)
        out.paste(Image.fromarray(side.astype(np.uint8)).resize((width, height), Image.LANCZOS), (x, y))
        pen.text((x + width / 50, y + width / 60), label, "white", letters, stroke_width=round(width / 250), stroke_fill="black")
    return out


def trouble(west, south, east, north):
    """What is wrong with a box, if anything."""
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        return "the order is west south east north, in degrees"
    if not LEAST - 1e-9 <= min(east - west, north - south) <= max(east - west, north - south) <= MOST + 1e-9:
        return (f"a side has to be between {LEAST} and {MOST} degrees long. The colours are matched over the whole box, and the layer "
                "was taught and tried on boxes of 0.25 degrees")
    return ""


def blind(key, place):
    """The squares that can't be judged, because more than a tenth of them is missing in one of the two pictures."""
    out = np.zeros(len(place), bool)
    for year in (2016, 2024):
        with rasterio.open(SITES_DIR / f"{key}_{year}.tif") as scene:
            gone = scene.read(1) == 0
        out |= [gone[r * STRIDE:r * STRIDE + PATCH, c * STRIDE:c * STRIDE + PATCH].mean() > HOLE for r, c in place]
    return out


def look_at(box):
    west, south, east, north = box
    if south < SOUTH or north > NORTH:
        print(f"Careful: the layer was taught and tried between {-SOUTH:g} degrees south and {NORTH:g} north, and nowhere else.")
    key = "_".join(f"{v}" for v in box)
    SITES[key] = {"bbox": dict(zip(("west", "south", "east", "north"), box)), "biome": "asked for"}
    work = folder("watch")
    work.mkdir(parents=True, exist_ok=True)
    try:
        fetch(key)
    except NoScene as no:
        sys.exit(f"There is no picture of this box ({no}). Is it land, and is the order west south east north?")
    flags, place = ask(key, BEST, work)
    dark = blind(key, place)
    flags &= ~dark
    cells = union(flags, place)
    (work / f"{key}.geojson").write_text(json.dumps(outline(key, flags, place)))
    paint(key, {"marked": cells}).save(work / f"{key}.png")
    area = (STRIDE * METRES / 1000) ** 2
    print(f"{flags.sum():,} of {len(flags):,} squares are marked, {cells.sum() * area:,.0f} of {cells.size * area:,.0f} square kilometres")
    if dark.any():
        print(f"{dark.sum():,} squares could not be judged, because a part of them is missing in one of the pictures")
    for year in (2016, 2024):
        cloudy = json.loads((SITES_DIR / f"{key}_{year}.json").read_text()).get("never_clear") or 0
        if cloudy > 0.01:
            print(f"Careful: over {100 * cloudy:.0f}% of the box no day of {year} was clear. Where clouds are left in a picture, too much is marked.")
    print(f"picture and map: {near(work / key)}.png and .geojson")


def near(path):
    """The path as seen from here, or the whole of it where Windows has it on another drive."""
    try:
        return os.path.relpath(path)
    except ValueError:
        return path


def rule(key, where, work, place):
    """What NDVI's rule flags."""
    ndvi_baseline.baseline(*(str(where / f"{key}_{year}.tif") for year in (2016, 2024)), str(work / f"{key}_ndvi.npz"))
    return np.load(work / f"{key}_ndvi.npz")["change"][place[:, 0], place[:, 1]]


def try_places(names):
    """The layer and its rivals at places where none of them has been, against the record. NDVI's rule does better on
    pictures as in the study, so it gets those as well, where there are any."""
    work, results = folder("places"), {}
    work.mkdir(parents=True, exist_ok=True)
    for key in names:
        try:
            empty = fetch(key)
        except NoScene as no:                        # not one in one of the two years
            empty = str(no)
        if isinstance(empty, str) or empty > 0.01:
            print("PLACE", key, json.dumps({"no_picture": empty}), flush=True)
            continue
        flags = {"colours": ask(key, "colours", work)[0]}
        flags[BEST], place = ask(key, BEST, work)
        flags["ndvi"] = rule(key, SITES_DIR, work, place)
        try:
            fetch(key, SITES_DIR / "study", "study")
            flags["ndvi, as in the study"] = rule(key, SITES_DIR / "study", work, place)
        except NoScene as no:
            print(no)
        lost = learn_change.record(key, work, place)
        smaller = {f"{share:.2f}": learn_change.record(key, work, place, share) for share in SMALLER}
        results[key] = {"squares": len(lost), **{name: score(said, lost, 2016, 2024, HEADLINE) for name, said in flags.items()},
                        "smaller_losses": {share: [int((flags[BEST] & some).sum()), int(some.sum())] for share, some in smaller.items()}}
        maps = {"marked": union(flags[BEST], place), "lost in the record": union(lost, place)}
        paint(key, maps, width=560, across=2).save(work / f"{key}.jpg", quality=88)
        (work / f"{key}_result.json").write_text(json.dumps(results[key], indent=1) + "\n")
        print("PLACE", key, json.dumps(results[key]), flush=True)
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Show where forest was lost between 2016 and 2024.")
    ap.add_argument("box", type=float, nargs="*", help="west south east north, in degrees")
    ap.add_argument("--places", nargs="*", help="Try the kept layer on these places of places.json, or on a site of the study. "
                                                 f"Without a number: on the first {TRIED}, as the third test did.")
    args = ap.parse_args()
    if args.places is not None:
        drawn = {f"place_{one['number']}": {"bbox": one["bbox"], "gfc_tile": one["gfc_tile"], "biome": "drawn by lot"}
                 for one in json.loads(DRAWN.read_text())}
        SITES.update(drawn)
        try_places([n if n in SITES else f"place_{n}" for n in args.places] or list(drawn)[:TRIED])
    elif len(args.box) != 4:
        ap.error("four numbers are needed: west south east north")
    elif why := trouble(*args.box):
        ap.error(why)
    else:
        look_at(args.box)
