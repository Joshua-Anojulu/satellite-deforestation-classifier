"""The tables of docs/backbones.md: the arithmetic behind them, and that the page says what the counts say."""
import json
import math
import re
from statistics import mean, stdev

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from sklearn.metrics import f1_score, matthews_corrcoef

from deforestation import download_open, patchify, run_all_sites
from tools import backbones_table as tables


def flags(all_, lost, flagged, right):
    """One square a place: first the lost ones that were flagged, then the other lost ones, then the false alarms."""
    truth = np.array([1] * lost + [0] * (all_ - lost))
    said = np.array([1] * right + [0] * (lost - right) + [1] * (flagged - right) + [0] * (all_ - lost - flagged + right))
    return truth, said


@pytest.mark.parametrize("all_, lost, flagged, right", [
    (7310, 2432, 77, 39), (100, 30, 40, 20), (50, 10, 10, 10), (60, 20, 25, 0), (40, 15, 40, 15), (40, 15, 0, 0)])
def test_both_measures_agree_with_scikit_learn(all_, lost, flagged, right):
    truth, said = flags(all_, lost, flagged, right)
    assert tables.f1(flagged, right, lost) == pytest.approx(f1_score(truth, said, zero_division=0))
    assert tables.correlation(flagged, right, lost, all_) == pytest.approx(matthews_corrcoef(truth, said))


def test_flagging_everything_earns_f1_but_no_correlation():
    assert tables.f1(100, 40, 40) == pytest.approx(4 / 7)
    assert tables.correlation(100, 40, 40, 100) == 0


def test_as_many_squares_as_the_classifier_gets(tmp_path, monkeypatch):
    box = {"west": -60.0, "south": -10.0, "east": -59.97, "north": -9.975}
    monkeypatch.setitem(tables.SITES, "here", {"bbox": box})
    epsg, left, top, width, height = download_open.grid(box)
    with rasterio.open(tmp_path / "a.tif", "w", driver="GTiff", width=width, height=height, count=3, dtype="float32",
                       crs=f"EPSG:{epsg}", transform=from_origin(left, top, 10, 10)) as out:
        out.write(np.random.default_rng(0).uniform(100, 900, (3, height, width)).astype("float32"))
    patchify.patchify(str(tmp_path / "a.tif"), str(tmp_path / "a.npz"), stride=run_all_sites.STRIDE)
    assert tables.squares("here") == len(np.load(tmp_path / "a.npz")["patches"]) > 20


def written(folder, model, kind, site, **counts):
    """A result file as run_all_sites.py leaves it, with (flagged, right) for each of the three ways."""
    place = folder / model / kind
    place.mkdir(parents=True, exist_ok=True)
    row = {way: {"0.25": {"model_detected_cells": flagged, "true_positives": right, "gfw_reference_cells": 40},
                 "0.50": {"model_detected_cells": flagged, "true_positives": 1, "gfw_reference_cells": 7}}
           for way, (flagged, right) in counts.items()}
    (place / f"{site}.json").write_text(json.dumps({"biome": "", **row}))


def test_the_results_of_a_run_become_counts(tmp_path):
    written(tmp_path, "dinov2_small", "study", "rondonia", cnn=(10, 5), adabn=(20, 8), ndvi=(30, 9))
    written(tmp_path, "resnet50-42", "study", "rondonia", cnn=(11, 6), adabn=(21, 7), ndvi=(30, 9))
    written(tmp_path, "resnet50-42", "clear", "rondonia", cnn=(12, 3), adabn=(22, 2), ndvi=(31, 1))
    (tmp_path / "resnet50-42" / "eurosat.json").write_text('{"test_accuracy": 0.98256, "report": {}}')
    got = tables.collect(tmp_path)
    assert got["lost"] == {"rondonia": 40}
    assert got["eurosat"] == {"resnet50-42": {"test_accuracy": 0.9826, "test_images": 2700}}
    assert got["flagged"]["study"] == {
        "dinov2_small, as it comes": {"rondonia": [10, 5]}, "dinov2_small, with AdaBN": {"rondonia": [20, 8]},
        "ndvi": {"rondonia": [30, 9]},
        "resnet50-42, as it comes": {"rondonia": [11, 6]}, "resnet50-42, with AdaBN": {"rondonia": [21, 7]}}
    assert got["flagged"]["clear"]["ndvi"] == {"rondonia": [31, 1]}


def test_a_layer_that_was_taught_has_one_result_and_the_same_record(tmp_path):
    written(tmp_path, "dinov2_small", "study", "rondonia", cnn=(10, 5), adabn=(20, 8), ndvi=(30, 9))
    written(tmp_path, "taught-dinov2_small", "study", "rondonia", taught=(50, 30))
    got = tables.collect(tmp_path)
    assert got["lost"] == {"rondonia": 40}
    assert got["flagged"]["study"]["dinov2_small, taught the question"] == {"rondonia": [50, 30]}
    assert got["flagged"]["study"]["dinov2_small, as it comes"] == {"rondonia": [10, 5]}
    other = json.loads((tmp_path / "taught-dinov2_small" / "study" / "rondonia.json").read_text())
    other["taught"]["0.25"]["gfw_reference_cells"] = 41
    (tmp_path / "taught-dinov2_small" / "study" / "rondonia.json").write_text(json.dumps(other))
    with pytest.raises(AssertionError, match="another record"):
        tables.collect(tmp_path)


def test_ndvi_has_to_be_the_same_whoever_else_was_scored(tmp_path):
    """NDVI uses no classifier. Two results for one set of pictures would mean that the pictures weren't the same."""
    written(tmp_path, "dinov2_small", "study", "rondonia", cnn=(10, 5), adabn=(20, 8), ndvi=(30, 9))
    written(tmp_path, "resnet50-42", "study", "rondonia", cnn=(11, 6), adabn=(21, 7), ndvi=(30, 10))
    with pytest.raises(AssertionError, match="ndvi at rondonia came out in two ways"):
        tables.collect(tmp_path)


# ---- the pages and the counts that were kept ----

ROOT = tables.DATA.parents[1]
KEPT = json.loads(tables.DATA.read_text()) if tables.DATA.exists() else None


def words(name):
    return " ".join((ROOT / name).read_text(encoding="utf-8").replace("**", "").split())


def higher(name, rival, kind):
    """At how many sites the one scores higher than the other."""
    mine, other = (tables.scores(KEPT, kind, who) for who in (name, rival))
    return sum(mine[site] > other[site] for site in tables.PLACES)


def test_every_table_of_the_page_is_the_one_that_the_counts_give():
    page = (ROOT / "docs" / "backbones.md").read_text(encoding="utf-8")
    for name, table in tables.page(KEPT).items():
        assert f"<!-- {name} -->\n\n{table}\n" in page, name


def test_every_count_is_possible():
    for kind, names in KEPT["flagged"].items():
        for name, sites in names.items():
            assert set(sites) == set(tables.PLACES), (kind, name)
            for site, (flagged, right) in sites.items():
                assert 0 <= right <= min(flagged, KEPT["lost"][site]) and flagged <= tables.squares(site)
    assert set(KEPT["places"]) == {*tables.LOT, "kalimantan"}
    drawn = json.loads((ROOT / "deforestation" / "places.json").read_text())
    assert list(tables.LOT) == [f"place_{one['number']}" for one in drawn[:12]]
    for one in drawn[:12]:
        row = KEPT["places"][f"place_{one['number']}"]
        assert row["lost"] / row["squares"] == pytest.approx(one["share_lost"], abs=1e-4)


def test_the_rule_for_the_swap_says_no():
    """DINOv2 small would have to beat all five ResNet50s as they come, and all five after AdaBN."""
    wins = [all(tables.overall(KEPT, "study", f"dinov2_small, {way}") > tables.overall(KEPT, "study", f"{seed}, {way}")
                for seed in tables.seeds(KEPT)) for way in ("as it comes", "with AdaBN")]
    assert not all(wins)
    assert "As a drop-in: no." in words("docs/backbones.md")


def test_what_the_page_says_about_the_taught_layer():
    taught = "dinov2_small, taught the question"
    rivals = {"resnet50_frozen, taught the question": (6, 6), "greenness, taught the question": (7, None),
              "colours, taught the question": (5, 6), "ndvi": (4, 7)}
    for rival, (study, clear) in rivals.items():
        assert higher(taught, rival, "study") == study, rival
        assert clear in (None, higher(taught, rival, "clear")), rival
        assert tables.overall(KEPT, "study", taught) > tables.overall(KEPT, "study", rival)
        assert tables.overall(KEPT, "clear", taught) > tables.overall(KEPT, "clear", rival)
    before, after, clear = (f"{tables.overall(KEPT, kind, f'dinov2_small, {way}'):.2f}" for kind, way in (
        ("study", "as it comes"), ("study", "taught the question"), ("clear", "taught the question")))
    assert (before, after, clear) == ("0.22", "0.40", "0.51")
    assert f"goes from {before} to {after}, and to {clear}" in words("docs/backbones.md")
    readme = words("README.md")
    assert f"In the ResNet50's place it scores {before}." in readme
    assert f"Same network, same pictures: {before} became {after}, and {clear} once the clouds were taken out" in readme


def test_what_the_readme_says_about_the_first_version():
    accuracy = {f"{100 * KEPT['eurosat'][seed]['test_accuracy']:.1f}" for seed in tables.seeds(KEPT)}
    plain = mean(tables.trained(KEPT, "study", "as it comes"))
    floor = tables.overall(KEPT, "study", "every square")
    readme = words("README.md")
    assert f"it's right {' to '.join(sorted(accuracy))}% of the time" in readme
    assert f"In eight tropical forests it scores F1 {plain:.2f}, where marking every square scores {floor:.2f}." in readme
    means = [tables.overall(KEPT, kind, f"{name}, as it comes") for kind in ("study", "clear") for name in tables.CLASSIFIERS if name != "resnet50"]
    means += [mean(tables.trained(KEPT, kind, "as it comes")) for kind in ("study", "clear")]
    for page in (readme, words("docs/backbones.md")):
        assert f"no network gets above {max(means):.2f}. Calling every square lost gets {floor:.2f}." in page


def test_what_the_pages_say_about_the_twelve_places():
    layer, colours, ndvi, old = ([tables.tried(KEPT, place, name) for place in tables.LOT] for name in tables.RIVALS)
    assert [sum(a > b for a, b in zip(layer, rival)) for rival in (colours, ndvi)] == [10, 12]
    where = [(a, b) for a, b in zip(layer, old) if b is not None]
    assert (len(where), sum(a > b for a, b in where)) == (11, 10)
    middle, half = mean(layer), 2.200985 * stdev(layer) / math.sqrt(12)                      # Student's t, 11 degrees of freedom
    flagged, right, lost = (sum(KEPT["places"][place][what] if what == "lost" else KEPT["places"][place]["flagged"]["dinov2_small"][what]
                                for place in tables.LOT) for what in (0, 1, "lost"))
    docs = words("docs/backbones.md")
    assert f"Its mean F1 there is {middle:.2f}." in docs
    assert f"is {middle - half:.2f} to {middle + half:.2f}, by Student's t over the twelve places" in docs
    assert f"For this tool the 95% interval is {middle - half:.2f} to {middle + half:.2f}." in words("README.md")
    assert f"it flags {flagged:,} squares. {right:,} of them are lost in the record, {100 * right / flagged:.0f} of 100" in docs
    assert f"it finds {100 * right / lost:.0f} of 100 that are" in docs
    assert layer.index(min(layer)) == list(tables.LOT).index("place_256") and layer.index(max(layer)) == list(tables.LOT).index("place_127")


def test_the_table_at_the_top_of_the_readme():
    """At all twelve places together, in another way than tools/backbones_table.py does it."""
    assert tables.readme(KEPT) in (ROOT / "README.md").read_text(encoding="utf-8")
    rows = [line.replace("**", "").split(" | ") for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines() if line.startswith("| ")][2:7]
    assert [row[0].removeprefix("| ") for row in rows] == [label.replace("**", "") for label in tables.README.values()]
    for name, (_, finds, right, f1) in zip(tables.README, rows):
        places = [KEPT["places"][place] for place in tables.LOT]
        if name == "every square":
            counts = [(row["squares"], row["lost"], row["lost"]) for row in places]
        else:
            counts = [(*row["flagged"][name], row["lost"]) for row in places if name in row["flagged"]]
        marked, hit, lost = (sum(column) for column in zip(*counts))
        assert (finds, right) == (f"{100 * hit / lost:.0f}", f"{100 * hit / marked:.0f}"), name
        assert f1.removesuffix(" |") == f"{mean(2 * h / (m + n) for m, h, n in counts):.2f}", name
    assert float(rows[0][2]) < 50 and "More than half of what it marks isn't counted as lost" in words("README.md")


def test_the_near_misses():
    said = {}
    for share in ("0.10", "0.05", "0.01"):
        rows = [KEPT["places"][place] for place in tables.LOT]
        for row in rows:
            marked, right = row["flagged"]["dinov2_small"]
            assert right <= row["smaller_losses"][share][0] <= marked and row["lost"] <= row["smaller_losses"][share][1] <= row["squares"]
        said[share] = (f"{100 * sum(row['smaller_losses'][share][0] for row in rows) / sum(row['flagged']['dinov2_small'][0] for row in rows):.0f}",
                       f"{100 * sum(row['smaller_losses'][share][1] for row in rows) / sum(row['squares'] for row in rows):.0f}")
    ten, five, one = said.values()
    assert f"{ten[0]} of 100 marked squares lost at least a tenth of their area, against {ten[1]} of 100 squares in general." in words("README.md")
    marked, right, lost = (sum(row["flagged"]["dinov2_small"][0] for row in rows), sum(row["flagged"]["dinov2_small"][1] for row in rows), sum(row["lost"] for row in rows))
    every = sum(row["squares"] for row in rows)
    wrong = f"{100 * (marked - right) / (every - lost):.0f}"
    assert f"of 100 squares that weren't lost it marks {wrong}, so where little forest was lost, most of its marks are wrong" in words("README.md")
    docs = words("docs/backbones.md")
    assert f"over the twelve it's {100 * lost / every:.0f} of 100. Of 100 squares that weren't lost the layer marks {wrong}" in docs
    eleven = [tables.tried(KEPT, place, "dinov2_small") for place in tables.LOT if tables.tried(KEPT, place, "ndvi, as in the study") is not None]
    assert len(eleven) == 11 and f"mean is over eleven places, at which the layer has {mean(eleven):.2f}" in docs
    assert f"Of 100 marks {ten[0]} have at least 10% of their area lost, {five[0]} at least 5% and {one[0]} at least 1%." in docs
    assert f"Of 100 squares in general it's {ten[1]}, {five[1]} and {one[1]}." in docs


def test_the_infrared_is_a_tie():
    alone, both = (tables.scores(KEPT, "clear", f"{name}, taught the question") for name in ("dinov2_small", "dinov2_small+colours"))
    wins = sum(both[site] > alone[site] for site in tables.PLACES)
    assert mean(both.values()) > mean(alone.values()) and wins < 6
    assert f"the mean goes from {mean(alone.values()):.2f} to {mean(both.values()):.2f}, but it's higher at only {wins} of the 8 sites" in words("docs/backbones.md")


def test_the_page_with_all_twelve_places():
    page = (ROOT / "docs" / "places.md").read_text(encoding="utf-8")
    names = re.findall(r"^## (.+): (0\.\d\d)$", page, flags=re.M)
    label = {**tables.LOT, "kalimantan": "Central Kalimantan, Indonesia, the ninth site of the study"}
    key = {name: place for place, name in label.items()}
    assert sorted(key[name] for name, _ in names) == sorted(KEPT["places"])
    scores = [tables.tried(KEPT, key[name], "dinov2_small") for name, _ in names]
    assert [f"{score:.2f}" for score in scores] == [f1 for _, f1 in names]
    assert scores[:12] == sorted(scores[:12], reverse=True) and key[names[12][0]] == "kalimantan"
    box = {f"place_{one['number']}": one["bbox"] for one in json.loads((ROOT / "deforestation" / "places.json").read_text())}
    box["kalimantan"] = tables.SITES["kalimantan"]["bbox"]
    for (name, _), part in zip(names, page.split("\n## ")[1:]):
        row = KEPT["places"][key[name]]
        marked, right = row["flagged"]["dinov2_small"]
        assert f"It finds {right:,} of {row['lost']:,} lost squares ({100 * right / row['lost']:.0f}%), and {100 * right / marked:.0f} of 100 marks are right." in part
        assert " ".join(f"{box[key[name]][side]:g}" for side in ("west", "south", "east", "north")) in part
        picture = re.search(r"\]\((places/[\w-]+\.jpg)\)", part)[1]
        assert (ROOT / "docs" / picture).stat().st_size > 50_000


def test_every_link_of_these_pages_leads_somewhere():
    for name in ("README.md", "docs/backbones.md", "docs/places.md", "docs/study.md"):
        page = ROOT / name
        for link in re.findall(r"\]\((?!https?:)([^)#]+)(?:#[^)]*)?\)", page.read_text(encoding="utf-8")):
            assert (page.parent / link).exists(), f"{name}: {link}"


def test_what_came_back_of_the_study():
    plain, adapted = tables.WAYS["cnn"], tables.WAYS["adabn"]

    def at(site, way, *kinds):
        return [tables.scores(KEPT, kind, f"{seed}, {way}")[site] for seed in tables.seeds(KEPT) for kind in kinds]

    def span(site, way, *kinds):
        got = at(site, way, *kinds)
        return f"{min(got):.2f} to {max(got):.2f}"
    every, all_lost = tuple(tables.KINDS), f"{tables.scores(KEPT, 'study', 'every square')['mai_ndombe_drc']:.2f}"
    cloudy, clear = (mean(at("tshopo_drc", plain, kind)) for kind in ("study", "clear"))
    times = {3: "three", 4: "four", 5: "five"}[len(tables.seeds(KEPT))]
    study, docs = words("docs/study.md"), words("docs/backbones.md")
    for sentence in (f"the network was trained {times} more times. At Mai-Ndombe the collapse mostly comes back: {span('mai_ndombe_drc', plain, *every)}, where marking every square scores {all_lost}",
                     f"At Tshopo it gets {cloudy:.2f} while clouds cover the picture of 2024, and {clear:.2f} without them",
                     f"At Gran Chaco it no longer collapses ({mean(at('gran_chaco_paraguay', plain, 'study')):.2f})",
                     f"it falls to {span('riau_sumatra', plain, 'study')} while the clouds are in the picture, and has {span('riau_sumatra', plain, 'clear')} without them"):
        assert sentence in study, sentence
    gains = [f"{mean(tables.trained(KEPT, kind, way)):.2f}" for kind in ("study", "clear") for way in (plain, adapted)]
    for sentence in (f"to {span('riau_sumatra', plain, 'study')} at Riau, which had 0.25 in the study, and to {span('tshopo_drc', plain, 'study')} at Tshopo, which had 0.00",
                     f"Without the clouds it's {span('riau_sumatra', plain, 'clear')} and {span('tshopo_drc', plain, 'clear')}.",
                     f"get {span('mai_ndombe_drc', plain, *every)} there on the three kinds of pictures, {mean(at('mai_ndombe_drc', plain, *every)):.2f} on average, where calling every square lost gets {all_lost}",
                     f"Gran Chaco, 0.00 in the study as well, has {span('gran_chaco_paraguay', plain, *every)} on all three kinds",
                     f"(to {span('tshopo_drc', adapted, 'study')}) and Mai-Ndombe without them (to {span('mai_ndombe_drc', adapted, 'clear')})",
                     f"it gains nothing: {gains[0]} without it and {gains[1]} with it, and {gains[2]} and {gains[3]} once the clouds are out",
                     f"NDVI's mean is {tables.overall(KEPT, 'study', 'ndvi'):.2f} here and was 0.34 in the study"):
        assert sentence in docs, sentence
    # what the words say, whatever the numbers are
    assert mean(at("mai_ndombe_drc", plain, *every)) < float(all_lost)
    for site in ("riau_sumatra", "tshopo_drc"):
        assert max(at(site, plain, "study")) < min(at(site, plain, "clear")), site
    assert mean(at("tshopo_drc", adapted, "study")) > cloudy + 0.1
    assert mean(at("mai_ndombe_drc", adapted, "clear")) > mean(at("mai_ndombe_drc", plain, "clear")) + 0.05
    assert float(gains[1]) <= float(gains[0]) + 0.01 and float(gains[3]) <= float(gains[2])
    assert min(at("gran_chaco_paraguay", plain, *every)) > 0.5


def test_calling_every_square_lost_beats_the_classifier_of_the_study():
    """0.17 is the mean that the study found for it. tests/test_published_numbers.py holds that one."""
    floor = tables.overall(KEPT, "study", "every square")
    assert f"{floor:.2f}" == "0.19"
    assert f"marking every square scores {floor:.2f} on average at these sites, more than the classifier's 0.17" in words("docs/study.md")


def test_the_kept_layer_is_as_small_as_the_readme_says():
    from deforestation import learn_change
    path = learn_change.KEPT / "dinov2_small.json"
    kept = json.loads(path.read_text())
    readme = words("README.md")
    assert f"a logistic regression on those {len(kept['weight']):,} numbers, {len(path.read_bytes()) / 1024:.0f} KB in all" in readme
    apart = sum((width // 64) * (height // 64) for *_, width, height in (tables.grid(tables.SITES[site]["bbox"]) for site in tables.PLACES))
    assert f"It learned from {apart:,} squares at eight forests." in readme
