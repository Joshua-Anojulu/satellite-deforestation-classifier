"""Temporary: does Google's public bucket have the Level-1C twin of every scene, and in which shape?"""
import sys
from collections import Counter
import requests
from deforestation import download_open as o
from deforestation.sites import SITES
B = "https://storage.googleapis.com/storage/v1/b/gcp-public-data-sentinel-2/o"
for key, site in SITES.items():
    if site.get("exclude"): continue
    epsg, *_ = o.grid(site["bbox"])
    for period, tag in ((o.PERIOD_A, "2016"), (o.PERIOD_B, "2024")):
        days = o.choose(o.search(site["bbox"], period), epsg, 100)
        scenes = [s for ss in days.values() for s in ss]
        have, shapes, miss = 0, Counter(), []
        for s in scenes:
            p = s["properties"]; tile = p["s2:mgrs_tile"]; when = p["datetime"][:19].replace("-", "").replace(":", "")
            sat = {"Sentinel-2A": "S2A", "Sentinel-2B": "S2B", "Sentinel-2C": "S2C"}[p["platform"]]
            r = requests.get(B, params={"prefix": f"tiles/{tile[:-3]}/{tile[-3]}/{tile[-2:]}/{sat}_MSIL1C_{when}", "delimiter": "/"}, timeout=60).json()
            got = r.get("prefixes", [])
            have += bool(got); shapes[len(got)] += 1
            if not got: miss.append(when)
        print(key, tag, "scenes", len(scenes), "with a twin", have, dict(shapes), "missing", miss[:3], flush=True)
        if tag == "2016":
            r = requests.get(B, params={"prefix": f"tiles/{tile[:-3]}/{tile[-3]}/{tile[-2:]}/", "delimiter": "/"}, timeout=60).json()
            print("   folder of the tile:", [x.split("/")[-2][:70] for x in r.get("prefixes", []) if "2016" in x][:6])
        if got:
            r = requests.get(B, params={"prefix": got[0] + "GRANULE/", "maxResults": 60}, timeout=60).json()
            print("   ", [x["name"].split("SAFE/")[1] + f" {int(x['size'])/1e6:.0f} MB" for x in r.get("items", []) if x["name"].endswith(("B04.jp2", "B02.jp2"))])
