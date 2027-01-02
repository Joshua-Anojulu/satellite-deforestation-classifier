"""Which scenes does the Planetary Computer have for the eight sites, and can everything be fetched from here?"""
import sys
from collections import Counter
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deforestation.sites import SITES

API = "https://planetarycomputer.microsoft.com/api"
for key, site in SITES.items():
    b = site["bbox"]
    for period in ("2016-06-01T00:00:00Z/2016-09-30T23:59:59Z", "2024-06-01T00:00:00Z/2024-09-30T23:59:59Z"):
        body = {"collections": ["sentinel-2-l2a"], "bbox": [b["west"], b["south"], b["east"], b["north"]],
                "datetime": period, "limit": 500}
        found, url = [], f"{API}/stac/v1/search"
        while url:
            page = requests.post(url, json=body, timeout=120).json()
            found += page["features"]
            more = [link for link in page.get("links", []) if link["rel"] == "next"]
            url, body = (more[0]["href"], more[0].get("body", body)) if more else (None, None)
        clear = [f for f in found if f["properties"]["eo:cloud_cover"] <= site.get("max_cloud", 25)]
        tiles = Counter((f["properties"].get("proj:epsg") or f["properties"].get("proj:code"), f["properties"]["s2:mgrs_tile"]) for f in clear)
        bases = Counter(f["properties"]["s2:processing_baseline"] for f in clear)
        days = sorted({f["properties"]["datetime"][:10] for f in clear})
        print(f"{key:20s} {period[:4]} scenes {len(found):3d}, at most {site.get('max_cloud', 25)}% cloud {len(clear):3d} on {len(days):2d} days", dict(tiles), dict(bases), flush=True)
if clear:
    print({k: v for k, v in clear[0]["properties"].items()})
    print({k: v["href"] for k, v in clear[0]["assets"].items() if k in ("B04", "B08", "SCL")})
token = requests.get(f"{API}/sas/v1/token/sentinel-2-l2a", timeout=60).json()
print("token", {k: str(v)[:25] for k, v in token.items()})
for url in ("https://huggingface.co/timm/vit_small_patch14_dinov2.lvd142m/resolve/main/config.json",
            "https://huggingface.co/timm/vit_small_patch14_dinov2.lvd142m/raw/main/README.md",
            "https://download.pytorch.org/models/resnet50-11ad3fa6.pth",
            "https://storage.googleapis.com/earthenginepartners-hansen/GFC-2024-v1.12/Hansen_GFC-2024-v1.12_lossyear_00N_070W.tif"):
    r = requests.get(url, stream=True, timeout=60)
    print(r.status_code, r.headers.get("content-length"), url)
