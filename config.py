"""
Central configuration for the EuroSAT land-cover classifier and the
deforestation change-detection pipeline.

All paths and hyper-parameters live here so experiments are reproducible and
easy to tweak in one place. Large artifacts (dataset, model checkpoints) are
deliberately kept OUTSIDE the OneDrive-synced project folder to avoid sync
storms; small figures that belong in the paper stay inside the project.
"""
import os
from pathlib import Path

# --- Paths -----------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent

# Everything large lives under one root: where SATCLF_DATA_ROOT points, or the
# folder on the Windows machine that the study was run on, if this is that
# machine, or else data/ next to this file, which git ignores. (risk/config.py
# has RISK_DATA_ROOT.)
STUDY_ROOT = Path(r"C:\Users\josha\ml-data")
DATA_ROOT = Path(os.environ.get("SATCLF_DATA_ROOT") or (STUDY_ROOT if STUDY_ROOT.is_dir() else PROJECT_ROOT / "data"))

# Dataset lives outside OneDrive (large, regenerable). After extraction this
# folder must contain the 10 class sub-folders (AnnualCrop/, Forest/, ...).
DATA_DIR = DATA_ROOT / "EuroSAT" / "EuroSAT_RGB"

# Checkpoints can be ~100 MB each -> keep outside OneDrive.
OUTPUT_DIR = DATA_ROOT / "satclf-outputs"

# Sentinel-2 composites, per-site working files and the multi-site results JSON.
DEFO_DIR = DATA_ROOT / "deforestation"

# Figures are small and belong in the paper -> keep inside the project.
FIGURE_DIR = PROJECT_ROOT / "paper" / "figures"

BEST_CKPT = OUTPUT_DIR / "resnet50_eurosat_best.pt"

# --- Multispectral (13-band) EuroSAT ---------------------------------------
MS_DATA_DIR = (DATA_ROOT / "EuroSAT_MS" / "ds" / "images" / "remote_sensing"
               / "otherDatasets" / "sentinel_2" / "tif")
MS_BEST_CKPT = OUTPUT_DIR / "resnet50_eurosat_ms_best.pt"
# Sentinel-2 13-band order in EuroSAT all-bands GeoTIFFs.
MS_BANDS = ["B01", "B02", "B03", "B04", "B05", "B06", "B07",
            "B08", "B8A", "B09", "B10", "B11", "B12"]
MS_NUM_BANDS = len(MS_BANDS)
# Per-band mean/std measured over a 1,500-tif sample of EuroSAT all-bands.
MS_BAND_MEAN = [1361.4, 1123.3, 1047.8, 946.5, 1203.0, 2036.0, 2417.1,
                2341.5, 735.2, 12.0, 1837.5, 1124.6, 2645.9]
MS_BAND_STD = [248.0, 332.8, 390.9, 588.6, 554.3, 858.0, 1090.6,
               1123.1, 397.6, 4.3, 980.1, 748.5, 1234.2]

# --- Reproducibility -------------------------------------------------------
SEED = 42

# --- Data split (matches the guide: 80/10/10) ------------------------------
TRAIN_FRAC = 0.80
VAL_FRAC = 0.10
# test = remainder

# --- ImageNet normalization (required for pretrained ResNet50) -------------
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]

# --- Input / training hyper-parameters -------------------------------------
IMG_SIZE = 224           # ResNet50 native input size
BATCH_SIZE = 64          # comfortable for 8 GB VRAM with AMP
NUM_WORKERS = 4          # DataLoader workers (Windows-safe under __main__ guard)

# Phase 1: train only the new classification head (backbone frozen)
HEAD_EPOCHS = 10
HEAD_LR = 1e-3

# Phase 2: unfreeze everything and fine-tune gently
FINETUNE_EPOCHS = 8
FINETUNE_LR = 1e-4

# --- Class names (alphabetical = torchvision ImageFolder ordering) ---------
# IMPORTANT: ImageFolder assigns labels by sorted folder name. These MUST be
# kept in sorted order to line up with the model's output indices.
CLASS_NAMES = [
    "AnnualCrop",
    "Forest",
    "HerbaceousVegetation",
    "Highway",
    "Industrial",
    "Pasture",
    "PermanentCrop",
    "Residential",
    "River",
    "SeaLake",
]
NUM_CLASSES = len(CLASS_NAMES)

# Which classes count as "forest" for deforestation change-detection.
FOREST_CLASSES = {"Forest"}
# A transition from Forest -> any of these flags a likely deforestation event.
DEFORESTATION_TARGETS = {"AnnualCrop", "Pasture", "Industrial", "Residential", "PermanentCrop"}
