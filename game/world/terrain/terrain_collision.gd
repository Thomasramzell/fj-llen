class_name TerrainCollision
extends Node3D
## Keeps 1 m height-field collision around one or more targets (player,
## vehicles). Blocks are 128 x 128 m, built on worker threads from level-0
## tiles and removed when every target has moved away.

const BLOCK_QUADS := 128
const UPDATE_INTERVAL := 0.2

@export var terrain: CdlodTerrain
@export var targets: Array[Node3D] = []
@export var radius := 300.0  ## Collision is kept within this distance of a target

var _bodies := {}  ## Vector2i block -> StaticBody3D
var _building := {}  ## Vector2i block -> task id
var _built := []  ## [Vector2i, HeightMapShape3D] from workers
var _mutex := Mutex.new()
var _timer := 0.0


func _exit_tree() -> void:
	for task_id: int in _building.values():
		WorkerThreadPool.wait_for_task_completion(task_id)
	_building.clear()


func _physics_process(delta: float) -> void:
	_timer -= delta
	_attach_built()
	if _timer > 0.0 or terrain == null or terrain.cache == null:
		return
	_timer = UPDATE_INTERVAL
	var wanted := {}
	for t in targets:
		if is_instance_valid(t):
			_blocks_near(Vector2(t.global_position.x, t.global_position.z), wanted)
	for block: Vector2i in wanted:
		if not _bodies.has(block) and not _building.has(block):
			_try_build(block)
	for block: Vector2i in _bodies.keys():
		if not wanted.has(block):
			_bodies[block].queue_free()
			_bodies.erase(block)


## True once collision exists under a world position.
func has_collision_at(xz: Vector2) -> bool:
	return _bodies.has(_block_at(xz))


func _block_at(xz: Vector2) -> Vector2i:
	var en := terrain.data.world_to_sweref(xz) - terrain.data.world_min
	return Vector2i(floori(en.x / BLOCK_QUADS), floori(en.y / BLOCK_QUADS))


func _blocks_near(xz: Vector2, out: Dictionary) -> void:
	var r := ceili(radius / BLOCK_QUADS)
	var c := _block_at(xz)
	for dy in range(-r, r + 1):
		for dx in range(-r, r + 1):
			out[c + Vector2i(dx, dy)] = true


func _try_build(block: Vector2i) -> void:
	var per_tile := terrain.data.tile_quads / BLOCK_QUADS
	var tile := Vector2i(floori(float(block.x) / per_tile), floori(float(block.y) / per_tile))
	if not terrain.data.has_tile(0, tile):
		return
	var bytes := terrain.cache.get_bytes(0, tile)
	if bytes.is_empty():
		terrain.cache.request(0, tile, -1.0)  # collision first
		return
	var offset := (block - tile * per_tile) * BLOCK_QUADS
	_building[block] = WorkerThreadPool.add_task(_build_task.bind(block, bytes, offset))


func _build_task(block: Vector2i, bytes: PackedByteArray, offset: Vector2i) -> void:
	var data := terrain.data
	var n := BLOCK_QUADS + 1
	var heights := PackedFloat32Array()
	heights.resize(n * n)
	# HeightMapShape3D rows run along +Z (south); tile rows run north.
	for r in n:
		var ty := offset.y + BLOCK_QUADS - r
		var row_start := ty * data.tile_samples + offset.x
		for c in n:
			heights[r * n + c] = data.decode(bytes.decode_u16((row_start + c) * 2))
	var shape := HeightMapShape3D.new()
	shape.map_width = n
	shape.map_depth = n
	shape.map_data = heights
	_mutex.lock()
	_built.append([block, shape])
	_mutex.unlock()


func _attach_built() -> void:
	_mutex.lock()
	var items := _built.duplicate()
	_built.clear()
	_mutex.unlock()
	for item: Array in items:
		var block: Vector2i = item[0]
		WorkerThreadPool.wait_for_task_completion(_building[block])
		_building.erase(block)
		var body := StaticBody3D.new()
		var col := CollisionShape3D.new()
		col.shape = item[1]
		body.add_child(col)
		var centre_en := terrain.data.world_min + (Vector2(block) + Vector2(0.5, 0.5)) * BLOCK_QUADS
		var centre := terrain.data.sweref_to_world(centre_en)
		body.position = Vector3(centre.x, 0.0, centre.y)
		add_child(body)
		_bodies[block] = body
