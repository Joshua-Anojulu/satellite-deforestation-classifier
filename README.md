# Forest loss from two satellite pictures

**Name a box on the map. This fetches free satellite pictures of it from 2016 and 2024 and marks where
forest was lost.**

![Four satellite pictures of the same 27 by 28 km in southern Angola. In 2016 there are small fields along two dry valleys. In 2024 they have spread into the forest between them. Below, in pink, the squares that the tool marks and those that Global Forest Watch counts as lost. Most of them are the same.](docs/places/southern-angola.jpg)

*Southern Angola. Below left is what the tool marks, and below right what Global Forest Watch counts as
lost, the public map of where trees have gone. Of the twelve places it was tested at, this is its best.
Here are [all twelve, the worst included](docs/places.md).*

## How good is it?

It was tested at twelve places in the southern tropics, picked at random among those where forest was lost. It
had never seen them, and it got only one attempt, so that nothing could be tuned to them. The map is cut into
squares 640 m wide, and Global Forest Watch is the judge. Counted over all twelve places:

|  | finds, of 100 lost squares | right, of 100 marks | F1 |
| --- | --- | --- | --- |
| **this tool** | **61** | **45** | **0.54** |
| the same layer on plain colours, without DINOv2 | 26 | 48 | 0.33 |
| NDVI, the usual greenness index | 8 | 78 | 0.14 |
| NDVI on the study's kind of pictures, at 11 of the places | 14 | 48 | 0.21 |
| marking every square | 100 | 16 | 0.26 |

F1 puts the two columns before it into one number for each place, and 1 would be perfect. This is the mean
over the twelve. For this tool the 95% interval is 0.44 to 0.63.

A square counts as lost from a quarter of its area on. Many of the wrong marks are near misses: 69 of 100
marked squares lost at least a tenth of their area, against 32 of 100 squares in general. But of 100 squares that
weren't lost it marks 14, so where little forest was lost, most of its marks are wrong.

Global Forest Watch is finer than this, and it's also what the tool learned from. So this doesn't
replace it. It shows how far two free pictures and one small trained layer get.

## How it got there

1. **The first version failed.** It was an ordinary image classifier, a ResNet50 trained on EuroSAT, 27,000
   labelled pictures of Europe. On European pictures it had never seen it's right 98.4% of the time. In eight
   tropical forests it scores F1 0.25, where marking every square scores 0.19.
2. **A stronger network didn't help.** [An issue that dyl-joseph opened](https://github.com/Joshua-Anojulu/satellite-deforestation-classifier/issues/1)
   suggested DINOv2, which Meta trained on 142 million pictures, used as it comes. In the ResNet50's place it
   scores 0.22.
3. **Another question did.** Both were asked what kind of land each picture shows. Now one small layer on top of
   DINOv2 learns from both pictures at once whether forest was lost between them. Global Forest Watch is its
   teacher at seven of the forests and its judge at the eighth. Same network, same pictures: 0.22 became
   **0.40**, and **0.51** once the clouds were taken out of the pictures.

For steps two and three the rule for "better" was written down before the numbers that decide were in.
[docs/backbones.md](docs/backbones.md) has the plans, all the numbers, and what they can't show. [docs/study.md](docs/study.md) is the study that step one
began as, with its own pictures and a score of 0.17.

## Try it

```bash
git clone https://github.com/Joshua-Anojulu/satellite-deforestation-classifier
cd satellite-deforestation-classifier
uv venv && source .venv/bin/activate     # .venv\Scripts\activate on Windows
uv pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
uv pip install timm numpy scipy rasterio requests pillow matplotlib
python -m deforestation.watch 17.29 -14.01 17.54 -13.76      # west south east north
```

It writes a picture like the one above, without the last panel, and the marked squares as GeoJSON. It needs
no graphics card and no account. This box took eleven minutes on four processor cores. Each side of a box has
to be between 0.1 and 0.3 degrees long.

Or without installing anything: fork the repository on GitHub, switch on Actions there, open watch, press Run
workflow, and type the box.

## How it works

- **The pictures** are all Sentinel-2 scenes from June to September, from Microsoft's Planetary Computer.
  Pixels that ESA's own map calls cloud, shadow or broken are dropped. Of the days that are left, each pixel
  takes the 25th percentile, because haze makes a dark forest brighter.
- **The network** is DINOv2 small. It turns every square of both pictures into 768 numbers, its summary of the
  square and the average over its 256 patches. Nothing in it is trained.
- **The layer** is a logistic regression on those 1,536 numbers, 18 KB in all
  (`deforestation/layers/dinov2_small.json`). It learned from 13,781 squares at eight forests. A square counts as
  lost if Global Forest Watch has at least 25% of it as lost from 2017 to 2024. Its weight decay, its threshold
  and its scaling were chosen by leaving out one forest at a time.

![Dot plot of the mean F1 over the eight forests. Asked which of ten kinds of land a square shows, no network gets above 0.32. Calling every square lost gets 0.19. Taught to say whether forest was lost, DINOv2 small reaches 0.40, and 0.51 without the clouds.](docs/question.png)

*The mean over the eight forests, for every network and both questions. NDVI is a greenness index worked out
from red light and the near infrared, with nothing learned in it.*

## What it can't do

- More than half of what it marks isn't counted as lost by Global Forest Watch. It says where to look, and it
  isn't good enough to count hectares.
- It only sees what is still gone. Forest that fell after 2016 and has grown back by 2024 looks the same in
  both pictures.
- Clouds were a problem in 2016, when only one of the two satellites was up. At its worst place, in Borneo, no day
  was clear over 11% of the box.
- It learned from 2016 against 2024, from June to September, between 22 degrees south and 1 degree north.
  Anything else is untested.
- Squares of 640 m hide small and narrow clearings. The record runs to the end of 2024 and the pictures to
  September, so what was cleared in the last three months counts against it.
- Its teacher is also its judge. Where Global Forest Watch is wrong, no number here shows it.

## What is checked

On every push, GitHub runs the tests on Linux. Among other things they

- work out the tables and scores on these pages again, from the counts in `paper/backbones.json`,
- swap lost and not lost at the eighth forest and make sure that the layer's marks there stay the same, so that
  no forest has a say in how it is judged,
- run the whole tool on small made-up pictures where the loss is known.

`.github/workflows/study.yml` does all the experiments again on GitHub's free machines. Of the
older study the pictures and results aren't in the repository, so the tests can only hold its documents to each
other. [docs/study.md](docs/study.md) says exactly what that covers.

```bash
uv pip install -r requirements-dev.txt   # no torch, about 30 seconds
pytest -q                                # 574 pass, 23 skip on Linux, about a minute
```

## What is in here

```
config.py              paths, hyper-parameters, class names
download_data.py       fetch and arrange EuroSAT
src/                   the classifier: data, model, train, evaluate (RGB and 13-band),
                       and backbones.py and probe.py for the frozen networks
deforestation/         watch.py (any box), learn_change.py (teaches the layer), layers/ (what it learned),
                       places.py (picks random places), download_open.py (pictures without an account)
                       and the study: sites.py, patchify, classify_patches, change_detection,
                       ndvi_baseline, validate_gfw, run_all_sites, plot_multisite
experiments/           da_ablation.py, the study's controlled comparison of two repairs
tools/                 the tables and figures, from the committed results
tests/                 the rules, the detectors, the layer, the tool and the published numbers
paper/                 paper.md, paper.tex, results_summary.md, backbones.json, figures/
docs/                  the experiments, the twelve places, the study, and notes/ for the two packages below
```

Two more packages belong to other questions and have no part in the results above. `risk/` asked whether the
state of a forest predicts where the clearing goes next. That study is retired, and its 35 tests pass.
`forecast/` prepares OpenStreetMap and Hansen data for the one that followed, and it's unfinished. Parts of it
need Windows, so 164 more tests don't run on GitHub. `docs/notes/` has the plans and review logs for both.

## Sources

- Pictures: Copernicus Sentinel-2 (ESA), through Microsoft's Planetary Computer and Google's public bucket. The
  study got them through the Copernicus Data Space Ecosystem. The pictures on these pages contain modified
  Copernicus Sentinel data 2016 and 2024.
- Forest loss: Hansen et al., *Science*, 2013, version 1.12, through Global Forest Watch.
- DINOv2: Oquab et al., *Transactions on Machine Learning Research*, 2024. Weights by Meta, Apache 2.0.
- EuroSAT: Helber et al., *IEEE JSTARS*, 2019.
- Roads, for `forecast/` only: © OpenStreetMap contributors, Open Database License, in the extracts of
  Geofabrik. This repository keeps counts and checksums of them and no map data.

MIT licensed, see `LICENSE`.
