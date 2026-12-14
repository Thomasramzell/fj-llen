class_name DayNight
extends Node
## Sun and moon positions for Sälen's latitude, with light colour, ambient
## and fog following the time of day.
##
## Keys: T toggles fast time (1 game hour per second), [ and ] step one hour.

const LATITUDE_DEG := 61.15

@export var sun: DirectionalLight3D
@export var moon: DirectionalLight3D
@export var environment: WorldEnvironment
@export_range(1, 365) var day_of_year := 60  ## 60 = 1 March
@export_range(0.0, 24.0) var time_of_day := 11.0  ## Local solar time in hours
@export var minutes_per_second := 1.0  ## Game minutes per real second

var _fast := false


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed):
		return
	match event.keycode:
		KEY_T:
			_fast = not _fast
		KEY_BRACKETLEFT:
			time_of_day = fposmod(time_of_day - 1.0, 24.0)
		KEY_BRACKETRIGHT:
			time_of_day = fposmod(time_of_day + 1.0, 24.0)


func _process(delta: float) -> void:
	var rate := 60.0 if _fast else minutes_per_second
	time_of_day = fposmod(time_of_day + delta * rate / 60.0, 24.0)
	apply()


## Direction towards the sun in world space (X = east, Y = up, -Z = north).
static func sun_direction(day: int, hours: float, latitude_deg := LATITUDE_DEG) -> Vector3:
	var lat := deg_to_rad(latitude_deg)
	var decl := deg_to_rad(-23.44) * cos(TAU * (day + 10) / 365.0)
	var hour_angle := deg_to_rad(15.0 * (hours - 12.0))
	var sin_alt := sin(lat) * sin(decl) + cos(lat) * cos(decl) * cos(hour_angle)
	var alt := asin(clampf(sin_alt, -1.0, 1.0))
	# Azimuth measured from north towards east.
	var az := atan2(sin(hour_angle), cos(hour_angle) * sin(lat) - tan(decl) * cos(lat)) + PI
	return Vector3(sin(az) * cos(alt), sin(alt), -cos(az) * cos(alt))


func apply() -> void:
	var to_sun := sun_direction(day_of_year, time_of_day)
	var to_moon := sun_direction(day_of_year, fposmod(time_of_day + 12.0, 24.0))
	var elevation := rad_to_deg(asin(to_sun.y))
	var day := smoothstep(-6.0, 6.0, elevation)  # civil twilight to daylight

	if sun:
		_aim(sun, to_sun)
		var warm := Color(1.0, 0.55, 0.3).lerp(Color(1.0, 0.97, 0.92), smoothstep(0.0, 12.0, elevation))
		sun.light_color = warm
		sun.light_energy = 2.2 * smoothstep(-2.0, 4.0, elevation)
		sun.visible = elevation > -3.0
	if moon:
		_aim(moon, to_moon)
		moon.light_color = Color(0.62, 0.72, 1.0)
		moon.light_energy = 0.12 * (1.0 - day) * smoothstep(-2.0, 8.0, rad_to_deg(asin(to_moon.y)))
		moon.visible = moon.light_energy > 0.001
	if environment and environment.environment:
		var env := environment.environment
		env.ambient_light_energy = lerpf(0.15, 1.0, day)
		env.fog_light_color = Color(0.08, 0.1, 0.16).lerp(Color(0.74, 0.8, 0.88), day)
		env.background_energy_multiplier = lerpf(0.25, 1.0, day)
		var sky_mat := env.sky.sky_material as ProceduralSkyMaterial if env.sky else null
		if sky_mat:
			var dusk := 1.0 - smoothstep(0.0, 10.0, absf(elevation))  # near the horizon
			sky_mat.sky_top_color = Color(0.01, 0.015, 0.04).lerp(Color(0.22, 0.42, 0.75), day)
			var horizon := Color(0.03, 0.04, 0.08).lerp(Color(0.70, 0.79, 0.88), day)
			sky_mat.sky_horizon_color = horizon.lerp(Color(0.95, 0.62, 0.42), dusk * 0.6)
			sky_mat.ground_horizon_color = sky_mat.sky_horizon_color


static func _aim(light: DirectionalLight3D, towards_light: Vector3) -> void:
	# A directional light shines along its local -Z.
	var forward := -towards_light.normalized()
	var up := Vector3.UP if absf(forward.y) < 0.99 else Vector3.FORWARD
	light.global_basis = Basis.looking_at(forward, up)
