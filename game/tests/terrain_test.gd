extends SceneTree
## Headless terrain test, run with:
##   godot --headless --path game --script res://tests/terrain_test.gd
## Needs exported terrain (e.g. `fjallen-pipeline synth --size-km 2`).
## Flies a camera across the data, then checks that LOD selection stays
## consistent and that physics raycasts hit the ground at the right height.

const SPAWN_SWEREF := Vector2(398723.0, 6781732.0)

var _failures := 0


func _initialize() -> void:
	_run.call_deferred()


func _check(ok: bool, what: String) -> void:
	if ok:
		print("PASS ", what)
	else:
		_failures += 1
		printerr("FAIL ", what)


func _run() -> void:
	var world := Node3D.new()
	root.add_child(world)
	var cam := Camera3D.new()
	world.add_child(cam)
	var terrain := CdlodTerrain.new()
	terrain.lod_camera = cam
	world.add_child(terrain)
	_check(not terrain.data.levels.is_empty(), "manifest loaded")
	if terrain.data.levels.is_empty():
		quit(1)
		return
	var collision := TerrainCollision.new()
	collision.terrain = terrain
	collision.targets = [cam]
	world.add_child(collision)

	var start := terrain.data.sweref_to_world(SPAWN_SWEREF)
	cam.position = Vector3(start.x, 900.0, start.y)

	# Fly 600 m east at 80 m/s, letting tiles stream in.
	var worst_ms := 0.0
	for i in 240:
		var t0 := Time.get_ticks_usec()
		cam.position.x += 80.0 / 60.0
		await process_frame
		worst_ms = maxf(worst_ms, (Time.get_ticks_usec() - t0) / 1000.0)
	print("worst frame while flying: %.1f ms, nodes drawn: %d" % [worst_ms, terrain.selected_count])
	_check(terrain.selected_count > 0, "terrain nodes selected")

	# Settle: wait until streaming is idle and collision is built below the camera.
	cam.position = Vector3(start.x, 900.0, start.y)
	for i in 600:
		await physics_frame
		if (terrain.cache.pending_count() == 0
				and collision.has_collision_at(Vector2(cam.position.x, cam.position.z))):
			break
	_check(collision.has_collision_at(Vector2(cam.position.x, cam.position.z)), "collision built")
	_check(_has_level0_node(terrain), "1 m level selected under camera")

	# Raycasts vs the 1 m data.
	await physics_frame
	var space := world.get_world_3d().direct_space_state
	var max_err := 0.0
	var hits := 0
	for i in 25:
		var xz := Vector2(start.x + (i % 5) * 37.3 - 75.0, start.y + (i / 5) * 41.7 - 80.0)
		var expected := terrain.height_at(xz)
		var q := PhysicsRayQueryParameters3D.create(
			Vector3(xz.x, 2000.0, xz.y), Vector3(xz.x, 0.0, xz.y)
		)
		var hit := space.intersect_ray(q)
		if hit.is_empty():
			continue
		hits += 1
		max_err = maxf(max_err, absf(hit.position.y - expected))
	print("raycast hits %d/25, max height error %.3f m" % [hits, max_err])
	_check(hits == 25, "every raycast hits the ground")
	_check(max_err < 0.05, "collision matches 1 m terrain within 5 cm")
	quit(0 if _failures == 0 else 1)


func _has_level0_node(terrain: CdlodTerrain) -> bool:
	for s in terrain._selection:
		if s.x == 0:
			return true
	return false
