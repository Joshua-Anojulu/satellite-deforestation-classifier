# Satellite deforestation classifier

**Give it a box on the map. It fetches free satellite pictures from 2016 and 2024 and marks
where forest was lost. It needs no account and no graphics card.**

![Four satellite pictures of the same 27 by 28 km in southern Angola. In 2016 there are small fields along two dry valleys. In 2024 they have spread into the forest between them. Below, in pink, what it marks and what Global Forest Watch has as lost. The two nearly agree.](docs/angola.jpg)

*Southern Angola in 2016 and in 2024. Below left is what it marks, and below right what Global Forest
Watch has, the public record of where trees were really lost. Of the twelve places it was tried at,
this is the one it does best at. Contains modified Copernicus Sentinel data 2016 and 2024.*

**How good is it?** It got one try at twelve places in the tropics that were drawn by lot, and that
it had never seen. There its score against the record is **F1 0.54** on average, from 0.28 in
Borneo to 0.75 in Angola. F1 is high only when a detector finds most of what was lost and raises few
false alarms, and 1 would be perfect. It finds 61 of 100 lost squares, and 45 of 100 that it marks
are lost in the record. NDVI, a greenness index worked out from red light and the infrared just
beyond it, with nothing learned in it, gets 0.14 there, and 0.21 on the kind of pictures that suits it
better.

**How it got there.** This began as a study of a failure. An image classifier can be right 98% of the
time on its benchmark and be nearly useless in a real forest: asked what kind of land each square
showed in 2016 and in 2024, it got F1 0.17 in eight real forests, and calling every square lost would
have got 0.19. Then [dyl-joseph](https://github.com/Joshua-Anojulu/satellite-deforestation-classifier/issues/1)
suggested a frozen DINOv2, a network that Meta trained on 142 million pictures, in place of the
classifier's own. Put in its place, it does no better. But with a frozen network only one small layer
is left to train, and that layer can learn another question: not what kind of land this is, but
whether forest was lost. Taught by the record at seven of the forests and asked at the eighth, the
same network goes from 0.22 to **0.40**, and to **0.51** once the clouds are taken out of the pictures.

![Dot plot of the mean F1 over the eight sites. Asked which of ten kinds of land a square shows, every network lands between 0.19 and 0.32, close to the 0.19 of calling every square lost. Taught to say whether forest was lost, DINOv2 small reaches 0.40, and 0.51 without the clouds.](docs/question.png)

[docs/backbones.md](docs/backbones.md) has the three experiments behind this, each planned in writing
before it ran, and what they can't show.

## Try it

```bash
git clone https://github.com/Joshua-Anojulu/satellite-deforestation-classifier
cd satellite-deforestation-classifier
uv venv && source .venv/bin/activate     # .venv\Scripts\activate on Windows
uv pip install torch torchvision timm numpy scipy rasterio requests pillow matplotlib
python -m deforestation.watch 17.29 -14.01 17.54 -13.76      # west south east north
```

It writes a picture like the one above, without the last panel, and the marked squares as GeoJSON. On a
computer with four cores and no graphics card this box took eleven minutes. Or without installing
anything: fork the repository, open Actions, watch, Run workflow, and type the box.

What it learned is one layer of 1,537 numbers, 18 KB (`deforestation/layers/dinov2_small.json`). It
has seen places between 22 degrees south and 1 degree north, and it compares 2016 with 2024. Anything
else is untested.

## The study: from 98% to 0.17

I take two free satellite pictures of the same piece of forest, one from 2016 and one
from 2024, and ask the classifier which squares, 640 m wide, stopped being forest. Then I
check its answers against Global Forest Watch, the public record of where trees were
really lost. I did that at eight places where forest is being cleared, in Brazil, Bolivia,
Paraguay, Indonesia and the Congo Basin.

The classifier scores **98.3% on EuroSAT**, the European benchmark it was trained on. In
the real forests its score against the public record is **F1 0.17** on average. At three of the
eight sites the classifier finds nothing usable at all. NDVI scores **0.34** on the same squares.

![Dot plot of F1 against Global Forest Watch at eight deforestation frontiers. Three dots per site: ResNet50 with no adaptation, ResNet50 with AdaBN, and an NDVI difference. The plain ResNet50 sits at 0.00 at Tshopo, Mai-Ndombe and Gran Chaco. At São Félix its dot is hidden behind the one with AdaBN. Across the eight sites the means are 0.17 for the plain ResNet50, 0.25 with AdaBN and 0.34 for NDVI.](docs/transfer-gap.png)

**What helps.** Two repairs, and neither needs labels or retraining. The first gives every
picture the colours of the pictures that the model learned from. Without it, most of a
rainforest was read as water, so all the classifier's scores here include it. For the
second, the model works out anew what is normal for a picture from this place before it
looks for forest (AdaBN: the BatchNorm running statistics are recomputed on each scene).
That lifts every collapsed site off zero: Tshopo goes from F1 0.001 to 0.397, with bootstrap
intervals that do not overlap. At three of the other five the score drops, by 0.03 at most.
It gives the steadiest detector of the three without giving the strongest. The NDVI baseline
has the highest mean and still breaks on its own, finding 2 of 383 loss cells at Santa Cruz.

**What came back.** In January 2027 the pictures were fetched anew and the network was trained
three more times. Of the three collapses, one is solid: at Mai-Ndombe it stays near zero on every kind
of picture. At Tshopo it gets 0.05 while clouds cover the picture of 2024, and 0.29 without them, so
there it looks like the clouds and not the biome. At Gran Chaco it no longer collapses (0.63). AdaBN
still helps where the network collapses, but over the eight sites it gains nothing.
[docs/backbones.md](docs/backbones.md) has the numbers.

## What you can check here, and what you cannot

**Everything on this page about the frozen networks can be done again from nothing**, by anybody and for
free: `.github/workflows/study.yml` fetches the pictures, trains the networks and scores them on GitHub's
machines. The counts behind every number are in `paper/backbones.json`.

The study's own run is another matter. It wrote `multi_site_results.json` next to the Sentinel-2
composites, which are several gigabytes and sit outside the repository. **That file is not committed,
so the per-site numbers below cannot be re-derived here without re-running the pipeline**,
which needs a free Copernicus account and about a day. `paper/results_summary.md` is the
record that was kept of those runs.

`pytest` checks a good part of what can be checked without the imagery:

- **The tables of the three experiments**, and the sentences at the top of this page, are worked out
  again from the counts.
- **That the eighth site has no say.** The layer that is scored at a site must not have seen its
  record, nor been set up with it. A test turns that record around, and the answer has to stay the same.
- **The classifier numbers.** Both confusion matrices were committed as pictures and are
  raw counts, so the accuracy, the macro-F1, every per-class F1 and the Forest recall
  follow by addition: 2,653 of 2,700 for the RGB model, 2,652 for the 13-band one, one
  image apart. `tests/test_classifier_numbers.py` does the addition and compares the 98.26%
  on this page and the numbers in the paper with the result.
- **Agreement between the four copies of the per-site table**: this page, `paper/paper.md`
  with its intervals, `paper/paper.tex`, and `paper/results_summary.md`. The means, the
  sample standard deviations, the win tally and the Wilcoxon p-values are recomputed from
  the per-site values, for the paper and for the table and the main sentences on this page.
- **The rules, in two seconds.** How a square becomes reference loss (the 25% fraction, the
  half-open year window, the read window into the Hansen tile), the scoring arithmetic, the
  Forest to non-Forest rule, the radiometric match, the NDVI rule, the block bootstrap, and the
  settings the study ran them with. Broken on purpose, one thing at a time and in more than 30
  ways, they made a test fail every time.
- **AdaBN and the classifying**, on a small network and made-up squares. These need torch and
  skip themselves without it. GitHub installs it.

What no test can reach, because the files behind the numbers are not in the repository: the
per-site values and their intervals, the adaptation ablation (AdaBN recovering 99.2% of the
accuracy lost to a radiometric shift against 28.4% for moment matching), the "72% of a
rainforest scene read as water" measurement and the composite diagnostics. The tests hold the
documents to each other. They cannot vouch for the runs.

## The eight sites

F1 against Global Forest Watch, counting a square as lost when at least 25% of its
30 m pixels are lost in the Hansen record (GFC-2024-v1.12, loss years 2017 to 2024).

| Site | Biome | CNN | CNN+AdaBN | NDVI |
|---|---|---|---|---|
| Rondônia | Amazon | 0.234 | 0.242 | **0.495** |
| São Félix do Xingu | Amazon | 0.232 | 0.229 | **0.304** |
| Mato Grosso | Amazon | 0.479 | 0.486 | **0.711** |
| Riau, Sumatra | Peat / palm oil | **0.248** | 0.222 | 0.177 |
| Tshopo | Congo Basin | 0.001 | **0.397** | 0.220 |
| Mai-Ndombe | Congo Basin | 0.000 | 0.198 | **0.384** |
| Santa Cruz | Dry forest | **0.156** | 0.126 | 0.010 |
| Gran Chaco | Dry forest | 0.000 | 0.100 | **0.392** |
| **mean ± sd** | | 0.169 ± 0.168 | 0.250 ± 0.130 | **0.337 ± 0.213** |

Each per-site F1 carries a 95% block bootstrap interval, listed in
`paper/results_summary.md`. Squares overlap by half (64 px patches on a 32 px stride), so
two neighbours are not two separate pieces of evidence, and the bootstrap draws blocks of
2x2 squares rather than single ones. In the paper's figure that made the error bars up to
1.6 times as long. The intervals may still be too narrow, because neighbouring blocks
overlap too, by a third of their width. At Tshopo a bootstrap over squares that don't
overlap at all came out nearly twice as wide as the one over single squares. The spreads
come from the run's four-decimal values, so recomputing the CNN one from the three decimals
printed here gives 0.167 rather than 0.168.

No method wins everywhere, and each one fails somewhere I can name. The plain CNN is
bimodal: it collapses at both Congo sites and at Gran Chaco, and scores its best at Mato
Grosso (0.479), a mechanised soy frontier with large clean clearings, the closest thing in
the set to EuroSAT's own imagery. NDVI takes the highest mean and wins five sites, then
collapses at Santa Cruz, in Chiquitano dry forest, where the absolute 0.2-drop rule has no range to work
in. Across sites the plain CNN trails NDVI at the edge of significance (Wilcoxon p=0.055,
n=8); no other pair separates. Eight sites is too few for the across-site tests to say
much, which is why the per-site intervals carry the argument.

## Run it

```bash
git clone https://github.com/Joshua-Anojulu/satellite-deforestation-classifier
cd satellite-deforestation-classifier
uv venv && source .venv/bin/activate     # .venv\Scripts\activate on Windows
uv pip install -r requirements-dev.txt   # no torch, about 30 seconds
pytest -q                                # 556 pass, 23 skip on Linux, about a minute
python tools/plot_transfer_gap.py        # redraws the figure above, byte for byte
```

That is the whole of what runs without data. Training the classifier needs `requirements.txt` as well
(torch and torchvision), EuroSAT (about 90 MB, fetched by `download_data.py`), and about
20 minutes on an RTX 4060 laptop GPU:

```bash
python download_data.py
python -m src.train           # two phases: head only, then fine-tune
python -m src.evaluate        # test metrics + paper/figures/confusion_matrix.png
```

The deforestation side needs a free [Copernicus Data Space](https://dataspace.copernicus.eu)
account for the Sentinel-2 imagery:

```bash
python -m deforestation.download_sites       # two dates per site, RGB + NIR
python -m deforestation.diagnose_composites  # nodata and NDVI per scene
python -m deforestation.run_all_sites        # CNN / AdaBN / NDVI, scored vs GFW
python -m deforestation.plot_multisite       # paper/figures/multisite_f1_comparison.png
```

Teaching the layer needs neither an account nor EuroSAT:

```bash
python -m deforestation.download_open --kind clear     # the same eight sites from open archives, without the clouds
python -m deforestation.learn_change dinov2_small      # taught at seven sites, scored at the eighth, eight times
python -m deforestation.learn_change dinov2_small --keep      # taught at all eight, and kept for watch.py
python -m deforestation.watch --places                 # the twelve places that were drawn by lot
```

Large files go into `data/`, which git ignores, or wherever `SATCLF_DATA_ROOT` points. `risk/` has a
`RISK_DATA_ROOT` of its own, and three of its scripts still name a folder on the Windows machine they
were written on.

## How it works

**The layer that was taught the question.** Every square is looked at by DINOv2 small in both pictures. That
gives 768 numbers a picture: its summary of the square, and the average over its 256 patches. One linear layer
turns the 1,536 numbers into a probability that forest was lost. It learned from the record at the eight sites, from
squares that don't overlap. How strong its weight decay is and from which probability on a square counts were
settled by leaving each site out in turn. Nothing of DINOv2 itself is trained.

**Its pictures.** All Sentinel-2 scenes from June to September, however cloudy, without the pixels that ESA's own
map calls cloud, shadow or broken. Of the days that are left, each pixel is the value that a quarter of them
lie below, because haze only ever makes it brighter.

**Classifier.** The rest is the study. ResNet50 with ImageNet weights, final layer swapped for 10 classes, trained
on EuroSAT RGB in two phases: head only for 10 epochs at lr 1e-3, then everything for 8
epochs at 1e-4. Seeded 80/10/10 split, batch 64, mixed precision, best checkpoint by
validation accuracy. 98.26% test accuracy on 2,700 held-out images, macro-F1 0.982. The
weakest class is PermanentCrop at F1 0.969; the rest are above 0.97. A 13-band
multispectral version of the same model scores 98.22%, so the ten extra bands buy nothing
and the deforestation pipeline stays on RGB.

![EuroSAT confusion matrix, 10 by 10, 2,700 test images, 2,653 on the diagonal. The largest off-diagonal entry is 7 rivers read as highways.](paper/figures/confusion_matrix.png)

**The colours first.** EuroSAT was built from hazier, less corrected Sentinel-2 imagery,
global RGB mean around (86, 97, 103) with a blue cast. A plain render of modern Level-2A
reflectance looks nothing like that to the model, and it labelled most of a Rondônia
rainforest scene as water. Rescaling each channel of each scene so its mean and standard
deviation match EuroSAT's (moment matching) took the water down to about 1%. Both dates are
matched to the same reference, which also puts them on a common radiometry so the change
between them is not an artefact of the render. Compositing gaps are excluded from the
statistics, or a gappy scene pulls its own match toward black.

**Change detection.** Each date is tiled into 64 px (640 m) georeferenced squares on a
32 px stride, classified, and a square is flagged when it was Forest in 2016 and one of
AnnualCrop, Pasture, PermanentCrop, Industrial or Residential in 2024. SeaLake and River
are deliberately not targets: forest read as water is the known failure mode, and counting
it as clearing would manufacture detections. `--min-conf` gates both dates on softmax
confidence for a higher-precision alert mode.

**Scoring.** The Hansen lossyear tile is streamed from Google Storage, read only over the
scene's window, and aggregated onto the same square grid. A square counts as reference loss
when at least `f` of its 30 m pixels record loss in the half-open window (2016, 2024].
Half-open because the 2016 composite is a June to September median, so clearing labelled
2016 is already partly visible in it. The cost is that late-2016 clearing is invisible in the 2016 picture
and absent from the reference, and a detector that catches it is charged a false positive.

**Adaptation.** AdaBN puts every BatchNorm layer into cumulative-average mode, runs the
target scene's patches through the model once with no labels, and keeps the resulting
statistics. In a controlled ablation on shifted EuroSAT test images it recovered 99.2% of
the accuracy lost to a nonlinear radiometric shift, against 28.4% for moment matching, which
can only shift and stretch each colour, and nothing at all for histogram matching.

## What is corrected against the usual EuroSAT tutorial

| Common issue | What is here |
|---|---|
| `ImageFolder(transform=...)` then `random_split` leaks augmentation into val and test | per-split transforms in `src/data.py` |
| deprecated `resnet50(pretrained=True)` | `weights=ResNet50_Weights.DEFAULT` |
| no fixed seed | `set_seed()` and a seeded split, seed 42 |
| early stopping described, best model never saved | best checkpoint by validation accuracy |
| retired `scihub.copernicus.eu` for imagery | Copernicus Data Space through openEO |
| naive Sentinel-2 render, forest read as water | per-channel moment matching |
| i.i.d. bootstrap over overlapping squares | 2x2 block bootstrap |

## What is in here

```
config.py              paths, hyper-parameters, class names
download_data.py       fetch and arrange EuroSAT
src/                   the classifier: data, model, train, evaluate (RGB and 13-band),
                       and backbones.py and probe.py for the frozen networks
deforestation/         watch.py (any box), learn_change.py (teaches the layer), layers/ (what it learned),
                       places.py (the lot), download_open.py (pictures without an account)
                       and the study: sites.py, patchify, classify_patches, change_detection,
                       ndvi_baseline, validate_gfw, run_all_sites, plot_multisite
experiments/           da_ablation.py, the controlled domain-adaptation comparison
tools/                 the tables and the two figures above, from the committed results
tests/                 the rules, the detectors, AdaBN, the published numbers and the settings behind them
paper/                 paper.md, paper.tex, results_summary.md, backbones.json, figures/
docs/                  backbones.md, the pictures above, and notes/ for the two packages below
```

That is about 6,400 lines. Two further packages, four times that size, belong to another
question and are not part of the results above:

- `risk/` asks whether forest-condition history predicts clearing inside a frontier,
  beyond where clearing already is. That study is retired, and the code is kept as a record.
  Its plan is `docs/notes/PLAN.md`, its 35 tests pass, and it has no published numbers.
- `forecast/` is the OpenStreetMap and Hansen ingestion layer for the study that followed,
  planned in `docs/notes/FORECAST-PLAN.md` and unfinished, with `scripts/` holding its two
  PowerShell helpers. Parts of it are built on Windows file APIs. On Linux 8 of its 37
  modules don't import, and 164 of this repository's 755 tests can't run. GitHub only runs
  Linux, so those are not shown to pass anywhere here.

`docs/notes/` holds the plans and the adversarial review logs for both, with an index.

## What this does not do

- The taught layer learned from Global Forest Watch and is scored against it. Where that record is wrong, it
  is taught the mistake, and no number here shows it.
- It learned from 2016 against 2024 and from dry seasons between June and September. Other years and other
  seasons are untested.
- The classifier learned from European scenes and is applied to tropical forest.
- The check of the study's own pictures (`deforestation/diagnose_composites.py`) can't see clouds,
  because a cloud is a valid pixel. One of the pictures fetched since is mostly cloud and passes it.
- EuroSAT is split at random, so squares cut from the same scene can be in both training and
  test. The 98.3% may owe something to that.
- 640 m squares cannot see small or linear clearings, which holds recall down.
- Eight sites give the across-site tests almost no power.
- The NDVI baseline uses an absolute drop rule, which is the textbook one and is unfair in
  low-NDVI dry forest. A relative rule would be a fairer comparison.
- AdaBN adapts only BatchNorm statistics, and it over-detects at Mai-Ndombe (1,626
  detections against 570 reference squares). An "adapt only when the shift is large" gate
  would help.
- A ninth site, Kalimantan, was downloaded and then excluded: the only 2016 composite
  obtainable through persistent cloud needed a 65% cloud filter and is not radiometrically
  comparable to 2024. It is flagged `exclude` in `deforestation/sites.py` rather than quietly dropped.

## Sources

- EuroSAT: Helber et al., *IEEE JSTARS*, 2019.
- Forest-loss reference: Hansen et al., *Science*, 2013, through Global Forest Watch.
- Imagery: Copernicus Sentinel-2 (ESA). The study got it through the Copernicus Data Space Ecosystem, everything
  since through Microsoft's Planetary Computer and Google's public bucket.
- DINOv2: Oquab et al., *Transactions on Machine Learning Research*, 2024. Weights by Meta, Apache 2.0.
- Roads, for `forecast/` only: © OpenStreetMap contributors, Open Database License, in the extracts of
  Geofabrik. This repository keeps counts and checksums of them and no map data.

MIT licensed, see `LICENSE`.
