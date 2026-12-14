"""World configuration and the tile grid shared by every pipeline stage.

Coordinate conventions
----------------------
* Source data: SWEREF 99 TM (EPSG:3006), metres. E grows east, N grows north.
* Game world (Godot): origin at the centre of the bounding box, X = east,
  Y = up (RH 2000 height in metres), -Z = north. The farthest corner is ~27.5 km
  from the origin, where a 32-bit float step is still ~2 mm, so the standard
  (single-precision) Godot build is sufficient.
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "world.toml"


@dataclass(frozen=True)
class BBox:
    min_e: float
    max_e: float
    min_n: float
    max_n: float

    def __post_init__(self) -> None:
        if self.min_e >= self.max_e or self.min_n >= self.max_n:
            raise ValueError(f"Degenerate bounding box: {self}")

    @property
    def width_m(self) -> float:
        return self.max_e - self.min_e

    @property
    def height_m(self) -> float:
        return self.max_n - self.min_n

    @property
    def centre(self) -> tuple[float, float]:
        return ((self.min_e + self.max_e) / 2.0, (self.min_n + self.max_n) / 2.0)

    def contains(self, e: float, n: float) -> bool:
        return self.min_e <= e <= self.max_e and self.min_n <= n <= self.max_n


@dataclass(frozen=True)
class HeightEncoding:
    """Heights are stored as uint16: h = offset_m + value * step_m."""

    offset_m: float
    step_m: float

    @property
    def max_height_m(self) -> float:
        return self.offset_m + 65535 * self.step_m

    def encode(self, height_m: float) -> int:
        value = round((height_m - self.offset_m) / self.step_m)
        if not 0 <= value <= 65535:
            raise ValueError(
                f"Height {height_m} m is outside the encodable range "
                f"[{self.offset_m}, {self.max_height_m}] m"
            )
        return value

    def decode(self, value: int) -> float:
        return self.offset_m + value * self.step_m


@dataclass(frozen=True)
class TileGrid:
    """Square tiles anchored at the south-west corner of the bounding box.

    Tile (i, j) covers E in [min_e + i*size, min_e + (i+1)*size) and
    N in [min_n + j*size, min_n + (j+1)*size). Edge tiles may extend past the
    bounding box; that area is filled from neighbouring source data.
    """

    bbox: BBox
    tile_size_m: float

    @property
    def cols(self) -> int:
        return math.ceil(self.bbox.width_m / self.tile_size_m)

    @property
    def rows(self) -> int:
        return math.ceil(self.bbox.height_m / self.tile_size_m)

    def tile_of(self, e: float, n: float) -> tuple[int, int]:
        if not self.bbox.contains(e, n):
            raise ValueError(f"Point ({e}, {n}) is outside the world")
        i = min(int((e - self.bbox.min_e) // self.tile_size_m), self.cols - 1)
        j = min(int((n - self.bbox.min_n) // self.tile_size_m), self.rows - 1)
        return i, j

    def tile_bounds(self, i: int, j: int) -> BBox:
        if not (0 <= i < self.cols and 0 <= j < self.rows):
            raise IndexError(f"Tile ({i}, {j}) is outside the {self.cols}x{self.rows} grid")
        min_e = self.bbox.min_e + i * self.tile_size_m
        min_n = self.bbox.min_n + j * self.tile_size_m
        return BBox(min_e, min_e + self.tile_size_m, min_n, min_n + self.tile_size_m)


@dataclass(frozen=True)
class WorldConfig:
    bbox: BBox
    grid: TileGrid
    base_resolution_m: float
    lod_levels: int
    heights: HeightEncoding
    landmarks: dict[str, tuple[float, float]]

    def sweref_to_world(self, e: float, n: float, h: float = 0.0) -> tuple[float, float, float]:
        """SWEREF 99 TM (+ RH 2000 height) -> Godot world (x, y, z)."""
        ce, cn = self.bbox.centre
        return (e - ce, h, -(n - cn))

    def world_to_sweref(self, x: float, y: float, z: float) -> tuple[float, float, float]:
        """Godot world (x, y, z) -> SWEREF 99 TM E, N and height."""
        ce, cn = self.bbox.centre
        return (x + ce, -z + cn, y)

    def lod_spacing_m(self, level: int) -> float:
        if not 0 <= level < self.lod_levels:
            raise ValueError(f"LOD level {level} out of range 0..{self.lod_levels - 1}")
        return self.base_resolution_m * (2**level)


def load_config(path: Path | str = DEFAULT_CONFIG) -> WorldConfig:
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)

    bbox = BBox(**{k: float(v) for k, v in raw["bbox"].items()})
    tiling = raw["tiling"]
    grid = TileGrid(bbox=bbox, tile_size_m=float(tiling["tile_size_m"]))
    heights = HeightEncoding(**{k: float(v) for k, v in raw["heights"].items()})
    landmarks = {name: (float(p[0]), float(p[1])) for name, p in raw.get("landmarks", {}).items()}

    for name, (e, n) in landmarks.items():
        if not bbox.contains(e, n):
            raise ValueError(f"Landmark {name!r} lies outside the bounding box")

    return WorldConfig(
        bbox=bbox,
        grid=grid,
        base_resolution_m=float(tiling["base_resolution_m"]),
        lod_levels=int(tiling["lod_levels"]),
        heights=heights,
        landmarks=landmarks,
    )
