# Technical decisions

Each entry: what was decided, why, and what it would cost to change.

## D-001 World bounding box (2026-12-14, approved by product owner)

SWEREF 99 TM (EPSG:3006): E 385 000–420 000, N 6 747 500–6 790 000, heights in
RH 2000. 35 x 42.5 km (~1 490 km²) at 1:1 scale. Covers Limedsforsen (south),
Sälen village, Lindvallen, Högfjället, Tandådalen and Hundfjället, plus the
eastern valley side so the view from Högfjällshotellet is complete.
Changing it later means re-running the pipeline; game code is unaffected.

## D-002 Engine: Godot 4.8, Forward+, GDScript, Jolt physics

Text-based scenes diff well in git; Jolt is the most robust option for vehicles.
GDScript first; hot paths may move to a GDExtension later if profiling demands it.

## D-003 Coordinate system and precision

Game origin at the box centre (E 402 500, N 6 768 750); X = east, Y = up, -Z = north.
The farthest corner is ~27.5 km away, where a float32 step is ~2 mm, so the
standard single-precision Godot build is enough. No floating origin needed.

## D-004 Terrain: streamed CDLOD quadtree, pre-baked by the pipeline

1 m heights over the whole box are ~1.5 billion samples, far more than fits in
8 GB of VRAM. Tiles of 512 m are baked into a 7-level LOD pyramid (1–64 m
spacing), stored as uint16 (offset 200 m, step 2 cm, covering 200–1 510 m).
Terrain3D will be evaluated in a short spike in step 3 and only adopted if it
can stream the full area at 1 m; otherwise a custom CDLOD terrain is written.

## D-005 Roads are part of the terrain

The pipeline flattens the terrain along OSM roads and paints a road mask, so
roads are always drivable and never float or clip.

## D-006 Performance reference

60 fps at 1080p on an NVIDIA RTX 4060 (8 GB) or AMD RX 7600.

## D-007 Data access

Lantmäteriet data (Markhöjdmodell, Ortofoto, Marktäcke) is free under CC BY 4.0
but requires a personal Geotorget account. Credentials stay in a local `.env`
that is never committed; the pipeline reads downloads from `data/raw/`.

## D-008 Raw data download via Lantmäteriet STAC

Terrain comes from collection `dtm-cog` (stac-hojd): 20 tiles of 10 x 10 km
cover the box. The search is anonymous; file downloads use HTTP Basic auth
with the Geotorget login. OSM is the full Geofabrik Sweden extract; its
replication timestamp is recorded in `data/raw/manifest.json` so builds are
traceable. Orthophotos come from stac-bild, newest capture per footprint.

## D-009 Terrain tile format and CDLOD parameters (step 3)

* Tiles: 513 x 513 little-endian uint16 samples per tile at every level
  (`data/build/terrain/L{k}/{i}_{j}.r16`, manifest in `manifest.json`).
  Coarser levels are exact decimations of level 0, so geomorphing is seamless.
* The game uploads tile bytes unchanged as RG8 textures and decodes heights in
  the vertex shader: no per-sample work on the CPU when streaming.
* Quadtree nodes are 128 x 128 quads (128 m at 1 m spacing up to 8 km at 64 m).
  LOD range of level k = 2.5 x node size; vertices morph over the last 35 %.
  LOD distance uses the player camera via the global shader uniform
  `terrain_lod_camera`, so shadow passes get the same geometry.
* Collision: 128 x 128 m `HeightMapShape3D` blocks at 1 m within 300 m of
  each target, built on worker threads.
* Known follow-ups: ~6-9 M triangles per frame today; to be tuned against the
  RTX 4060 target in the performance pass. Normals at tile borders use clamped
  neighbours (tiny shading seam).

## D-010 Snow and rock are procedural; sky is stylised (step 4)

* The terrain shader generates its detail (wind ripples, drifts, crust, rock
  bumps) from noise in world space instead of texture files. No tiling
  repetition over 1 500 km², no asset licensing, and no texture memory.
  CC0 textures (Poly Haven, ambientCG) can still be layered in later for rock
  and forest floor; each will be listed in ASSETS.md.
* Snow lighting uses a custom `light()` function: wrap-around diffuse for the
  soft look of sub-surface scattering, a broad sheen, and per-crystal glitter
  (random facets in 1.1 cm cells that flash when they face the sun, faded out
  beyond 25 m to avoid shimmering).
* Rock shows on slopes steeper than ~37-47° and on wind-scoured summits above
  880 m. Pistes, roads and forest floor come from map masks in step 5.
* Sky: ProceduralSkyMaterial driven by `DayNight` (real solar position for
  61.15° N, default 1 March), so colours stay controllable for the stylised
  look. Exponential + height fog give aerial perspective and valley haze.
