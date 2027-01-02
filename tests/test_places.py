"""The lot that draws places for the third test of docs/backbones.md, and the command that looks at any place."""
import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

import config
from deforestation import learn_change, patchify, places, watch
from deforestation.download_open import grid
from deforestation.run_all_sites import STRIDE
from deforestation.sites import SITES
from deforestation.validate_gfw import build_reference

BOX = {"west": -60.06, "south": -10.05, "east": -60.01, "north": -10.01}


def scene(path, box, bands):
    """A picture of the box, as download_open.py writes it. `bands`: a function of (band, height, width)."""
    epsg, left, top, width, height = grid(box)
    with rasterio.open(path, "w", driver="GTiff", width=width, height=height, count=4, dtype="float32", crs=f"EPSG:{epsg}",
                       transform=from_origin(left, top, 10, 10)) as out:
        for band in range(4):
            out.write(bands(band, height, width).astype("float32"), band + 1)


def test_on_a_stranger_s_computer_everything_goes_into_data():
    if config.STUDY_ROOT.is_dir():
        pytest.skip("this is the machine of the study")
    root = Path(__file__).resolve().parents[1]
    ask = [sys.executable, "-c", "import config; print(config.DEFO_DIR)"]
    for value, want in ((None, root / "data"), ("elsewhere", Path("elsewhere"))):
        env = {name: v for name, v in os.environ.items() if name != "SATCLF_DATA_ROOT"} | ({"SATCLF_DATA_ROOT": value} if value else {})
        said = subprocess.run(ask, cwd=root, env=env, capture_output=True, text=True, check=True).stdout.strip()
        assert Path(said) == want / "deforestation"
    assert "data/" in (root / ".gitignore").read_text().split()


def test_the_tile_of_the_record_is_the_one_the_study_read():
    for key, site in SITES.items():
        assert places.tile(site["bbox"]) == site["gfc_tile"], key
    for crossing in ({**BOX, "west": -60.06, "east": -59.9}, {**BOX, "south": -10.05, "north": -9.9}):
        with pytest.raises(ValueError, match="two tiles"):
            places.tile(crossing)


def test_the_grid_without_a_picture_is_the_grid_of_the_picture(tmp_path):
    scene(tmp_path / "a.tif", BOX, lambda band, h, w: np.random.default_rng(band).uniform(1, 9, (h, w)))
    patchify.patchify(str(tmp_path / "a.tif"), str(tmp_path / "a.npz"), stride=STRIDE)
    with_picture, without = np.load(tmp_path / "a.npz"), np.load(places.squares(BOX))
    for name in ("grid_rc", "grid_shape"):
        assert with_picture[name].tolist() == without[name].tolist()
    assert np.allclose(with_picture["geo_bounds"], without["geo_bounds"])
    assert str(with_picture["crs"]) == str(without["crs"])


def write_record(path, years):
    """A tile of the record that begins at 60 W, 10 S, with the given years of loss in its corner."""
    full = np.zeros((400, 400), np.uint8)
    full[:years.shape[0], :years.shape[1]] = years
    with rasterio.open(path, "w", driver="GTiff", width=400, height=400, count=1, dtype="uint8", crs="EPSG:4326",
                       transform=from_origin(-60.1, -10.0, 0.00025, 0.00025)) as out:
        out.write(full, 1)


def test_the_share_of_squares_that_the_record_has_as_lost(tmp_path, monkeypatch):
    monkeypatch.setattr(places, "GFC_BASE", str(tmp_path / "{tile}.tif"))
    years = np.zeros((400, 400), np.uint8)
    years[:, 200:] = 20                                              # the eastern part, in 2020
    write_record(tmp_path / "10S_070W.tif", years)
    want = build_reference(places.squares(BOX), str(tmp_path / "10S_070W.tif"), 2016, 2024, min_loss_frac=0.25).mean()
    assert places.share_lost(BOX) == pytest.approx(want)
    assert 0.5 < want < 0.95
    thin = np.where(np.arange(400) % 10 < 3, years, 0).astype(np.uint8)          # 30% of the eastern half, 15% of all
    write_record(tmp_path / "10S_070W.tif", thin)
    assert places.share_lost(BOX) == pytest.approx(want, abs=0.1)
    for year in (16, 25):                                            # before 2017 and after 2024 don't count
        write_record(tmp_path / "10S_070W.tif", np.where(years > 0, year, 0).astype(np.uint8))
        assert places.share_lost(BOX) == 0
    asked = []
    monkeypatch.setattr(places, "build_reference", lambda *a, **k: asked.append(1) or np.array([1.0]))
    years[:] = 0
    years[:3, :] = 20
    write_record(tmp_path / "10S_070W.tif", years)
    assert places.share_lost(BOX) == 0 and not asked                 # so little is lost that no one has to count squares


def test_the_open_sea_has_no_tile_and_any_other_trouble_is_trouble(monkeypatch):
    def refuse(why):
        def no(path):
            raise rasterio.errors.RasterioIOError(why)
        monkeypatch.setattr(places.rasterio, "open", no)
    refuse("HTTP response code: 404")
    assert places.share_lost(BOX) == 0
    refuse("HTTP response code: 503")
    with pytest.raises(rasterio.errors.RasterioIOError):
        places.share_lost(BOX)


def test_the_lot_is_the_same_every_time_and_keeps_its_rules(monkeypatch):
    monkeypatch.setattr(places, "share_lost", lambda box: 0.2 if int(100 * abs(box["west"])) % 5 == 0 else 0.0299)
    first, again = (list(itertools.islice(places.draw(), 30)) for _ in range(2))
    assert first == again != list(itertools.islice(places.draw(seed=1), 30))
    numbers = [drawn for drawn, _, _ in first]
    assert numbers == sorted(set(numbers)) and numbers[-1] > 60       # the numbers count those that were thrown back too
    north, south = (site["bbox"][side] for site, side in ((SITES["tshopo_drc"], "north"), (SITES["gran_chaco_paraguay"], "south")))
    for n, (_, box, share) in enumerate(first):
        assert share >= 0.03
        assert south <= box["south"] < box["north"] <= north and -180 <= box["west"] < box["east"] <= 180
        assert (round(box["east"] - box["west"], 4), round(box["north"] - box["south"], 4)) == (0.25, 0.25)
        assert not any(places.touches(box, other) for other in [*places.STUDY, *(b for _, b, _ in first[:n])])


def test_no_two_places_touch_even_where_they_are_large(monkeypatch):
    monkeypatch.setattr(places, "share_lost", lambda box: 0.2)
    monkeypatch.setattr(places, "SIZE", 4)
    boxes = [box for _, box, _ in itertools.islice(places.draw(), 40)]
    assert not any(places.touches(a, b) for a, b in itertools.combinations(boxes, 2))


def test_a_place_next_to_a_site_of_the_study_is_thrown_back(monkeypatch):
    site = SITES["rondonia"]["bbox"]
    beside, beyond = ({**site, "west": site["west"] + d, "east": site["east"] + d} for d in (0.2, 0.3))
    assert places.touches(beside, site) and not places.touches(beyond, site)
    assert SITES["kalimantan"]["bbox"] in places.STUDY


@pytest.fixture(autouse=True)
def the_sites_stay_as_they_are():
    """A box that somebody asks for joins the sites of the study for as long as the command runs."""
    before = dict(SITES)
    yield
    SITES.clear()
    SITES.update(before)


@pytest.fixture()
def here(tmp_path, monkeypatch):
    """A place whose eastern half turned from green to bare, and a layer that looks at the near infrared."""
    monkeypatch.setitem(SITES, "here", {"bbox": BOX, "gfc_tile": "10S_070W", "biome": "made up"})
    for module in (watch, learn_change):
        monkeypatch.setattr(module, "SITES_DIR", tmp_path / "sites")
        monkeypatch.setattr(module, "folder", lambda name: tmp_path / name)
    monkeypatch.setattr(learn_change, "KEPT", tmp_path / "layers")
    weight = np.zeros(16)
    weight[3], weight[11] = 0.01, -0.01                              # the mean of the fourth band in 2016 and in 2024
    learn_change.write(tmp_path / "layers" / "dinov2_small.json", "colours", learn_change.Layer(weight, -10, False), 0.5, {})
    learn_change.write(tmp_path / "layers" / "colours.json", "colours", learn_change.Layer(-weight, 0, False), 0.5, {})
    fetched = []

    def download(key, period, tag, where, kind):
        fetched.append((key, period, tag, kind))

        def bands(band, h, w):
            out = np.full((h, w), [400, 600, 300, 3000][band], dtype=float) + np.random.default_rng(band).uniform(0, 50, (h, w))
            if tag == "2024":
                out[:, w // 2:] = [2000, 1500, 1200, 1000][band]
            return out
        scene(where / f"{key}_{tag}.tif", SITES[key]["bbox"], bands)
        (where / f"{key}_{tag}.json").write_text(json.dumps({"kind": kind, "never_clear": 0.0}))
    monkeypatch.setattr(watch, "download", download)
    return fetched


def test_any_box_becomes_a_picture_and_a_map(here, tmp_path, capsys):
    watch.look_at([BOX[side] for side in ("west", "south", "east", "north")])
    key = "-60.06_-10.05_-60.01_-10.01"
    assert here == [(key, ("2016-06-01", "2016-09-30"), "2016", "clear"), (key, ("2024-06-01", "2024-09-30"), "2024", "clear")]
    shapes = json.loads((tmp_path / "watch" / f"{key}.geojson").read_text())["features"]
    middle = (BOX["west"] + BOX["east"]) / 2
    centres = [np.mean(shape["geometry"]["coordinates"][0][:4], axis=0) for shape in shapes]
    assert shapes and all(x > middle - 0.001 for x, _ in centres)
    assert min(y for _, y in centres) > BOX["south"] - 0.003 and max(y for _, y in centres) < BOX["north"] + 0.003
    said = capsys.readouterr().out
    assert f"{len(shapes):,} of " in said and f"{os.path.relpath(tmp_path / 'watch' / key)}.png" in said
    from PIL import Image
    with Image.open(tmp_path / "watch" / f"{key}.png") as image:
        assert image.width == 3 * 900 + 2 * 16
        pixels = np.asarray(image.convert("RGB")).astype(int)
    row = pixels[pixels.shape[0] // 2]
    forest, bare, flagged = row[200], row[916 + 750], row[1832 + 750]
    assert np.abs(row[750] - forest).max() < 40                      # 2016: one forest from end to end
    assert bare.sum() > forest.sum() + 200                           # 2024: bare in the east
    assert flagged[0] > flagged[1] and np.abs(row[1832 + 200] - row[916 + 200]).max() < 15


@pytest.mark.parametrize("box, why", [
    ((-63.1, -10.0, -62.85, -9.78), ""), ((-62.85, -10.0, -63.1, -9.78), "order"), ((-63.1, -9.78, -62.85, -10.0), "order"),
    ((-10.0, -63.1, -9.78, -62.85), ""), ((-63.1, -10.0, -62.75, -9.78), "between 0.1 and 0.3 degrees"),
    ((-63.1, -10.0, -62.85, -9.95), "between 0.1 and 0.3 degrees"), ((-60.3, -9.9, -60.2, -9.8), ""), ((-60.3, -9.9, -60.0, -9.6), "")])
def test_a_box_that_can_t_be_looked_at(box, why):
    assert why in watch.trouble(*box) and bool(why) == bool(watch.trouble(*box))


def test_it_says_when_a_box_lies_where_the_layer_has_never_been(here, capsys):
    watch.look_at([BOX[side] for side in ("west", "south", "east", "north")])
    assert "Careful" not in capsys.readouterr().out
    north = {"west": 10.01, "south": 46.01, "east": 10.06, "north": 46.05}
    watch.look_at([north[side] for side in ("west", "south", "east", "north")])
    assert "taught and tried between 22.3 degrees south and 0.55 north" in capsys.readouterr().out


def test_two_boxes_that_nearly_agree_are_two_boxes(here, tmp_path):
    for shift in (0, 0.00001):
        watch.look_at([BOX["west"] + shift, BOX["south"], BOX["east"] + shift, BOX["north"]])
    assert len(list((tmp_path / "watch").glob("*.png"))) == 2 and len(here) == 4


@pytest.mark.parametrize("year", ["2016", "2024"])
def test_what_a_picture_does_not_show_is_not_judged(year, here, tmp_path, monkeypatch, capsys):
    """The eastern half is bare in 2024. Here the north is missing in one of the two pictures. Where it's missing in 2024,
    this layer would take all of it for lost. And clouds were left in 2024."""
    straight = watch.download

    def holey(key, period, tag, where, kind):
        straight(key, period, tag, where, kind)
        with rasterio.open(where / f"{key}_{tag}.tif", "r+") as out:
            if tag == year:
                for band in (1, 2, 3, 4):
                    out.write(np.zeros((200, out.width), "float32"), band, window=((0, 200), (0, out.width)))
        if tag == "2024":
            (where / f"{key}_{tag}.json").write_text(json.dumps({"kind": kind, "never_clear": 0.123}))
    monkeypatch.setattr(watch, "download", holey)
    watch.look_at([BOX[side] for side in ("west", "south", "east", "north")])
    said = capsys.readouterr().out
    shapes = json.loads(next((tmp_path / "watch").glob("*.geojson")).read_text())["features"]
    north = max(y for shape in shapes for _, y in shape["geometry"]["coordinates"][0])
    assert shapes and north < BOX["north"] - 0.009                               # 200 pixels are two kilometres, or 0.018 degrees
    rows, across = np.load(next((tmp_path / "watch").glob("*_2016.npz")))["grid_shape"]
    hidden = sum((min(r * 32 + 64, 200) - r * 32) / 64 > 0.1 for r in range(rows) if r * 32 < 200)
    assert f"{hidden * across:,} squares could not be judged" in said
    assert "over 12% of the box no day of 2024 was clear" in said and "no day of 2016" not in said


def test_a_picture_of_another_kind_is_not_looked_at(here, tmp_path):
    (tmp_path / "sites").mkdir()
    (tmp_path / "sites" / "here_2016.json").write_text('{"kind": "study"}')
    with pytest.raises(FileExistsError, match="of the kind 'study', not 'clear'"):
        watch.fetch("here")
    assert not here


def test_it_says_so_when_there_is_no_picture(here, monkeypatch):
    def nothing(*a):
        raise watch.NoScene("sea 2016: no scene with at most 100% cloud")
    monkeypatch.setattr(watch, "download", nothing)
    with pytest.raises(SystemExit, match="There is no picture of this box .*is the order west south east north"):
        watch.look_at([BOX[side] for side in ("west", "south", "east", "north")])


def test_the_path_is_told_even_if_windows_has_it_on_another_drive(monkeypatch):
    assert watch.near(Path.cwd() / "a" / "b") == os.path.join("a", "b")

    def other_drive(path):
        raise ValueError("path is on mount 'D:', start on mount 'C:'")
    monkeypatch.setattr(watch.os.path, "relpath", other_drive)
    assert watch.near(Path("/a/b")) == Path("/a/b")


def test_the_third_test_takes_the_first_twelve_places():
    """The lot has twenty, and the ones after the twelfth were only there to step in."""
    import runpy
    tried = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "argv", ["watch.py", "--places"])
        patch.setattr(watch.learn_change, "read", lambda name: pytest.fail("no layer is needed here"))
        from deforestation import download_open
        patch.setattr(download_open, "download", lambda key, *a: tried.append(key) or (_ for _ in ()).throw(download_open.NoScene(key)))
        patch.setattr(download_open, "there", lambda *a: False)
        patch.delitem(sys.modules, "deforestation.watch")
        runpy.run_module("deforestation.watch", run_name="__main__")
    numbers = [one["number"] for one in json.loads(places.DRAWN.read_text())]
    assert tried == [f"place_{number}" for number in numbers[:12]] and len(numbers) == 20


def test_every_map_gets_its_own_panel_in_the_order_given(here):
    watch.fetch("here")
    west, east = np.zeros((2, 14, 17), bool)
    west[4:8, 2:6] = east[4:8, 10:14] = True
    pixels = np.asarray(watch.paint("here", {"west": west, "east": east}, width=560, across=2)).astype(int)
    for top in (0, (pixels.shape[0] - 16) // 2 + 16):                                # and its name in the corner
        for left in (0, 576):
            corner = pixels[top:top + 40, left:left + 60]
            assert (corner.min(axis=2) > 250).any() and (corner.max(axis=2) < 5).any()
    half, scale = (pixels.shape[0] - 16) // 2, 560 / grid(BOX)[3]
    for left, c in ((0, 2), (576, 10)):
        top = half + 16
        middle, rim = ((round(top + (r * 32) * scale), round(left + (q * 32) * scale)) for r, q in ((6, c + 2), (6, c + 0.13)))
        other = middle[0], middle[1] + (1 if c == 2 else -1) * round(8 * 32 * scale)
        plain = {spot: pixels[spot[0] - half - 16, spot[1] % 576 + 576] for spot in (middle, other)}
        assert np.abs(pixels[rim] - watch.TINT).max() < 40                          # the edge is solid
        assert 20 < np.abs(pixels[middle] - plain[middle]).max() < 120              # the inside is tinted
        assert np.abs(pixels[other] - plain[other]).max() < 15                      # and the other map's part is not


def test_a_square_lies_where_it_says(here, tmp_path):
    (tmp_path / "sites").mkdir()
    watch.fetch("here")
    epsg, left, top, *_ = grid(BOX)
    shape, = watch.outline("here", np.array([False, True]), np.array([[0, 0], [2, 3]]))["features"]
    from rasterio.warp import transform
    xs, ys = transform("EPSG:4326", f"EPSG:{epsg}", *zip(*shape["geometry"]["coordinates"][0]))
    assert (min(xs), max(xs)) == pytest.approx((left + 3 * 320, left + 3 * 320 + 640), abs=0.5)
    assert (min(ys), max(ys)) == pytest.approx((top - 2 * 320 - 640, top - 2 * 320), abs=0.5)


def test_flagged_squares_that_overlap_count_once():
    place = np.array([[0, 0], [0, 1], [1, 0], [1, 1], [2, 2]])
    cells = watch.union(np.array([True, True, False, False, True]), place)
    assert cells.astype(int).tolist() == [[1, 1, 1, 0], [1, 1, 1, 0], [0, 0, 1, 1], [0, 0, 1, 1]]


def test_the_layer_and_its_rivals_are_held_against_the_record(here, tmp_path, monkeypatch):
    def record(path, url, year_a, year_b, min_loss_frac):
        assert (url, year_a, year_b) == (learn_change.gfc_url("here"), 2016, 2024)
        rows, across = np.load(path)["grid_shape"]
        return np.tile(np.arange(across) >= across // 2 + 1 - {0.25: 0, 0.1: 1, 0.05: 2, 0.01: 9}[min_loss_frac], (rows, 1))
    monkeypatch.setattr(learn_change, "build_reference", record)
    straight, maps = watch.paint, []
    monkeypatch.setattr(watch, "paint", lambda key, flagged, **how: maps.append(flagged) or straight(key, flagged, **how))
    got = watch.try_places(["here"])["here"]
    grid_shape = np.load(tmp_path / "places" / "here_2024.npz")["grid_shape"]
    assert got["squares"] == grid_shape.prod()
    assert got["dinov2_small"]["f1"] > 0.75 and got["ndvi"]["f1"] > 0.75
    flagged, lost = maps[0].values()
    assert list(maps[0]) == ["marked", "lost in the record"]
    assert lost.sum() < flagged.sum() and lost.any(0).argmax() == grid_shape[1] // 2 + 1
    assert got["colours"]["true_positives"] == 0                                # this one was made to say the opposite
    lost_squares = got["dinov2_small"]["gfw_reference_cells"]
    near, right, marked = got["smaller_losses"], got["dinov2_small"]["true_positives"], got["dinov2_small"]["model_detected_cells"]
    assert right < near["0.10"][0] <= near["0.05"][0] <= near["0.01"][0] == marked
    assert near["0.10"][0] - right == grid_shape[0]                             # one more column of squares
    assert [near[share][1] - lost_squares for share in ("0.10", "0.05", "0.01")] == [grid_shape[0] * columns for columns in (1, 2, 9)]
    assert got["ndvi, as in the study"] == got["ndvi"]                          # here both kinds look the same
    assert [(tag, kind) for _, _, tag, kind in here] == [("2016", "clear"), ("2024", "clear"), ("2016", "study"), ("2024", "study")]
    from PIL import Image
    with Image.open(tmp_path / "places" / "here.jpg") as image:                 # 2016, 2024 / the layer, the record
        assert image.width == 2 * 560 + 16
        pixels = np.asarray(image.convert("RGB")).astype(int)
    half = (pixels.shape[0] - 16) // 2
    for left in (0, 576):
        for x, tinted in ((130, False), (460, True)):
            plain, shown = pixels[half // 2, 576 + x], pixels[half + 16 + half // 2, left + x]
            assert ((shown - plain)[0] - (shown - plain)[1] > 15) == tinted


def test_a_place_with_a_hole_in_its_picture_gets_no_try(here, tmp_path, monkeypatch, capsys):
    straight = watch.download

    def holey(key, period, tag, where, kind):
        straight(key, period, tag, where, kind)
        if tag == "2016":
            with rasterio.open(where / f"{key}_2016.tif", "r+") as out:
                out.write(np.zeros((8, out.width), "float32"), 1, window=((0, 8), (0, out.width)))
    monkeypatch.setattr(watch, "download", holey)
    assert watch.try_places(["here"]) == {}
    assert '{"no_picture": 0.0' in capsys.readouterr().out

    def nothing(*a):
        raise watch.NoScene("here 2016: no scene with at most 100% cloud")
    for file in (tmp_path / "sites").iterdir():
        file.unlink()
    monkeypatch.setattr(watch, "download", nothing)
    assert watch.try_places(["here"]) == {}
    assert "no scene" in capsys.readouterr().out
