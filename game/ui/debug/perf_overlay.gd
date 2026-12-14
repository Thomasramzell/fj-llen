extends CanvasLayer
## Frame-time overlay. Shows FPS, the worst frame of the last second and
## basic renderer counters. Toggle with F3.

const WINDOW_S := 1.0

var _label: Label
var _elapsed := 0.0
var _worst_ms := 0.0
var _shown_worst_ms := 0.0


func _ready() -> void:
	layer = 100
	_label = Label.new()
	_label.position = Vector2(12, 12)
	_label.add_theme_font_size_override("font_size", 16)
	_label.add_theme_color_override("font_outline_color", Color.BLACK)
	_label.add_theme_constant_override("outline_size", 4)
	add_child(_label)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and event.keycode == KEY_F3:
		visible = not visible


func _process(delta: float) -> void:
	_worst_ms = maxf(_worst_ms, delta * 1000.0)
	_elapsed += delta
	if _elapsed >= WINDOW_S:
		_shown_worst_ms = _worst_ms
		_worst_ms = 0.0
		_elapsed = 0.0
	if not visible:
		return
	var draw_calls := Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME)
	var prims := Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME)
	var vram_mb := Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0
	_label.text = "%d fps | worst %.1f ms\ndraw calls %d | tris %.2f M | VRAM %.0f MB" % [
		Engine.get_frames_per_second(), _shown_worst_ms, draw_calls, prims / 1.0e6, vram_mb
	]
