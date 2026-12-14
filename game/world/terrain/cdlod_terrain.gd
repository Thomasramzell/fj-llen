class_name CdlodTerrain
extends Node3D
## Streamed CDLOD terrain over the whole world.
##
## The world is covered by a quadtree. A node at level k is NODE_QUADS x
## NODE_QUADS quads with a spacing of 2^k metres (128 m at level 0, 8 km at
## level 6) and reads its heights from a quarter-by-quarter part of the
## level-k tile. Each frame the tree is refined around the LOD camera; nodes
## whose finer tiles are not loaded yet are drawn at the coarser level and the
## missing tiles are requested from the cache.

signal ready_for_play  ## Emitted once the tiles around the camera are resident.

const NODE_QUADS := 128
const RANGE_FACTOR := 2.5  ## LOD range of level k = RANGE_FACTOR * node size at level k
const MORPH_START := 0.65  ## Morph from this fraction of the way between ranges
const PRELOAD_LEVELS := 3  ## Coarsest levels loaded synchronously at start-up

@export var build_dir := ""  ## Empty = TerrainData.default_build_dir()
@export var lod_camera: Node3D  ## Defaults to the viewport camera

var data := TerrainData.new()
var cache: TerrainTileCache
var selected_count := 0
var debug_lod_colours := false  ## Toggle with F4

var _mesh: ArrayMesh
var _shader: Shader = preload("res://world/terrain/terrain.gdshader")
var _pool: Array[MeshInstance3D] = []
var _ranges: PackedFloat32Array = []
var _root_level := 0
var _root_cols := 0
var _root_rows := 0
var _selection: Array[Vector3i] = []  ## (level, node x, node y)
var _ready_emitted := false


func _ready() -> void:
	var dir := build_dir if build_dir != "" else TerrainData.default_build_dir()
	if data.load_manifest(dir) != OK:
		set_process(false)
		return
	cache = TerrainTileCache.new(data)
	_root_level = data.level_count() - 1
	var root_size := node_size(_root_level)
	_root_cols = ceili((data.levels[0].cols * data.levels[0].span) / root_size)
	_root_rows = ceili((data.levels[0].rows * data.levels[0].span) / root_size)
	for k in data.level_count():
		_ranges.append(RANGE_FACTOR * node_size(k))
	_mesh = _build_grid_mesh(NODE_QUADS)
	for k in range(_root_level, maxi(_root_level - PRELOAD_LEVELS, -1), -1):
		for tile: Vector2i in data.levels[k].tiles:
			cache.load_now(k, tile)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and event.keycode == KEY_F4:
		debug_lod_colours = not debug_lod_colours


func _exit_tree() -> void:
	if cache:
		cache.shutdown()


func node_size(level: int) -> float:
	return NODE_QUADS * data.levels[level].spacing


func lod_range(level: int) -> float:
	return _ranges[level]


func _process(_delta: float) -> void:
	var cam := lod_camera if lod_camera else get_viewport().get_camera_3d()
	if cam == null:
		return
	var cam_pos := cam.global_position
	RenderingServer.global_shader_parameter_set("terrain_lod_camera", cam_pos)
	_selection.clear()
	for ny in _root_rows:
		for nx in _root_cols:
			_select(_root_level, Vector2i(nx, ny), cam_pos)
	_draw_selection()
	cache.update()
	selected_count = _selection.size()
	if not _ready_emitted and cache.pending_count() == 0:
		_ready_emitted = true
		ready_for_play.emit()


## Tile holding a node and the node's texel offset inside it.
func _node_tile(level: int, node: Vector2i) -> Vector2i:
	var per_tile := data.tile_quads / NODE_QUADS
	return Vector2i(node.x / per_tile, node.y / per_tile)


func _node_rect_sweref(level: int, node: Vector2i) -> Rect2:
	var size := node_size(level)
	return Rect2(data.world_min + Vector2(node) * size, Vector2(size, size))


func _distance_to_node(level: int, node: Vector2i, cam_pos: Vector3) -> float:
	var rect := _node_rect_sweref(level, node)
	var cam_en := data.world_to_sweref(Vector2(cam_pos.x, cam_pos.z))
	var dx := maxf(maxf(rect.position.x - cam_en.x, cam_en.x - rect.end.x), 0.0)
	var dy := maxf(maxf(rect.position.y - cam_en.y, cam_en.y - rect.end.y), 0.0)
	var dz := maxf(maxf(data.height_min - cam_pos.y, cam_pos.y - data.height_max), 0.0)
	return sqrt(dx * dx + dy * dy + dz * dz)


func _select(level: int, node: Vector2i, cam_pos: Vector3) -> void:
	var tile := _node_tile(level, node)
	if not data.has_tile(level, tile) or not cache.is_resident(level, tile):
		return
	var dist := _distance_to_node(level, node, cam_pos)
	if level == 0 or dist > _ranges[level - 1]:
		_selection.append(Vector3i(level, node.x, node.y))
		return
	# Refine: all four children share one finer tile (tiles hold 4x4 nodes).
	var child_tile := _node_tile(level - 1, node * 2)
	if not data.has_tile(level - 1, child_tile):
		_selection.append(Vector3i(level, node.x, node.y))
		return
	if not cache.is_resident(level - 1, child_tile):
		cache.request(level - 1, child_tile, dist / _ranges[level - 1] + level)
		_selection.append(Vector3i(level, node.x, node.y))
		return
	for oy in 2:
		for ox in 2:
			_select(level - 1, node * 2 + Vector2i(ox, oy), cam_pos)


func _draw_selection() -> void:
	while _pool.size() < _selection.size():
		var mi := MeshInstance3D.new()
		mi.mesh = _mesh
		mi.material_override = ShaderMaterial.new()
		mi.material_override.shader = _shader
		add_child(mi)
		_pool.append(mi)
	var per_tile := data.tile_quads / NODE_QUADS
	for idx in _pool.size():
		var mi := _pool[idx]
		if idx >= _selection.size():
			mi.visible = false
			continue
		var s := _selection[idx]
		var level := s.x
		var node := Vector2i(s.y, s.z)
		var tile := _node_tile(level, node)
		var spacing: float = data.levels[level].spacing
		var size := node_size(level)
		var origin := data.sweref_to_world(data.world_min + Vector2(node) * size)
		var prev_range := _ranges[level - 1] if level > 0 else 0.0
		var mat: ShaderMaterial = mi.material_override
		mat.set_shader_parameter("heightmap", cache.get_texture(level, tile))
		mat.set_shader_parameter("texel_offset", (node - tile * per_tile) * NODE_QUADS)
		mat.set_shader_parameter("node_origin", origin)
		mat.set_shader_parameter("spacing", spacing)
		var morph := Vector2(lerpf(prev_range, _ranges[level], MORPH_START), _ranges[level])
		if level == _root_level:
			morph = Vector2(1.0e9, 2.0e9)  # nothing coarser to morph into
		mat.set_shader_parameter("morph_range", morph)
		mat.set_shader_parameter("height_offset", data.height_offset)
		mat.set_shader_parameter("height_step", data.height_step)
		mat.set_shader_parameter("tile_quads", data.tile_quads)
		mat.set_shader_parameter("debug_level", level if debug_lod_colours else -1)
		# Vertices are placed in world space by the shader; give culling the real box.
		mi.custom_aabb = AABB(
			Vector3(origin.x, data.height_min, origin.y - size),
			Vector3(size, data.height_max - data.height_min, size)
		)
		mi.visible = true


## Shared grid: vertex (x, 0, y) for x, y in 0..quads; +y is north.
static func _build_grid_mesh(quads: int) -> ArrayMesh:
	var verts := PackedVector3Array()
	var n := quads + 1
	verts.resize(n * n)
	for y in n:
		for x in n:
			verts[y * n + x] = Vector3(x, 0, y)
	var indices := PackedInt32Array()
	for y in quads:
		for x in quads:
			var v00 := y * n + x
			var v10 := v00 + 1
			var v01 := v00 + n
			var v11 := v01 + 1
			# Clockwise seen from above once grid +y maps to world -Z.
			indices.append_array([v00, v01, v10, v10, v01, v11])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


## Best available height at a world XZ position (1 m data when loaded).
func height_at(xz: Vector2) -> float:
	for level in data.level_count():
		var tile := data.tile_at_world(level, xz)
		if level == 0:
			var bytes := cache.get_bytes(0, tile)
			if not bytes.is_empty():
				return data.sample_height(bytes, 0, tile, xz)
			continue
		if data.has_tile(level, tile):
			var b := data.read_tile_bytes(level, tile)
			if not b.is_empty():
				return data.sample_height(b, level, tile, xz)
	return NAN
