"""study against clear, pixel by pixel"""
import json, sys
from pathlib import Path
import numpy as np, rasterio
sys.path.insert(0, ".")
from deforestation.diagnose_composites import diagnose
from deforestation.sites import SITES
root = Path("kinds")
print("ROW site year kind | valid sat ndvi forest red blue | median_ndvi | days")
for site in SITES:
    if SITES[site].get("exclude"): continue
    for year in (2016, 2024):
        a = {}
        for kind in ("study", "clear"):
            p = root / kind / f"{site}_{year}.tif"
            d = diagnose(p)
            with rasterio.open(p) as s: a[kind] = s.read().astype("float32")
            rec = json.loads(p.with_suffix(".json").read_text())
            ndvi = (a[kind][3] - a[kind][0]) / (a[kind][3] + a[kind][0] + 1e-6)
            print("ROW", site, year, kind, "|", *(f"{d[k]:.3f}" for k in ("valid%", "sat%", "meanNDVI", "forest%", "brightR")),
                  f"{a[kind][2].mean():.0f} | {np.median(ndvi):.3f} | {len(rec['days'])} never_clear={rec['never_clear']}")
        seen = (a["study"] > 0).all(0) & (a["clear"] > 0).all(0)
        for name, band in (("red", 0), ("blue", 2)):
            more = (a["study"][band] - a["clear"][band])[seen]
            print("MORE", site, year, name, " ".join(f">{t}:{(more > t).mean():.4f}" for t in (100, 200, 300, 500, 1000, 2000)),
                  "p50", f"{np.median(more):.0f}", "p95", f"{np.percentile(more, 95):.0f}")
