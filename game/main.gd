extends Node3D
## Development entry scene: streamed terrain with a free-flying camera that
## starts above Högfjällshotellet.

const SPAWN_SWEREF := Vector2(398723.0, 6781732.0)  # Högfjällshotellet (E, N)
const SPAWN_HEIGHT_ABOVE_GROUND := 40.0

@onready var terrain: CdlodTerrain = $Terrain
@onready var camera: Camera3D = $Camera


func _ready() -> void:
	if terrain.data.levels.is_empty():
		return  # manifest missing; TerrainData already reported it
	var xz := terrain.data.sweref_to_world(SPAWN_SWEREF)
	var ground := terrain.height_at(xz)
	if is_nan(ground):
		ground = terrain.data.height_max
	camera.position = Vector3(xz.x, ground + SPAWN_HEIGHT_ABOVE_GROUND, xz.y)
	# Look east across the valley towards Sälen.
	camera.rotation = Vector3(-0.15, -PI / 2.0, 0.0)
