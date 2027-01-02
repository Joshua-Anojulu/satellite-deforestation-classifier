"""Temporary: the check of the pictures. NDVI needs no model, so its F1 says how near the new pictures are to those of the study."""
import sys
from pathlib import Path
from deforestation import ndvi_baseline, run_all_sites as r
from deforestation.sites import gfc_url
key = sys.argv[1]
out = Path("ndvi"); out.mkdir(exist_ok=True)
ndvi_baseline.baseline(str(r.SITES_DIR / f"{key}_2016.tif"), str(r.SITES_DIR / f"{key}_2024.tif"), str(out / "m.npz"))
refs = {f: r.build_reference(str(out / "m.npz"), gfc_url(key), 2016, 2024, min_loss_frac=f) for f in r.FRACS}
s = r._score(str(out / "m.npz"), key, refs)["0.25"]
print("NDVI", sys.argv[2], key, s)
