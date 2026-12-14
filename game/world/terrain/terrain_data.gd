class_name TerrainData
extends RefCounted
## Reads the terrain manifest and tiles written by the pipeline
## (pipeline/fjallen_pipeline/terrain/export.py, format 1).
##
## Coordinates: SWEREF 99 TM (E, N) in the data; Godot world has its origin at
## the world box centre, X = east, -Z = north, Y = height in metres.

const FORMAT_VERSION := 1

var root_dir: String
var tile_quads: int
var tile_samples: int
var height_offset: float
var height_step: float
var height_min: float
var height_max: float
var world_min := Vector2.ZERO  ## (min_e, min_n)
var origin := Vector2.ZERO  ## (centre_e, centre_n)
var region_min := Vector2.ZERO
var region_max := Vector2.ZERO
var levels: Array[Dictionary] = []  ## spacing_m, span_m, cols, rows, tiles (Dictionary set)


static func default_build_dir() -> String:
	var env := OS.get_environment("FJALLEN_DATA_DIR")
	if env != "":
		return env.path_join("build")
	return ProjectSettings.globalize_path("res://").path_join("../data/build").simplify_path()


func load_manifest(build_dir: String) -> Error:
	root_dir = build_dir.path_join("terrain")
	var path := root_dir.path_join("manifest.json")
	if not FileAccess.file_exists(path):
		push_error("Terrain manifest not found: %s. Run the pipeline first (see README)." % path)
		return ERR_FILE_NOT_FOUND
	var data: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if typeof(data) != TYPE_DICTIONARY or int(data.get("format", 0)) != FORMAT_VERSION:
		push_error("Unsupported terrain manifest: %s" % path)
		return ERR_FILE_UNRECOGNIZED
	tile_quads = int(data.tile_quads)
	tile_samples = tile_quads + 1
	height_offset = float(data.height_offset_m)
	height_step = float(data.height_step_m)
	height_min = float(data.height_min_m)
	height_max = float(data.height_max_m)
	world_min = Vector2(data.world_bbox[0], data.world_bbox[1])
	origin = Vector2(data.origin[0], data.origin[1])
	region_min = Vector2(data.region_bbox[0], data.region_bbox[1])
	region_max = Vector2(data.region_bbox[2], data.region_bbox[3])
	levels.clear()
	for lv: Dictionary in data.levels:
		var tiles := {}
		for t: Array in lv.tiles:
			tiles[Vector2i(int(t[0]), int(t[1]))] = true
		levels.append({
			"spacing": float(lv.spacing_m), "span": float(lv.span_m),
			"cols": int(lv.cols), "rows": int(lv.rows), "tiles": tiles,
		})
	return OK


func level_count() -> int:
	return levels.size()


func has_tile(level: int, tile: Vector2i) -> bool:
	return levels[level].tiles.has(tile)


func tile_path(level: int, tile: Vector2i) -> String:
	return root_dir.path_join("L%d/%d_%d.r16" % [level, tile.x, tile.y])


## Raw little-endian uint16 samples, row 0 = south. Safe to call from threads.
func read_tile_bytes(level: int, tile: Vector2i) -> PackedByteArray:
	return FileAccess.get_file_as_bytes(tile_path(level, tile))


## SWEREF 99 TM (E, N) -> world XZ.
func sweref_to_world(en: Vector2) -> Vector2:
	return Vector2(en.x - origin.x, -(en.y - origin.y))


## World XZ -> SWEREF 99 TM (E, N).
func world_to_sweref(xz: Vector2) -> Vector2:
	return Vector2(xz.x + origin.x, -xz.y + origin.y)


## World XZ of the south-west corner of a tile.
func tile_origin_world(level: int, tile: Vector2i) -> Vector2:
	var span: float = levels[level].span
	return sweref_to_world(world_min + Vector2(tile) * span)


## Which tile of a level holds a world XZ position.
func tile_at_world(level: int, xz: Vector2) -> Vector2i:
	var en := world_to_sweref(xz) - world_min
	var span: float = levels[level].span
	return Vector2i(floori(en.x / span), floori(en.y / span))


func decode(value: int) -> float:
	return height_offset + value * height_step


## Bilinear height at a world XZ position from tile bytes (level 0 gives 1 m data).
func sample_height(bytes: PackedByteArray, level: int, tile: Vector2i, xz: Vector2) -> float:
	var spacing: float = levels[level].spacing
	var local := (world_to_sweref(xz) - world_min - Vector2(tile) * float(levels[level].span)) / spacing
	var x0 := clampi(floori(local.x), 0, tile_quads - 1)
	var y0 := clampi(floori(local.y), 0, tile_quads - 1)
	var fx := clampf(local.x - x0, 0.0, 1.0)
	var fy := clampf(local.y - y0, 0.0, 1.0)
	var h00 := decode(bytes.decode_u16((y0 * tile_samples + x0) * 2))
	var h10 := decode(bytes.decode_u16((y0 * tile_samples + x0 + 1) * 2))
	var h01 := decode(bytes.decode_u16(((y0 + 1) * tile_samples + x0) * 2))
	var h11 := decode(bytes.decode_u16(((y0 + 1) * tile_samples + x0 + 1) * 2))
	return lerpf(lerpf(h00, h10, fx), lerpf(h01, h11, fx), fy)
