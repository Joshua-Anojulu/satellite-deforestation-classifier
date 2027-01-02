"""The composites that are worked out here instead of asked for, with an archive made up for the purpose."""
import json
import time
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from deforestation import download_open as archive
from deforestation.run_all_sites import STRIDE
from deforestation.patchify import PATCH
from deforestation.sites import SITES

LEFT, TOP, ZONE = 300_000, 8_900_000, 32720


def scene(day="2016-07-01", tile="20LMP", cloud=10.0, version="02.12", zone=ZONE, clock="14:07:11", **assets):
    return {"id": f"S2A {day} {tile} {version}", "assets": {band: {"href": path} for band, path in assets.items()},
            "properties": {"datetime": f"{day}T{clock}.024000Z", "s2:mgrs_tile": tile, "eo:cloud_cover": cloud,
                           "s2:processing_baseline": version, "proj:epsg": zone}}


def write(path, pixels, left=LEFT, top=TOP, size=10, zone=ZONE):
    pixels = np.asarray(pixels, dtype=np.uint16)
    with rasterio.open(path, "w", driver="GTiff", width=pixels.shape[1], height=pixels.shape[0], count=1, dtype="uint16",
                       crs=f"EPSG:{zone}", transform=from_origin(left, top, size, size)) as out:
        out.write(pixels, 1)
    return str(path)


def squares(pixels):
    return len(range(0, pixels - PATCH + 1, STRIDE))


def test_the_grid_has_as_many_squares_as_the_record_of_the_study_says():
    record = " ".join((Path(__file__).resolve().parents[1] / "paper" / "results_summary.md").read_text("utf-8").split())
    assert "(6,300 cells vs 1,596; same footprint, 2x grid resolution)" in record
    epsg, left, top, width, height = archive.grid(SITES["rondonia"]["bbox"])
    assert epsg == 32720
    assert squares(width) * squares(height) == 6300
    assert (width // PATCH) * (height // PATCH) == 1596


@pytest.mark.parametrize("key", SITES)
def test_the_grid_lies_on_the_lattice_and_holds_the_whole_box(key):
    epsg, left, top, width, height = archive.grid(SITES[key]["bbox"])
    assert left % 10 == top % 10 == 0
    from rasterio.warp import transform
    box = SITES[key]["bbox"]
    corners = [(box[x], box[y]) for x in ("west", "east") for y in ("south", "north")]
    xs, ys = transform("EPSG:4326", f"EPSG:{epsg}", *zip(*corners))
    assert left <= min(xs) and max(xs) <= left + 10 * width
    assert top - 10 * height <= min(ys) and max(ys) <= top
    assert (epsg > 32700) == (box["north"] <= 0)


def test_only_clear_scenes_in_the_zone_of_the_box_are_used():
    found = [scene(cloud=25.0), scene("2016-07-11", cloud=25.1), scene("2016-07-21", zone=32719)]
    assert list(archive.choose(found, ZONE, 25)) == ["2016-07-01"]


def test_a_photograph_that_the_archive_holds_twice_counts_once_in_its_newest_version():
    old, new = scene(version="02.12"), scene(version="05.00")
    for order in ([old, new], [new, old]):
        assert archive.choose(order, ZONE, 25) == {"2016-07-01": [new]}


def test_what_was_photographed_on_one_day_is_one_picture():
    north, south, later = scene(tile="20LMQ"), scene(tile="20LMP"), scene("2016-07-11")
    assert archive.choose([later, north, south], ZONE, 25) == {"2016-07-01": [south, north], "2016-07-11": [later]}


@pytest.mark.parametrize("version, has", [("02.12", False), ("03.01", False), ("04.00", True), ("05.11", True), ("10.00", True)])
def test_the_thousand_is_in_every_version_since_the_fourth(version, has):
    assert archive.shifted(version) is has


def test_one_day_takes_the_shift_off_and_keeps_nothing_apart_from_dark():
    first = np.array([[0, 1500, 900]], dtype=np.uint16)        # nothing, a pixel, one that is darker than the shift
    second = np.array([[1200, 9999, 0]], dtype=np.uint16)
    assert archive.one_day([first, second], [True, True]).tolist() == [[200, 500, 1]]
    assert archive.one_day([first, second], [False, True]).tolist() == [[200, 1500, 900]]
    assert np.isnan(archive.one_day([first], [True])).tolist() == [[True, False, False]]


def test_the_median_is_over_the_days_that_saw_the_pixel():
    nothing = np.nan
    days = [np.array([[1, 10, nothing]], np.float32), np.array([[3, nothing, nothing]], np.float32), np.array([[8, 20, nothing]], np.float32)]
    assert archive.point(days).tolist() == [[3, 15, 0]]


@pytest.mark.parametrize("share", [0.5, 0.25])
def test_the_strips_don_t_show_and_the_value_is_the_one_numpy_finds(share):
    days = np.random.default_rng(0).uniform(1, 9, size=(6, 200, 7)).astype(np.float32)
    days[np.random.default_rng(1).random(days.shape) < 0.3] = np.nan                    # clouds, or the edge of a scene
    days[0, np.isnan(days).all(axis=0)] = 5
    assert archive.point(list(days), share) == pytest.approx(np.nanpercentile(days, 100 * share, axis=0), rel=1e-6)


def test_a_scene_is_read_onto_the_grid_wherever_it_lies(tmp_path):
    pixels = np.arange(1, 31).reshape(5, 6)
    path = write(tmp_path / "scene.tif", pixels)
    whole = archive.read(path, ZONE, LEFT, TOP, 6, 5)
    assert whole.tolist() == pixels.tolist()
    inside = archive.read(path, ZONE, LEFT + 20, TOP - 10, 2, 3)
    assert inside.tolist() == pixels[1:4, 2:4].tolist()
    beyond = archive.read(path, ZONE, LEFT - 20, TOP + 10, 4, 3)           # two columns and one row before the scene begins
    assert beyond.tolist() == [[0, 0, 0, 0], [0, 0, 1, 2], [0, 0, 7, 8]]
    assert not archive.read(path, ZONE, LEFT + 900, TOP, 4, 3).any()       # next to the scene


def test_a_scene_between_the_pixels_of_the_grid_is_refused(tmp_path):
    with pytest.raises(ValueError, match="between the pixels"):
        archive.read(write(tmp_path / "a.tif", np.ones((4, 4)), left=LEFT + 5), ZONE, LEFT, TOP, 2, 2)
    with pytest.raises(ValueError, match="lattice"):
        archive.read(write(tmp_path / "b.tif", np.ones((4, 4)), size=20), ZONE, LEFT, TOP, 2, 2)
    with pytest.raises(ValueError, match="lattice"):
        archive.read(write(tmp_path / "c.tif", np.ones((4, 4)), zone=32719), ZONE, LEFT, TOP, 2, 2)


def test_the_map_of_the_clouds_is_twice_as_coarse_and_may_begin_half_a_pixel_earlier(tmp_path):
    classes = [[4, 5, 9], [3, 0, 6],                         # green, bare, cloud / shadow, nothing, water
               [10, 7, 1], [8, 11, 2]]                       # cirrus, unclear, broken / half a cloud, snow, dark ground
    path = write(tmp_path / "map.tif", classes, size=20)
    says = np.array([[1, 1, 2], [2, 0, 1], [2, 1, 2], [2, 2, 1]])
    fine = says.repeat(2, axis=0).repeat(2, axis=1)
    assert archive.read_map(path, ZONE, LEFT, TOP, 6, 8).tolist() == fine.tolist()
    assert archive.read_map(path, ZONE, LEFT + 10, TOP - 10, 4, 3).tolist() == fine[1:4, 1:5].tolist()
    assert archive.read_map(path, ZONE, LEFT + 10, TOP, 3, 5).tolist() == fine[:5, 1:4].tolist()


def test_a_cloudy_day_counts_only_where_no_day_was_clear():
    days = [np.array([[10, 10, np.nan]], np.float32), np.array([[90, 90, 90]], np.float32), np.array([[30, 70, np.nan]], np.float32)]
    clear = [np.array([[True, False, True]]), np.array([[False, False, False]]), np.array([[True, False, True]])]
    assert archive.point(days, 0.5, clear).tolist() == [[20, 70, 90]]     # two clear days, none, and one cloudy one alone


class Answer:
    def __init__(self, content, status=200):
        self.content, self.status_code = content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise archive.requests.HTTPError(f"{self.status_code}")

    def json(self):
        return self.content


def test_a_busy_archive_is_asked_again_and_a_refusal_is_not(monkeypatch):
    waited, later = [], []
    monkeypatch.setattr(archive.time, "sleep", waited.append)

    def ask(url, **what):
        now = later.pop(0)
        if isinstance(now, Exception):
            raise now
        return now
    lost = archive.requests.ConnectionError("gone")
    later[:] = [Answer(None, 503), lost, archive.requests.Timeout("slow"), Answer(None, 429), Answer({"fine": True})]
    assert archive.patiently(ask, "x") == {"fine": True} and waited == [3, 10, 30, 60]
    later[:] = [Answer(None, 404), Answer({"fine": True})]
    with pytest.raises(archive.requests.HTTPError, match="404"):
        archive.patiently(ask, "x")
    assert len(later) == 1
    for trouble, error in ((Answer(None, 503), archive.requests.HTTPError), (lost, archive.requests.ConnectionError)):
        later[:] = [trouble] * 5
        with pytest.raises(error):
            archive.patiently(ask, "x")
        assert not later


def test_what_still_waits_is_dropped_when_something_goes_wrong():
    done = []
    with pytest.raises(KeyError):
        with archive.workers(1) as pool:
            pool.submit(time.sleep, 0.3)                             # keeps the one thread busy
            for job in range(5):
                pool.submit(done.append, job)
            raise KeyError
    assert not done


def test_the_search_turns_every_page(monkeypatch):
    asked = []

    def post(url, json, timeout):
        asked.append(json)
        if "token" in json:
            return Answer({"features": ["c"], "links": [{"rel": "previous", "href": url}]})
        return Answer({"features": ["a", "b"], "links": [{"rel": "next", "href": url, "body": {**json, "token": "page 2"}}]})
    monkeypatch.setattr(archive.requests, "post", post)
    assert archive.search(SITES["rondonia"]["bbox"], ("2016-06-01", "2016-09-30")) == ["a", "b", "c"]
    assert asked[0]["bbox"] == [-63.10, -10.00, -62.85, -9.78]
    assert asked[0]["datetime"] == "2016-06-01T00:00:00Z/2016-09-30T23:59:59Z"
    assert len(asked) == 2


def test_a_site_comes_out_as_the_median_in_red_green_blue_and_near_infrared(tmp_path, monkeypatch):
    """Three days, the last one in the newer processing. Every band has its own brightness, so none can be mistaken."""
    found = []
    for day, version, more in (("2024-07-01", "03.01", 0), ("2024-07-11", "03.01", 40), ("2024-07-21", "05.11", 1010)):
        bands = {band: write(tmp_path / f"{day}{band}.tif", np.full((70, 9), value + more))
                 for band, value in (("B04", 400), ("B03", 300), ("B02", 200), ("B08", 800))}
        found.append(scene(day, version=version, **bands))
    monkeypatch.setattr(archive, "grid", lambda box: (ZONE, LEFT, TOP, 9, 70))
    monkeypatch.setattr(archive, "search", lambda box, period: found + [scene("2024-08-01", cloud=80)])
    monkeypatch.setattr(archive.requests, "get", lambda url, timeout: Answer({"token": "a=b"}))
    given = []
    straight = archive.read
    monkeypatch.setattr(archive, "read", lambda href, *where: given.append(href) or straight(href.removesuffix("?a=b"), *where))
    archive.download("rondonia", ("2024-06-01", "2024-09-30"), "2024", tmp_path)

    with rasterio.open(tmp_path / "rondonia_2024.tif") as out:
        assert out.descriptions == ("B04", "B03", "B02", "B08")
        assert [int(v) for v in out.read()[:, 69, 8]] == [410, 310, 210, 810]        # the middle one is the last day, 10 brighter
        assert (out.crs.to_epsg(), out.transform.c, out.transform.f, out.res) == (ZONE, LEFT, TOP, (10, 10))
        assert out.tags()["LEVEL"] == "2A"
    assert len(given) == 12 and all(href.endswith("?a=b") for href in given)
    record = json.loads((tmp_path / "rondonia_2024.json").read_text())
    assert list(record["days"]) == ["2024-07-01", "2024-07-11", "2024-07-21"]
    assert record["scenes_in_the_period"] == 4
    assert record["days"]["2024-07-21"] == {"share_of_the_box": 1.0, "scenes": [
        {"id": "S2A 2024-07-21 20LMP 05.11", "cloud": 10.0, "processing": "05.11"}]}


def test_without_the_clouds_every_scene_counts_and_its_cloudy_pixels_don_t(tmp_path, monkeypatch):
    """Two scenes of one day that overlap, one of them sees a cloud there; and a day that is cloudy as a whole."""
    found = []
    for day, tile, tone, classes, cloud in (("2016-07-01", "20LMP", 100, [[4, 4]], 1), ("2016-07-01", "20LMQ", 100, [[0, 9]], 40),
                                            ("2016-07-11", "20LMP", 500, [[5, 5]], 3), ("2016-08-20", "20LMP", 9000, [[9, 9]], 99)):
        bands = {band: write(tmp_path / f"{day}{tile}{band}.tif", np.full((2, 4), tone)) for band in archive.BANDS}
        found.append(scene(day, tile, cloud, SCL=write(tmp_path / f"{day}{tile}SCL.tif", classes, size=20), **bands))
    monkeypatch.setattr(archive, "grid", lambda box: (ZONE, LEFT, TOP, 4, 2))
    monkeypatch.setattr(archive, "search", lambda box, period: found)
    monkeypatch.setattr(archive.requests, "get", lambda url, timeout: Answer({"token": ""}))
    straight = archive.read
    monkeypatch.setattr(archive, "read", lambda href, *where, **how: straight(href.removesuffix("?"), *where, **how))
    archive.download("rondonia", ("2016-06-01", "2016-09-30"), "2016", tmp_path, "clear")
    with rasterio.open(tmp_path / "rondonia_2016.tif") as out:
        assert out.read(1).tolist() == [[200, 200, 500, 500]] * 2     # a quarter of the way from 100 to 500, and one day alone
    record = json.loads((tmp_path / "rondonia_2016.json").read_text())
    assert (record["kind"], record["max_cloud"], record["never_clear"], len(record["days"])) == ("clear", 100, 0.0, 3)


def bucket(*names):
    """Google's listing, as far as it is used here: folders up to the next slash, or the files below a folder."""
    def get(url, params, timeout):
        assert url == "https://storage.googleapis.com/storage/v1/b/gcp-public-data-sentinel-2/o"
        below = [name for name in names if name.startswith(params["prefix"])]
        if "delimiter" in params:
            cut = len(params["prefix"])
            return Answer({"prefixes": sorted({name[:name.index("/", cut) + 1] for name in below})} if below else {})
        return Answer({"items": [{"name": name} for name in below]} if below else {})
    return get


def product(version, made, bands=archive.BANDS, when="20160701T140711"):
    folder = f"tiles/20/L/MP/S2A_MSIL1C_{when}_N{version}_R110_T20LMP_{made}.SAFE/GRANULE/L1C_T20LMP_A1_{when}"
    return [f"{folder}/IMG_DATA/T20LMP_{when}_{band}.jp2" for band in bands] + [f"{folder}/QI_DATA/MSK_DETFOO_{bands[0]}.jp2"]


def test_the_twin_is_the_newest_version_of_the_same_photograph(monkeypatch):
    names = product("0204", "20160902T010101") + product("0201", "20170101T000000") + product("0204", "20161001T034534")
    names += product("0500", "20230101T000000", when="20160701T150000")                   # another photograph of that day
    monkeypatch.setattr(archive.requests, "get", bucket(*names))
    bands, version = archive.twin(scene())
    assert version == "02.04"
    assert bands == {band: f"https://storage.googleapis.com/gcp-public-data-sentinel-2/{name}"
                     for band, name in zip(archive.BANDS, product("0204", "20161001T034534"))}


def test_it_says_so_if_there_is_no_twin_or_half_of_one(monkeypatch):
    monkeypatch.setattr(archive.requests, "get", bucket())
    with pytest.raises(RuntimeError, match="no Level-1C twin of S2A 2016-07-01 20LMP 02.12"):
        archive.twin(scene())
    monkeypatch.setattr(archive.requests, "get", bucket(*product("0204", "20161001T034534", bands=("B04", "B02"))))
    with pytest.raises(RuntimeError, match=r"only the bands \['B02', 'B04'\]"):
        archive.twin(scene())


def test_the_third_kind_takes_the_light_from_the_twin_and_the_clouds_from_the_map(tmp_path, monkeypatch):
    """Two days. On the second one the map sees a cloud on the right. The twin is brighter than the scene, and the later
    of the two has ESA's thousand in it although the scene has not."""
    found, twins = [], {}
    for day, tone, version, classes in (("2016-07-01", 700, "02.04", [[4, 4]]), ("2016-07-11", 1900, "05.00", [[4, 9]])):
        bands = {band: write(tmp_path / f"{day}{band}.tif", np.full((2, 4), 50)) for band in archive.BANDS}
        found.append(scene(day, SCL=write(tmp_path / f"{day}SCL.tif", classes, size=20), **bands))
        twins[found[-1]["id"]] = {band: write(tmp_path / f"{day}{band}twin.tif", np.full((2, 4), tone)) for band in archive.BANDS}, version
    monkeypatch.setattr(archive, "grid", lambda box: (ZONE, LEFT, TOP, 4, 2))
    monkeypatch.setattr(archive, "search", lambda box, period: found)
    monkeypatch.setattr(archive, "twin", lambda scene: twins[scene["id"]])
    monkeypatch.setattr(archive.requests, "get", lambda url, timeout: Answer({"token": ""}))
    straight = archive.read
    monkeypatch.setattr(archive, "read", lambda href, *where, **how: straight(href.removesuffix("?"), *where, **how))
    archive.download("rondonia", ("2016-06-01", "2016-09-30"), "2016", tmp_path, "eurosat")
    with rasterio.open(tmp_path / "rondonia_2016.tif") as out:
        assert out.read(3).tolist() == [[750, 750, 700, 700]] * 2         # a quarter of the way from 700 to 900, and 700 alone
        assert out.tags()["LEVEL"] == "1C"
    record = json.loads((tmp_path / "rondonia_2016.json").read_text())
    assert [s["processing"] for day in record["days"].values() for s in day["scenes"]] == ["02.04", "05.00"]


def test_level_1c_is_rendered_by_the_command_that_eurosat_was_made_with(tmp_path):
    """gdal_translate -ot Byte -scale 0 2750 1 255: 0 becomes 1, 2750 becomes 255, and what is brighter stays white.
    The same numbers as Level-2A are matched to the colours of EuroSAT instead."""
    from deforestation import patchify
    numbers = np.tile(np.array([0, 1375, 2750, 9000], dtype=np.float32), (64, 16))
    for level in ("1C", "2A"):
        with rasterio.open(tmp_path / f"{level}.tif", "w", driver="GTiff", width=64, height=64, count=4, dtype="float32",
                           crs=f"EPSG:{ZONE}", transform=from_origin(LEFT, TOP, 10, 10)) as out:
            out.write(np.stack([numbers, numbers / 2, numbers, numbers]))
            out.update_tags(LEVEL=level)
        patchify.patchify(str(tmp_path / f"{level}.tif"), str(tmp_path / f"{level}.npz"))
    raw, matched = (np.load(tmp_path / f"{level}.npz")["patches"][0] for level in ("1C", "2A"))
    assert raw[0, :4].tolist() == [[1, 1, 1], [128, 64, 128], [255, 128, 255], [255, 255, 255]]
    assert np.array_equal(matched, patchify._moment_match(np.stack([numbers, numbers / 2, numbers])).transpose(1, 2, 0))
    assert not np.array_equal(matched, raw)


def test_it_says_so_when_every_scene_is_too_cloudy(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "search", lambda box, period: [scene(cloud=70)])
    with pytest.raises(archive.NoScene, match="no scene with at most 25% cloud"):
        archive.download("rondonia", ("2016-06-01", "2016-09-30"), "2016", tmp_path)


def test_both_years_are_asked_for_as_in_the_study_and_only_once(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(archive, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr(archive, "download", lambda key, period, tag, folder, kind: asked.append((key, period, tag, kind)))
    for kind in ("study", "eurosat"):
        (tmp_path / "tshopo_drc_2016.json").write_text(json.dumps({"kind": kind}))
        archive.main("tshopo_drc", kind)
    assert asked == [("tshopo_drc", ("2024-06-01", "2024-09-30"), "2024", kind) for kind in ("study", "eurosat")]


def test_nothing_that_is_there_is_written_over_or_taken_for_another_kind(tmp_path, monkeypatch):
    """The study's own composites lie in the same folder under the same names, without a .json. There is no other copy of them."""
    monkeypatch.setattr(archive, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr(archive, "download", lambda *a: pytest.fail("it must not get that far"))
    (tmp_path / "tshopo_drc_2016.tif").write_text("the study's")
    with pytest.raises(FileExistsError, match="has no .json next to it"):
        archive.main("tshopo_drc", "clear")
    (tmp_path / "tshopo_drc_2016.json").write_text('{"kind": "study"}')
    with pytest.raises(FileExistsError, match="of the kind 'study', not 'clear'"):
        archive.main("tshopo_drc", "clear")
    assert (tmp_path / "tshopo_drc_2016.tif").read_text() == "the study's"


def test_a_run_that_breaks_off_leaves_nothing_that_looks_whole(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "grid", lambda box: (ZONE, LEFT, TOP, 9, 70))
    monkeypatch.setattr(archive, "search", lambda box, period: [scene(**{band: "nowhere" for band in archive.BANDS})])
    monkeypatch.setattr(archive.requests, "get", lambda url, timeout: Answer({"token": ""}))
    monkeypatch.setattr(archive, "read", lambda *a, **how: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        archive.download("rondonia", ("2016-06-01", "2016-09-30"), "2016", tmp_path)
    assert not archive.there("rondonia", "2016", tmp_path, "study")
    assert [file.suffix for file in tmp_path.iterdir()] == [".part"]


@pytest.mark.parametrize("south, north, half", [(-0.006, 0.004, 32720), (-0.004, 0.006, 32620)])
def test_a_box_over_the_equator_gets_both_halves_of_its_zone(south, north, half, tmp_path, monkeypatch):
    """North of the equator the same zone has another number, and its metres count from the equator instead of from the south pole."""
    box = {"west": -60.01, "south": south, "east": -60.0, "north": north}
    epsg, left, top, width, height = archive.grid(box)
    assert epsg == half
    edge = (top - (10_000_000 if half == 32720 else 0)) // 10                    # the rows that lie north of the equator
    assert 0 < edge < height
    monkeypatch.setitem(SITES, "here", {"bbox": box})
    found = []
    for zone, tile, its_top, tone in ((32620, "20NMF", 1000, 300), (32720, "20MMV", 10_000_000, 700)):
        bands = {band: write(tmp_path / f"{tile}{band}.tif", np.full((100, width), tone), zone=zone, left=left, top=its_top) for band in archive.BANDS}
        found.append(scene(tile=tile, zone=zone, **bands))
    monkeypatch.setattr(archive, "search", lambda where, period: found)
    monkeypatch.setattr(archive.requests, "get", lambda url, timeout: Answer({"token": ""}))
    straight = archive.read
    monkeypatch.setattr(archive, "read", lambda href, *where, **how: straight(href.removesuffix("?"), *where, **how))
    archive.download("here", ("2016-06-01", "2016-09-30"), "2016", tmp_path)
    with rasterio.open(tmp_path / "here_2016.tif") as out:
        red = out.read(1)
    assert (red[:edge] == 300).all() and (red[edge:] == 700).all()
    assert archive.choose(found, 32720, 25) == {"2016-07-01": [found[1]]}        # a box on one side takes its own half alone
