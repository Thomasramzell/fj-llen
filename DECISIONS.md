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
