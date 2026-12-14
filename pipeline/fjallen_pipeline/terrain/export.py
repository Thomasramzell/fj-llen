"""Export a height source as a pyramid of streamable terrain tiles.

Layout of `<build>/terrain/` (format version 1):

    manifest.json
    L{k}/{i}_{j}.r16

* Level k has a sample spacing of `base_resolution_m * 2**k` metres.
* Every tile at every level holds `TILE_QUADS + 1` x `TILE_QUADS + 1` samples
  (borders are shared with neighbours), so a level-k tile spans
  `TILE_QUADS * spacing_k` metres.
* Tile (i, j) at level k starts at E = min_e + i * span_k, N = min_n + j * span_k
  of the *world* bounding box, so tile indices are stable whatever region is
  exported.
* Samples are little-endian uint16, row-major, row 0 = south edge, column 0 =
  west edge; height = offset_m + value * step_m (RH 2000 metres).
* Coarser levels are exact decimations of level 0 (every 2**k-th sample), which
  is what lets the game morph seamlessly between levels.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..config import BBox, WorldConfig

FORMAT_VERSION = 1
TILE_QUADS = 512
TILE_SAMPLES = TILE_QUADS + 1

# A height source maps arrays of E and N (SWEREF 99 TM metres) to heights in metres.
HeightSource = Callable[[np.ndarray, np.ndarray], np.ndarray]


@dataclass(frozen=True)
class LevelGrid:
    level: int
    spacing_m: float
    span_m: float
    cols: int
    rows: int


def level_grids(cfg: WorldConfig) -> list[LevelGrid]:
    grids = []
    for k in range(cfg.lod_levels):
        spacing = cfg.lod_spacing_m(k)
        span = TILE_QUADS * spacing
        grids.append(
            LevelGrid(
                level=k,
                spacing_m=spacing,
                span_m=span,
                cols=math.ceil(cfg.bbox.width_m / span),
                rows=math.ceil(cfg.bbox.height_m / span),
            )
        )
    return grids


def tiles_in_region(cfg: WorldConfig, grid: LevelGrid, region: BBox) -> list[tuple[int, int]]:
    b = cfg.bbox
    i0 = max(0, math.floor((region.min_e - b.min_e) / grid.span_m))
    i1 = min(grid.cols, math.ceil((region.max_e - b.min_e) / grid.span_m))
    j0 = max(0, math.floor((region.min_n - b.min_n) / grid.span_m))
    j1 = min(grid.rows, math.ceil((region.max_n - b.min_n) / grid.span_m))
    return [(i, j) for j in range(j0, j1) for i in range(i0, i1)]


def tile_sample_coords(cfg: WorldConfig, grid: LevelGrid, i: int, j: int):
    """E and N of every sample of a tile, shaped (TILE_SAMPLES, TILE_SAMPLES), row 0 south."""
    offsets = np.arange(TILE_SAMPLES, dtype=np.float64) * grid.spacing_m
    e = cfg.bbox.min_e + i * grid.span_m + offsets
    n = cfg.bbox.min_n + j * grid.span_m + offsets
    return np.meshgrid(e, n)  # ee varies along columns, nn along rows


def encode_heights(cfg: WorldConfig, heights: np.ndarray) -> np.ndarray:
    enc = cfg.heights
    values = np.rint((heights - enc.offset_m) / enc.step_m)
    if values.min() < 0 or values.max() > 65535:
        raise ValueError(
            f"Heights {heights.min():.1f}-{heights.max():.1f} m outside encodable range "
            f"{enc.offset_m}-{enc.max_height_m} m"
        )
    return values.astype("<u2")


def export_terrain(
    cfg: WorldConfig,
    source: HeightSource,
    out_dir: Path,
    region: BBox | None = None,
    source_name: str = "unknown",
    progress: Callable[[str], None] | None = None,
) -> dict:
    """Write all tiles intersecting `region` (default: the whole world) and the manifest."""
    region = region or cfg.bbox
    terrain_dir = out_dir / "terrain"
    levels_meta = []
    h_min, h_max = math.inf, -math.inf

    for grid in level_grids(cfg):
        tiles = tiles_in_region(cfg, grid, region)
        level_dir = terrain_dir / f"L{grid.level}"
        level_dir.mkdir(parents=True, exist_ok=True)
        for idx, (i, j) in enumerate(tiles):
            ee, nn = tile_sample_coords(cfg, grid, i, j)
            heights = source(ee, nn)
            h_min, h_max = min(h_min, float(heights.min())), max(h_max, float(heights.max()))
            encode_heights(cfg, heights).tofile(level_dir / f"{i}_{j}.r16")
            if progress and idx % 50 == 0:
                progress(f"L{grid.level}: {idx + 1}/{len(tiles)}")
        levels_meta.append(
            {
                "level": grid.level,
                "spacing_m": grid.spacing_m,
                "span_m": grid.span_m,
                "cols": grid.cols,
                "rows": grid.rows,
                "tiles": [[i, j] for i, j in tiles],
            }
        )

    ce, cn = cfg.bbox.centre
    manifest = {
        "format": FORMAT_VERSION,
        "source": source_name,
        "crs": "EPSG:3006",
        "height_crs": "EPSG:5613",
        "world_bbox": [cfg.bbox.min_e, cfg.bbox.min_n, cfg.bbox.max_e, cfg.bbox.max_n],
        "region_bbox": [region.min_e, region.min_n, region.max_e, region.max_n],
        "origin": [ce, cn],
        "tile_quads": TILE_QUADS,
        "height_offset_m": cfg.heights.offset_m,
        "height_step_m": cfg.heights.step_m,
        "height_min_m": h_min,
        "height_max_m": h_max,
        "levels": levels_meta,
    }
    (terrain_dir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def read_tile(cfg: WorldConfig, terrain_dir: Path, level: int, i: int, j: int) -> np.ndarray:
    raw = np.fromfile(terrain_dir / f"L{level}" / f"{i}_{j}.r16", dtype="<u2")
    raw = raw.reshape(TILE_SAMPLES, TILE_SAMPLES)
    return cfg.heights.offset_m + raw.astype(np.float64) * cfg.heights.step_m
