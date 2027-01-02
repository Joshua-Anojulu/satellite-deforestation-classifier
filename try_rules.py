"""Temporary: which rule gives a picture of the ground where it is always cloudy? Judged by eye, not by any score."""
import base64, io, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, requests
from PIL import Image, ImageDraw
from scipy.ndimage import binary_dilation
from deforestation import download_open as o
from deforestation.patchify import _moment_match
from deforestation.sites import SITES

key = sys.argv[1]
bbox = SITES[key]["bbox"]
epsg, left, top, W, H = o.grid(bbox)
token = requests.get(f"{o.API}/sas/v1/token/sentinel-2-l2a", timeout=60).json()["token"]
for period, tag in ((o.PERIOD_A, "2016"), (o.PERIOD_B, "2024")):
    days = o.choose(o.search(bbox, period), epsg, 100)
    with ThreadPoolExecutor(8) as pool:
        def fetch(band, how):
            jobs = {d: [pool.submit(how, f"{s['assets'][band]['href']}?{token}", epsg, left, top, W, H) for s in ss] for d, ss in days.items()}
            return [[j.result() for j in jobs[d]] for d in days]
        show = np.stack([np.maximum.reduce(m) == 1 for m in fetch("SCL", o.read_map)])
        rgb = {b: np.stack([o.one_day(p, [o.shifted(s) for s in days[d]]) for d, p in zip(days, fetch(b, o.read))])[:, ::3, ::3] for b in ("B04", "B03", "B02")}
    cloud = np.array([min(s["properties"]["eo:cloud_cover"] for s in ss) for ss in days.values()])
    near = np.stack([~binary_dilation(~m[::3, ::3], iterations=5) for m in show])       # 150 m round every cloud
    show = show[:, ::3, ::3]
    seen = ~np.isnan(rgb["B02"])
    print(key, tag, "days", len(days), "clouds", sorted(cloud.round().astype(int)), "clear days a pixel, median", np.median((show & seen).sum(0)))

    def made(mask, limit, rule):
        use = mask & seen & (cloud <= limit)[:, None, None]
        none = ~use.any(0)
        use = use | (none & seen)
        out = []
        blue = np.where(use, rgb["B02"], np.inf)
        rank = blue.argsort(0).argsort(0)
        many = use.sum(0)
        for b in ("B04", "B03", "B02"):
            x = np.where(use, rgb[b], np.nan)
            if rule == "median": out.append(np.nanmedian(x, 0))
            elif rule == "quarter": out.append(np.nanpercentile(x, 25, axis=0))
            elif rule == "darkest half": out.append(np.nanmedian(np.where(rank < np.maximum(1, np.ceil(many / 2)), x, np.nan), 0))
        return np.stack(out).astype(np.float32), none.mean()
    pictures = []
    for name, args in {"median 100": (show, 100, "median"), "median 60": (show, 60, "median"), "median 40": (show, 40, "median"), "median 60 near": (near, 60, "median"),
                       "quarter 100": (show, 100, "quarter"), "quarter 60": (show, 60, "quarter"), "darkest half 100 near": (near, 100, "darkest half"), "darkest half 60 near": (near, 60, "darkest half")}.items():
        picture, none = made(*args)
        green = (picture[2] > 0)
        print(f"  {name:24s} never clear {none:.3f}  blue: median {np.median(picture[2]):.0f}, 90% {np.percentile(picture[2], 90):.0f}, over 1000: {(picture[2] > 1000).mean():.3f}")
        im = Image.fromarray(_moment_match(np.nan_to_num(picture)).transpose(1, 2, 0)); im.thumbnail((330, 330)); ImageDraw.Draw(im).text((4, 4), name, fill="yellow"); pictures.append(im)
    sheet = Image.new("RGB", (4 * 335, 2 * 335), "white")
    for n, im in enumerate(pictures): sheet.paste(im, (n % 4 * 335, n // 4 * 335))
    buf = io.BytesIO(); sheet.save(buf, "JPEG", quality=72)
    print("THUMBNAIL", f"{key}_{tag}", base64.b64encode(buf.getvalue()).decode())
