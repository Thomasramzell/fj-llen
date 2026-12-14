class_name TerrainTileCache
extends RefCounted
## Streams terrain tiles from disk on worker threads and turns them into GPU
## textures on the main thread under a per-frame time budget.
##
## Heights are uploaded as RG8 textures straight from the file bytes
## (R = low byte, G = high byte), so no per-sample conversion is needed.

const MAX_IN_FLIGHT := 8
const UPLOAD_BUDGET_USEC := 2000
const MAX_RESIDENT := 600  ## ~600 x 0.5 MB of VRAM

var data: TerrainData

var _textures := {}  ## Vector3i(level, i, j) -> ImageTexture
var _bytes := {}  ## Vector3i -> PackedByteArray, kept for level 0 (collision, queries)
var _last_used := {}  ## Vector3i -> frame number
var _pending := {}  ## Vector3i -> priority (lower = sooner)
var _in_flight := {}  ## Vector3i -> WorkerThreadPool task id
var _ready := []  ## [Vector3i, Image, PackedByteArray] produced by workers
var _mutex := Mutex.new()
var _frame := 0


func _init(terrain_data: TerrainData) -> void:
	data = terrain_data


static func key(level: int, tile: Vector2i) -> Vector3i:
	return Vector3i(level, tile.x, tile.y)


## Wait for running loads; call before the cache is dropped.
func shutdown() -> void:
	for task_id: int in _in_flight.values():
		WorkerThreadPool.wait_for_task_completion(task_id)
	_in_flight.clear()
	_pending.clear()


## Load synchronously (used at start-up for the coarsest levels).
func load_now(level: int, tile: Vector2i) -> void:
	var k := key(level, tile)
	if _textures.has(k):
		return
	var bytes := data.read_tile_bytes(level, tile)
	_store(k, _make_image(bytes), bytes)


func get_texture(level: int, tile: Vector2i) -> Texture2D:
	var k := key(level, tile)
	var tex: Texture2D = _textures.get(k)
	if tex:
		_last_used[k] = _frame
	return tex


func is_resident(level: int, tile: Vector2i) -> bool:
	return _textures.has(key(level, tile))


func get_bytes(level: int, tile: Vector2i) -> PackedByteArray:
	return _bytes.get(key(level, tile), PackedByteArray())


## Ask for a tile; lower priority values load first. Cheap to call every frame.
func request(level: int, tile: Vector2i, priority: float) -> void:
	if not data.has_tile(level, tile):
		return
	var k := key(level, tile)
	if _textures.has(k) or _in_flight.has(k):
		return
	_pending[k] = minf(priority, _pending.get(k, INF))


func pending_count() -> int:
	return _pending.size() + _in_flight.size()


## Call once per frame from the main thread.
func update() -> void:
	_frame += 1
	_collect_finished()
	_upload_ready()
	_start_loads()
	_evict()


func _start_loads() -> void:
	if _in_flight.size() >= MAX_IN_FLIGHT or _pending.is_empty():
		return
	var order := _pending.keys()
	order.sort_custom(func(a, b): return _pending[a] < _pending[b])
	for k: Vector3i in order:
		if _in_flight.size() >= MAX_IN_FLIGHT:
			break
		_pending.erase(k)
		_in_flight[k] = WorkerThreadPool.add_task(_load_task.bind(k), false, "terrain tile")
	_pending.clear()  # re-requested next frame if still needed


func _load_task(k: Vector3i) -> void:
	var bytes := data.read_tile_bytes(k.x, Vector2i(k.y, k.z))
	var image := _make_image(bytes)
	_mutex.lock()
	_ready.append([k, image, bytes])
	_mutex.unlock()


func _collect_finished() -> void:
	for k: Vector3i in _in_flight.keys():
		var task_id: int = _in_flight[k]
		if WorkerThreadPool.is_task_completed(task_id):
			WorkerThreadPool.wait_for_task_completion(task_id)
			_in_flight.erase(k)


func _upload_ready() -> void:
	var start := Time.get_ticks_usec()
	while Time.get_ticks_usec() - start < UPLOAD_BUDGET_USEC:
		_mutex.lock()
		var item: Array = _ready.pop_front() if not _ready.is_empty() else []
		_mutex.unlock()
		if item.is_empty():
			return
		_store(item[0], item[1], item[2])


func _store(k: Vector3i, image: Image, bytes: PackedByteArray) -> void:
	if image == null:
		push_error("Bad terrain tile L%d %d_%d" % [k.x, k.y, k.z])
		return
	_textures[k] = ImageTexture.create_from_image(image)
	_last_used[k] = _frame
	if k.x == 0:
		_bytes[k] = bytes


func _make_image(bytes: PackedByteArray) -> Image:
	var n := data.tile_samples
	if bytes.size() != n * n * 2:
		return null
	return Image.create_from_data(n, n, false, Image.FORMAT_RG8, bytes)


func _evict() -> void:
	if _textures.size() <= MAX_RESIDENT:
		return
	var coarse_level := data.level_count() - 1
	var keys := _textures.keys().filter(func(k): return k.x < coarse_level - 2)
	keys.sort_custom(func(a, b): return _last_used[a] < _last_used[b])
	for k: Vector3i in keys:
		if _textures.size() <= MAX_RESIDENT or _last_used[k] >= _frame - 1:
			break
		_textures.erase(k)
		_bytes.erase(k)
		_last_used.erase(k)
