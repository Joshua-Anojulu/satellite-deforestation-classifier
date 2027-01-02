"""Do the two halves of a zone fit together at the equator? Same day, both tiles, the strip that both of them have."""
import json, sys
import numpy as np, requests
from deforestation import download_open as a
box = {"west": 24.90, "south": -0.10, "east": 25.15, "north": 0.15}
epsg, left, top, w, h = a.grid(box)
token = a.patiently(requests.get, f"{a.API}/sas/v1/token/sentinel-2-l2a", timeout=60)["token"]
for period in (("2016-06-01", "2016-09-30"), ("2024-06-01", "2024-09-30")):
    days = a.choose(a.search(box, period), epsg, 30, across=True)
    for day, scenes in list(days.items())[:6]:
        print("DAY", day, [(s["id"][38:44], s["properties"]["eo:cloud_cover"], s["properties"].get("s2:processing_baseline")) for s in scenes], flush=True)
        if len(scenes) < 2: continue
        for band in ("B04", "B08"):
            pics = [a.read(s["assets"][band]["href"] + "?" + token, epsg, left, top, w, h).astype(float) for s in scenes[:2]]
            both = (pics[0] > 0) & (pics[1] > 0); rows = np.flatnonzero(both.any(1))
            have = [np.flatnonzero((p > 0).any(1)) for p in pics]
            print(f"  {band} rows of each tile {[(int(r[0]), int(r[-1])) if len(r) else None for r in have]}, equator at row {round((top - (0 if epsg < 32700 else 10_000_000)) / 10)}, rows that both have {len(rows)}")
            if len(rows) < 20: continue
            r0, r1 = rows[0] + 6, rows[-1] - 6
            one, two = (p[r0:r1, 300:-300] for p in pics)
            best = {}
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    other = pics[1][r0 + dy:r1 + dy, 300 + dx:w - 300 + dx]
                    best[dy, dx] = np.corrcoef(one.ravel(), other.ravel())[0, 1]
            where = max(best, key=best.get)
            print(f"     best fit when moved by {where}: {best[where]:.4f}, unmoved {best[0, 0]:.4f}; medians {np.median(one):.0f} and {np.median(two):.0f}, difference {np.median(two - one):.0f}", flush=True)
