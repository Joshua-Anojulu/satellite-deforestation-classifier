"""
The same composites as download_sites.py, without an account.

download_sites.py asks the Copernicus Data Space for a finished median, which needs a
free account and a browser. This takes the scenes from Microsoft's Planetary Computer,
which hands the public Sentinel-2 archive to anybody, and works the median out here:

  the boxes, the two dry seasons and the cloud limit    sites.py and download_sites.py
  what was photographed on one day                      one picture
  a pixel                                               the median of the days that saw it

The two archives don't hold the same files. For 2016 the Planetary Computer has the scenes
as an early version of ESA's software processed them (02.12), and that software also decides
how cloudy a scene is. So the composites come close to the ones of the study and are not
equal to them. Next to every composite, a .json lists the scenes that went into it.

A limit for whole scenes leaves clouds in the picture where few scenes pass it: two at Riau,
two and three at Tshopo. With --clear every scene of the season counts, however cloudy, and
ESA's own map of each scene says which of its pixels are clouds, shadows or broken. Those are
left out, except where no day was clear. The map misses haze and the rims of clouds, and both
only ever make a pixel brighter. So a pixel is not the median of the days that are left. It is
the value that a quarter of them lie below.

Run:  python -m deforestation.download_open            # all sites
      python -m deforestation.download_open rondonia   # one site
      python -m deforestation.download_open --clear    # without the clouds
"""
import argparse
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
import requests
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds
from rasterio.windows import Window

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run as script OR as -m
from deforestation.download_sites import BANDS, MAX_CLOUD, OUT_DIR, PERIOD_A, PERIOD_B
from deforestation.sites import SITES

API = "https://planetarycomputer.microsoft.com/api"
METRES = 10
# Since version 04.00 ESA adds 1000 to every pixel, so that dark ones can't fall below zero.
# A median over both kinds, or an NDVI between them, needs that taken off again.
SHIFTED_SINCE, SHIFT = (4, 0), 1000
# The classes of ESA's map ("SCL", 20 m) that hide the ground: broken pixels, the shadow of a cloud, clouds of
# medium and high probability, thin cirrus, and snow, which at these sites is a cloud. 0 means that nothing is there.
HIDDEN = (1, 3, 8, 9, 10, 11)
CURL = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "6", "GDAL_HTTP_RETRY_DELAY": "3"}


def grid(bbox):
    """The box in its own UTM zone, on the 10 m lattice that Sentinel-2's pixels lie on.

    Returns (epsg, left, top, width, height), the last two in pixels."""
    zone = int((bbox["west"] + bbox["east"]) / 2 + 180) // 6 + 1
    epsg = (32700 if bbox["south"] + bbox["north"] < 0 else 32600) + zone
    left, bottom, right, top = transform_bounds(
        "EPSG:4326", f"EPSG:{epsg}", bbox["west"], bbox["south"], bbox["east"], bbox["north"])
    left, bottom = (math.floor(v / METRES) * METRES for v in (left, bottom))
    right, top = (math.ceil(v / METRES) * METRES for v in (right, top))
    return epsg, left, top, (right - left) // METRES, (top - bottom) // METRES


def shifted(scene):
    version = tuple(int(part) for part in scene["properties"]["s2:processing_baseline"].split("."))
    return version >= SHIFTED_SINCE


def choose(found, epsg, max_cloud):
    """The scenes to use, grouped by day: clear enough, in the zone of the box, and each
    photograph once, in its newest version, where the archive holds it more than once."""
    newest = {}
    for scene in found:
        about = scene["properties"]
        zone = about.get("proj:epsg") or int(about["proj:code"].split(":")[1])
        if about["eo:cloud_cover"] > max_cloud or zone != epsg:
            continue
        photograph = about["datetime"], about["s2:mgrs_tile"]
        if photograph not in newest or about["s2:processing_baseline"] > newest[photograph]["properties"]["s2:processing_baseline"]:
            newest[photograph] = scene
    days = {}
    for (when, _), scene in sorted(newest.items()):
        days.setdefault(when[:10], []).append(scene)
    return days


def search(bbox, period):
    """Everything the archive has of the box in the period, cloudy or not."""
    url = f"{API}/stac/v1/search"
    body = {"collections": ["sentinel-2-l2a"], "limit": 250,
            "bbox": [bbox[side] for side in ("west", "south", "east", "north")],
            "datetime": f"{period[0]}T00:00:00Z/{period[1]}T23:59:59Z"}
    found = []
    while url:
        answer = requests.post(url, json=body, timeout=120)
        answer.raise_for_status()
        page = answer.json()
        found += page["features"]
        onward = [link for link in page.get("links", []) if link["rel"] == "next"]
        url, body = (onward[0]["href"], onward[0]["body"]) if onward else (None, None)
    return found


def read(href, epsg, left, top, width, height, metres=METRES):
    """One band of one scene on the grid, 0 where the scene has nothing."""
    out = np.zeros((height, width), dtype=np.uint16)
    with rasterio.Env(**CURL), rasterio.open(href) as scene:
        if scene.crs.to_epsg() != epsg or scene.res != (metres, metres):
            raise ValueError(f"{href.split('?')[0]} is not on the {metres} m lattice of EPSG:{epsg}")
        across, down = (left - scene.transform.c) / metres, (scene.transform.f - top) / metres
        if across != int(across) or down != int(down):
            raise ValueError(f"{href.split('?')[0]} lies between the pixels of the grid")
        x0, y0 = max(0, int(across)), max(0, int(down))
        x1, y1 = min(scene.width, int(across) + width), min(scene.height, int(down) + height)
        if x0 < x1 and y0 < y1:
            x, y = x0 - int(across), y0 - int(down)
            out[y:y + y1 - y0, x:x + x1 - x0] = scene.read(1, window=Window(x0, y0, x1 - x0, y1 - y0))
    return out


def read_map(href, epsg, left, top, width, height):
    """ESA's map of a scene, whose pixels are 20 m wide, on the grid of 10 m: 0 where the scene has nothing,
    1 where the ground shows, 2 where something hides it."""
    west, north = left // 20 * 20, -(-top // 20) * 20
    x, y = (left - west) // METRES, (north - top) // METRES
    coarse = read(href, epsg, west, north, (x + width + 1) // 2, (y + height + 1) // 2, metres=20)
    fine = coarse.repeat(2, axis=0).repeat(2, axis=1)[y:y + height, x:x + width]
    return (fine > 0).astype(np.uint8) + np.isin(fine, HIDDEN)


def one_day(pictures, are_shifted):
    """The scenes of one day as one picture: where they overlap they show the same thing, so the first
    one that saw a pixel counts. Returned as float, without ESA's shift and with NaN for "not seen"."""
    out = np.full(pictures[0].shape, np.nan, dtype=np.float32)
    for picture, is_shifted in zip(pictures, are_shifted):
        fresh = np.isnan(out) & (picture > 0)
        value = picture[fresh].astype(np.float32) - (SHIFT if is_shifted else 0)
        out[fresh] = np.maximum(value, 1)            # 0 means "nothing here" in the composites
    return out


def point(days, share=0.5, clear=None):
    """For every pixel the value that `share` of its days lie below, so a half gives the median. Only the clear days
    count if `clear` says which ones they are, and if there are any. 0 where no day saw the pixel."""
    stack = np.stack(days)
    if clear is not None:
        clear = np.stack(clear) & ~np.isnan(stack)
        stack[~clear & clear.any(axis=0)] = np.nan
    out = np.zeros(stack.shape[1:], dtype=np.float32)
    for row in range(0, stack.shape[1], 64):          # in strips, which needs a fraction of the memory
        strip = np.sort(stack[:, row:row + 64], axis=0)                 # the days that didn't see a pixel come last
        seen = (~np.isnan(strip)).sum(axis=0)
        place = share * np.maximum(seen - 1, 0)
        low, high = (np.take_along_axis(strip, side(place).astype(int)[None], axis=0)[0] for side in (np.floor, np.ceil))
        out[row:row + 64] = np.where(seen > 0, low + (place - np.floor(place)) * (high - low), 0)
    return out


def download(key, period, tag, folder, clear=False):
    bbox, limit = SITES[key]["bbox"], 100 if clear else SITES[key].get("max_cloud", MAX_CLOUD)
    epsg, left, top, width, height = grid(bbox)
    found = search(bbox, period)
    days = choose(found, epsg, limit)
    if not days:
        raise RuntimeError(f"{key} {tag}: no scene with at most {limit}% cloud")
    answer = requests.get(f"{API}/sas/v1/token/sentinel-2-l2a", timeout=60)
    answer.raise_for_status()
    token = answer.json()["token"]

    out = folder / f"{key}_{tag}.tif"
    shape = dict(driver="GTiff", width=width, height=height, count=len(BANDS), dtype="float32", nodata=0,
                 crs=f"EPSG:{epsg}", transform=from_origin(left, top, METRES, METRES), compress="deflate")

    def fetch(band, how):
        """Every scene's band, day by day."""
        jobs = {day: [pool.submit(how, f"{s['assets'][band]['href']}?{token}", epsg, left, top, width, height)
                      for s in scenes] for day, scenes in days.items()}
        return [[job.result() for job in jobs[day]] for day in days]

    seen, shows = {}, None
    with rasterio.open(out, "w", **shape) as composite, ThreadPoolExecutor(8) as pool:
        if clear:                # where two scenes of one day overlap, a pixel is clear if neither calls it a cloud
            shows = [np.maximum.reduce(maps) == 1 for maps in fetch("SCL", read_map)]
        for number, band in enumerate(BANDS, 1):
            layers = [one_day(pictures, [shifted(s) for s in days[day]]) for day, pictures in zip(days, fetch(band, read))]
            composite.write(point(layers, 0.25 if clear else 0.5, shows), number)
            composite.set_band_description(number, band)
            seen = {day: round(float(1 - np.isnan(layer).mean()), 4) for day, layer in zip(days, layers)}

    record = {"site": key, "period": list(period), "max_cloud": limit, "grid": [epsg, left, top, width, height],
              "scenes_in_the_period": len(found),
              "never_clear": round(float(1 - np.logical_or.reduce(shows).mean()), 4) if clear else None,
              "days": {day: {"share_of_the_box": seen[day],
                             "scenes": [{"id": s["id"], "cloud": round(s["properties"]["eo:cloud_cover"], 2),
                                         "processing": s["properties"]["s2:processing_baseline"]} for s in scenes]}
                       for day, scenes in days.items()}}
    out.with_suffix(".json").write_text(json.dumps(record, indent=1) + "\n")
    print(f"{out.name}: {width}x{height} px, from {len(days)} days "
          f"({sum(map(len, days.values()))} of {len(found)} scenes)", flush=True)


def main(only=None, clear=False):
    folder = Path(OUT_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    for key in [only] if only else SITES:
        for period, tag in ((PERIOD_A, "2016"), (PERIOD_B, "2024")):
            if (folder / f"{key}_{tag}.json").exists():          # written last, so the picture is whole
                print(f"skip (exists): {key}_{tag}")
                continue
            download(key, period, tag, folder, clear)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Fetch the composites without an account.")
    ap.add_argument("site", nargs="?", choices=list(SITES), help="Only this one.")
    ap.add_argument("--clear", action="store_true", help="Every scene of the season, without its cloudy pixels.")
    args = ap.parse_args()
    main(args.site, args.clear)
