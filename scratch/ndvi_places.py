"""NDVI's rule at the twelve places on the pictures that suit it best: as in the study, at most 25% cloud."""
import json, sys
import numpy as np, rasterio
sys.path.insert(0, ".")
from deforestation import learn_change, ndvi_baseline, patchify
from deforestation.download_open import download
from deforestation.download_sites import PERIOD_A, PERIOD_B
from deforestation.places import DRAWN
from deforestation.run_all_sites import HEADLINE, SITES_DIR, STRIDE, folder
from deforestation.sites import SITES
from deforestation.validate_gfw import score
SITES.update({f"place_{o['number']}": {"bbox": o["bbox"], "gfc_tile": o["gfc_tile"], "biome": ""} for o in json.loads(DRAWN.read_text())})
work = folder("places"); work.mkdir(parents=True, exist_ok=True); SITES_DIR.mkdir(parents=True, exist_ok=True)
for key in sys.argv[1:]:
    try:
        empty, days = [], []
        for period, tag in ((PERIOD_A, "2016"), (PERIOD_B, "2024")):
            download(key, period, tag, SITES_DIR, "study")
            with rasterio.open(SITES_DIR / f"{key}_{tag}.tif") as s: empty.append(float((s.read(1) == 0).mean()))
            days.append(len(json.loads((SITES_DIR / f"{key}_{tag}.json").read_text())["days"]))
    except RuntimeError as no:
        print("NDVIPLACE", key, json.dumps({"no_picture": str(no)}), flush=True); continue
    a, b = (str(SITES_DIR / f"{key}_{y}.tif") for y in (2016, 2024))
    patchify.patchify(b, str(work / f"{key}_2024.npz"), stride=STRIDE)
    place = np.load(work / f"{key}_2024.npz")["grid_rc"]
    ndvi_baseline.baseline(a, b, str(work / f"{key}_ndvi.npz"))
    said = np.load(work / f"{key}_ndvi.npz")["change"][place[:, 0], place[:, 1]]
    lost = learn_change.record(key, work, place)
    print("NDVIPLACE", key, json.dumps({"empty": empty, "days": days, "squares": len(lost), "ndvi": score(said, lost, 2016, 2024, HEADLINE)}), flush=True)
