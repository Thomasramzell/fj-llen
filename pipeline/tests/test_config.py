import pytest

from fjallen_pipeline.config import BBox, HeightEncoding, TileGrid, load_config


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def test_approved_bbox(cfg):
    assert (cfg.bbox.min_e, cfg.bbox.max_e) == (385000, 420000)
    assert (cfg.bbox.min_n, cfg.bbox.max_n) == (6747500, 6790000)
    assert cfg.bbox.width_m == 35000
    assert cfg.bbox.height_m == 42500


def test_grid_covers_bbox(cfg):
    g = cfg.grid
    assert g.cols * g.tile_size_m >= cfg.bbox.width_m
    assert g.rows * g.tile_size_m >= cfg.bbox.height_m
    assert g.tile_of(cfg.bbox.min_e, cfg.bbox.min_n) == (0, 0)
    assert g.tile_of(cfg.bbox.max_e, cfg.bbox.max_n) == (g.cols - 1, g.rows - 1)


def test_tile_bounds_contain_point(cfg):
    for e, n in cfg.landmarks.values():
        i, j = cfg.grid.tile_of(e, n)
        assert cfg.grid.tile_bounds(i, j).contains(e, n)


def test_world_roundtrip(cfg):
    e, n = cfg.landmarks["hogfjallshotellet"]
    x, y, z = cfg.sweref_to_world(e, n, 750.0)
    assert cfg.world_to_sweref(x, y, z) == pytest.approx((e, n, 750.0))


def test_world_axes(cfg):
    ce, cn = cfg.bbox.centre
    # North is -Z, east is +X.
    assert cfg.sweref_to_world(ce, cn + 100) == pytest.approx((0, 0, -100))
    assert cfg.sweref_to_world(ce + 100, cn) == pytest.approx((100, 0, 0))


def test_world_stays_near_origin(cfg):
    # Corners are ~27.5 km out; below 32 km a float32 step is ~2 mm.
    for e in (cfg.bbox.min_e, cfg.bbox.max_e):
        for n in (cfg.bbox.min_n, cfg.bbox.max_n):
            x, _, z = cfg.sweref_to_world(e, n)
            assert (x * x + z * z) ** 0.5 < 32000


def test_height_encoding_covers_salen(cfg):
    h = cfg.heights
    # Västerdalälven near Limedsforsen to the highest tops: roughly 300-1000 m.
    for metres in (300.0, 650.25, 1000.0):
        assert h.decode(h.encode(metres)) == pytest.approx(metres, abs=h.step_m / 2)
    with pytest.raises(ValueError):
        h.encode(h.offset_m - 1)


def test_lod_spacing(cfg):
    assert cfg.lod_spacing_m(0) == 1.0
    assert cfg.lod_spacing_m(cfg.lod_levels - 1) == 2 ** (cfg.lod_levels - 1)
    with pytest.raises(ValueError):
        cfg.lod_spacing_m(cfg.lod_levels)


def test_bad_bbox_rejected():
    with pytest.raises(ValueError):
        BBox(10, 5, 0, 1)


def test_tile_grid_out_of_range():
    g = TileGrid(BBox(0, 1000, 0, 1000), 512)
    assert (g.cols, g.rows) == (2, 2)
    with pytest.raises(IndexError):
        g.tile_bounds(2, 0)
    with pytest.raises(ValueError):
        g.tile_of(-1, 0)


def test_height_encoding_range():
    h = HeightEncoding(offset_m=0.0, step_m=1.0)
    assert h.max_height_m == 65535
