"""The layer that is taught what forest loss is at seven sites and scored at the eighth, on sites that are made up.

It needs torch. Without it these tests skip themselves. On GitHub they may not."""
import argparse
import json
import os

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

if os.environ.get("CI") != "true":
    pytest.importorskip("torch")

from deforestation import learn_change as change  # noqa: E402
from deforestation import ndvi_baseline, patchify  # noqa: E402
from deforestation.run_all_sites import STRIDE  # noqa: E402

DECAYS, LIMITS = [1e-3, 1e-1], np.array([0.2, 0.5, 0.8])


def made_up(seed, offset=0.0, side=16, share=0.3):
    """A site of side x side squares. Where forest was lost the first of four features drops by 3, and nothing else says so.
    `offset` is a haze over the later picture, which changes every square alike."""
    luck = np.random.default_rng(seed)
    place = np.array([(r, c) for r in range(side) for c in range(side)])
    lost = luck.random(len(place)) < share
    before, after = luck.normal(size=(2, len(place), 4))
    after[:, 0] += offset - 3 * lost
    return {"sides": [before, after], "lost": lost, "place": place}


def f1(flags, lost):
    return 2 * (flags & lost).sum() / (flags.sum() + lost.sum())


@pytest.fixture(scope="module")
def sites():
    return {name: made_up(n) for n, name in enumerate("abcd")}


@pytest.fixture(scope="module")
def learned(sites):
    return change.learn(sites, DECAYS, LIMITS)


def test_it_finds_the_loss_where_it_has_never_been(sites, learned):
    assert set(learned) == set(sites)
    for name, (flags, how) in learned.items():
        assert f1(flags, sites[name]["lost"]) > 0.75, name
        assert how["weight_decay"] in DECAYS and how["limit"] in LIMITS


def test_a_site_has_no_say_in_how_it_is_judged(sites, learned):
    """The record of the eighth site must not reach the layer, nor the way it is set up. So it is turned around here."""
    turned = {**sites, "b": {**sites["b"], "lost": ~sites["b"]["lost"]}}
    flags, how = change.learn(turned, DECAYS, LIMITS)["b"]
    assert np.array_equal(flags, learned["b"][0])
    assert how == learned["b"][1]


def test_the_others_do_have_a_say(sites, learned):
    turned = {name: {**site, "lost": ~site["lost"]} if name != "b" else site for name, site in sites.items()}
    flags, _ = change.learn(turned, DECAYS, LIMITS)["b"]
    assert f1(flags, sites["b"]["lost"]) < 0.5 < f1(learned["b"][0], sites["b"]["lost"])


def test_haze_over_a_picture_is_taken_off_by_looking_at_that_picture_alone():
    hazy = {name: made_up(n, offset=offset) for n, (name, offset) in enumerate(zip("abcd", (-6, 0, 6, 12)))}
    for name, (flags, how) in change.learn(hazy, DECAYS, LIMITS).items():
        assert how["standardised_over"] == "the picture"
        assert f1(flags, hazy[name]["lost"]) > 0.7


def test_where_the_share_of_loss_differs_the_common_scale_is_better():
    """Without haze, and with loss almost everywhere at one site and almost nowhere at another, a picture's own mean misleads."""
    uneven = {name: made_up(n, share=share) for n, (name, share) in enumerate(zip("abcde", (0.03, 0.97, 0.5, 0.9, 0.1)))}
    assert {how["standardised_over"] for _, how in change.learn(uneven, DECAYS, LIMITS).values()} == {"the sites"}


@pytest.mark.parametrize("over", change.OVER)
def test_only_squares_that_do_not_overlap_teach(sites, over):
    between = {name: {**site, "lost": np.where((site["place"] % 2 == 0).all(1), site["lost"], ~site["lost"])} for name, site in sites.items()}
    for key in "abcd":
        same = [change.teach(s, ["a", "b", "c"], over, [1e-2])[0].says(sites[key]["sides"]) for s in (sites, between)]
        assert np.array_equal(*same)


@pytest.mark.parametrize("over", change.OVER)
def test_the_layer_takes_the_features_as_they_are(over, monkeypatch):
    """The common scale is that of the sites it learned from, each year by itself, and it's folded into the weights."""
    from src import probe
    given = []
    straight = probe.fit
    monkeypatch.setattr(probe, "fit", lambda rows, lost, decay, **how: given.append((rows, straight(rows, lost, decay, **how))) or given[-1][1])
    sites = {"a": made_up(0), "b": made_up(1, offset=3), "far": made_up(2, offset=1000)}
    for site in sites.values():
        site["sides"][0][:, 1] *= 50                                                 # one feature on another scale
    layer, = change.teach(sites, ["a", "b"], over, [1e-2])
    rows, (weight, bias) = given[0]
    sides = [np.concatenate([sites[key]["sides"][n] for key in "ab"]) for n in (0, 1)]
    for n, key in enumerate("ab"):
        site, apart = sites[key], (sites[key]["place"] % 2 == 0).all(1)
        like = site["sides"] if over == "the picture" else sides
        want = np.hstack([(side - by.mean(0)) / by.std(0) for side, by in zip(site["sides"], like)])
        got = rows[:apart.sum()] if n == 0 else rows[-apart.sum():]
        assert np.allclose(got.numpy(), want[apart], atol=1e-4)
        scores = want @ weight.numpy().T + bias.numpy()
        assert layer.says(site["sides"]) == pytest.approx(np.exp(scores[:, 1]) / np.exp(scores).sum(1), abs=1e-4)
    far = layer.says(sites["far"]["sides"])
    assert (np.ptp(far) > 0.5) if over == "the picture" else (np.ptp(far) < 1e-6)      # 1000 away from all it has seen


def test_a_kept_layer_says_the_same_when_it_is_read_again(sites, tmp_path, monkeypatch):
    monkeypatch.setattr(change, "KEPT", tmp_path / "layers")
    layer, limit, how = change.finish(sites, DECAYS, LIMITS)
    change.write(change.KEPT / "colours.json", "colours", layer, limit, how)
    features, again, at = change.read("colours")
    assert (features, at) == ("colours", limit)
    new = made_up(99)
    assert again.says(new["sides"]) == pytest.approx(layer.says(new["sides"]), abs=1e-4)
    assert f1(again.says(new["sides"]) >= at, new["lost"]) > 0.75


def test_the_kept_layer_is_taught_everywhere_and_set_up_where_it_was_not(sites, monkeypatch):
    asked = []
    straight = change.teach
    monkeypatch.setattr(change, "teach", lambda s, learn_from, over, decays: asked.append((tuple(learn_from), over, tuple(decays))) or straight(s, learn_from, over, decays))
    _, limit, how = change.finish(sites, DECAYS, LIMITS)
    tried, kept = asked[:-1], asked[-1]
    assert sorted(tried) == sorted((tuple(k for k in "abcd" if k != aside), over, tuple(DECAYS)) for aside in "abcd" for over in change.OVER)
    assert kept == (tuple("abcd"), how["standardised_over"], (how["weight_decay"],))
    assert limit == how["limit"]


def test_f1_at_every_limit():
    said, lost = np.array([0.1, 0.4, 0.6, 0.9]), np.array([False, True, False, True])
    assert change.f1_at(said, lost, np.array([0.05, 0.4, 0.7, 0.95])).tolist() == pytest.approx([2 / 3, 4 / 5, 2 / 3, 0])


def picture(path, tone, seed):
    bands = np.random.default_rng(seed).uniform(200, 4000, (4, 130, 200)).astype("float32") + tone
    with rasterio.open(path, "w", driver="GTiff", width=200, height=130, count=4, dtype="float32", crs="EPSG:32720",
                       transform=from_origin(300_000, 8_900_000, 10, 10)) as out:
        out.write(bands)
    return bands


def test_a_square_is_measured_where_the_classifier_sees_it(tmp_path):
    bands = picture(tmp_path / "a.tif", 0, 1)
    patchify.patchify(str(tmp_path / "a.tif"), str(tmp_path / "a.npz"), stride=STRIDE)
    grid = np.load(tmp_path / "a.npz")
    got = change.measure(tmp_path / "a.tif", "colours")
    assert got.shape == (len(grid["grid_rc"]), 8) == (15, 8)
    for (r, c), row in zip(grid["grid_rc"], got):
        square = bands[:, r * 32:r * 32 + 64, c * 32:c * 32 + 64]
        assert row == pytest.approx([*square.mean((1, 2)), *square.std((1, 2))], rel=1e-4)


def test_greenness_is_the_ndvi_of_the_rule_that_it_stands_in_for(tmp_path, monkeypatch):
    for name, tone in (("a", 0), ("b", 900)):
        picture(tmp_path / f"{name}.tif", tone, 1)
    seen = []
    monkeypatch.setattr(ndvi_baseline, "_otsu", lambda means: seen.append(means) or 0.5)
    ndvi_baseline.baseline(str(tmp_path / "a.tif"), str(tmp_path / "b.tif"), str(tmp_path / "m.npz"))
    got = change.measure(tmp_path / "a.tif", "greenness")
    assert got.shape == (15, 2)
    assert got[:, 0] == pytest.approx(seen[0], rel=1e-5)
    assert (got[:, 1] > 0.1).all()


def test_two_kinds_of_features_stand_side_by_side(tmp_path, monkeypatch):
    monkeypatch.setattr(change, "SITES_DIR", tmp_path)
    for year, tone in ((2016, 0), (2024, 900)):
        picture(tmp_path / f"a_{year}.tif", tone, year)
    alone = {name: change.gather(name, "a", tmp_path)["sides"] for name in change.PLAIN}
    both = change.gather("+".join(change.PLAIN), "a", tmp_path)["sides"]
    for side in (0, 1):
        assert np.array_equal(both[side], np.hstack([alone[name][side] for name in change.PLAIN]))
    assert both[0].shape == (15, 10) and not np.array_equal(both[0], both[1])
    assert change.known("dinov2_small+colours") == "dinov2_small+colours"
    with pytest.raises(argparse.ArgumentTypeError, match="magic is none of"):
        change.known("colours+magic")


def test_from_the_pictures_to_the_result_files(tmp_path, monkeypatch):
    """The whole of it on four small sites, where lost forest shows as red. The record comes as a grid, the squares as a list."""
    work, lost = tmp_path / "multi", {}
    monkeypatch.setattr(change, "SITES_DIR", tmp_path)
    monkeypatch.setattr(change, "folder", lambda name: work / name)
    monkeypatch.setattr(change, "SITES", {**{key: {"biome": "made up"} for key in "abcd"}, "left out": {"exclude": True}})
    monkeypatch.setattr(change, "gfc_url", lambda key: key)
    monkeypatch.setattr(change, "DECAYS", DECAYS)
    for n, key in enumerate("abcd"):
        luck = np.random.default_rng(n)
        quarter = luck.random((7, 9)) < 0.4                                              # 64 px each, so the squares are 13 x 17
        before = luck.normal(800, 20, (4, 7 * 64, 9 * 64))
        after = before + np.stack([500 * quarter, 0 * quarter, 0 * quarter, -200 * quarter]).repeat(64, 1).repeat(64, 2)
        for year, bands in ((2016, before), (2024, after)):
            with rasterio.open(tmp_path / f"{key}_{year}.tif", "w", driver="GTiff", width=9 * 64, height=7 * 64, count=4,
                               dtype="float32", crs="EPSG:32720", transform=from_origin(300_000, 8_900_000, 10, 10)) as out:
                out.write(bands.astype("float32"))
        fine = quarter.repeat(2, 0).repeat(2, 1).astype(float)
        lost[key] = (fine[:-1, :-1] + fine[1:, :-1] + fine[:-1, 1:] + fine[1:, 1:]) / 4 >= 0.25
    asked = []

    def record(squares, url, year_a, year_b, min_loss_frac):
        asked.append((url, year_a, year_b, min_loss_frac))
        return lost[url]
    monkeypatch.setattr(change, "build_reference", record)
    monkeypatch.setattr(change, "learn", lambda sites, straight=change.learn: straight(sites, DECAYS, LIMITS))
    change.main("colours")
    assert asked == [(key, 2016, 2024, 0.25) for key in "abcd"]
    files = sorted(path.name for path in (work / "change_colours").glob("*.json"))
    assert files == [f"{key}_result.json" for key in "abcd"]
    for key in "abcd":
        row = json.loads((work / "change_colours" / f"{key}_result.json").read_text())["taught"]["0.25"]
        assert row["gfw_reference_cells"] == lost[key].sum()
        assert row["f1"] > 0.8, key
        assert row["standardised_over"] in change.OVER
