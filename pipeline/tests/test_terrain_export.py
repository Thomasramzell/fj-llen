import json

import numpy as np
import pytest

from fjallen_pipeline.config import BBox, load_config
from fjallen_pipeline.terrain import export as tx
from fjallen_pipeline.terrain.synthetic import make_source


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def plane(e, n):
    return 400.0 + (e - 385000) * 0.01 + (n - 6747500) * 0.002


def test_level_grids(cfg):
    grids = tx.level_grids(cfg)
    assert [g.spacing_m for g in grids] == [1, 2, 4, 8, 16, 32, 64]
    assert grids[0].span_m == 512 and grids[6].span_m == 32768
    assert (grids[0].cols, grids[0].rows) == (69, 84)
    assert (grids[6].cols, grids[6].rows) == (2, 2)


def test_export_small_region(cfg, tmp_path):
    region = BBox(398000, 399000, 6781000, 6782000)  # around Högfjällshotellet
    manifest = tx.export_terrain(cfg, plane, tmp_path, region, source_name="plane")
    terrain = tmp_path / "terrain"
    data = json.loads((terrain / "manifest.json").read_text())
    assert data == json.loads(json.dumps(manifest))
    assert data["tile_quads"] == 512
    l0 = data["levels"][0]["tiles"]
    assert len(l0) == 9  # 1 km at offset 13000 m touches 3 tiles of 512 m per axis

    for level in data["levels"]:
        for i, j in level["tiles"]:
            f = terrain / f"L{level['level']}" / f"{i}_{j}.r16"
            assert f.stat().st_size == tx.TILE_SAMPLES**2 * 2


def test_samples_match_source_and_orientation(cfg, tmp_path):
    region = BBox(385000, 385100, 6747500, 6747600)
    tx.export_terrain(cfg, plane, tmp_path, region)
    h = tx.read_tile(cfg, tmp_path / "terrain", 0, 0, 0)
    assert h[0, 0] == pytest.approx(400.0, abs=0.01)  # SW corner
    assert h[0, 512] == pytest.approx(400.0 + 512 * 0.01, abs=0.01)  # east along a row
    assert h[512, 0] == pytest.approx(400.0 + 512 * 0.002, abs=0.01)  # north along a column


def test_coarse_levels_are_decimations(cfg, tmp_path):
    source = make_source(cfg)
    region = BBox(385000, 386000, 6747500, 6748500)
    tx.export_terrain(cfg, source, tmp_path, region)
    terrain = tmp_path / "terrain"
    l0 = tx.read_tile(cfg, terrain, 0, 0, 0)
    l1 = tx.read_tile(cfg, terrain, 1, 0, 0)
    # Level 1 tile (0, 0) covers level 0 tile (0, 0) at every other sample.
    np.testing.assert_allclose(l1[:257, :257], l0[::2, ::2], atol=1e-9)


def test_shared_borders(cfg, tmp_path):
    region = BBox(385000, 386500, 6747500, 6748000)
    tx.export_terrain(cfg, make_source(cfg), tmp_path, region)
    terrain = tmp_path / "terrain"
    a = tx.read_tile(cfg, terrain, 0, 0, 0)
    b = tx.read_tile(cfg, terrain, 0, 1, 0)
    np.testing.assert_array_equal(a[:, -1], b[:, 0])


def test_synthetic_heights_plausible(cfg):
    source = make_source(cfg)
    e, n = np.meshgrid(np.linspace(385000, 420000, 200), np.linspace(6747500, 6790000, 200))
    h = source(e, n)
    assert 250 < h.min() < 450
    assert 750 < h.max() < 1100
    np.testing.assert_array_equal(h, source(e, n))  # deterministic


def test_out_of_range_heights_rejected(cfg):
    with pytest.raises(ValueError):
        tx.encode_heights(cfg, np.array([100.0]))
