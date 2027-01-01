## 時間演出。capture.gd が呼ぶ wet_pixels_seek(ms) で、Wet Pixels のステージを毎コマ操作する。
## ms = (番組の時刻 + offset) + 表示の種類 * 100000。時刻は単調増加で呼ぶ(足跡が積み重なるため)。
extends Node3D

const VIEWS := ["lit", "paint", "normals"]
const STEP := 1.0 / 60.0

var stage: Node3D
var cue: Dictionary
var now := 0.0          # シミュレーション済みの番組時刻(秒)
var ready_to_play := false
var dark := false


func _setup() -> void:
	cue = JSON.parse_string(FileAccess.get_file_as_string("res://timeline.json"))
	stage = load("res://stage.tscn").instantiate()
	add_child(stage)
	stage.set_process(false)
	now = -float(cue.offset)
	ready_to_play = true


func wet_pixels_seek(ms: int) -> void:
	if not ready_to_play:
		_setup()
	var view: String = VIEWS[ms / 100000]
	var t := float(ms % 100000) / 1000.0 - float(cue.offset)
	stage.defer_updates = true
	while now + STEP <= t:
		now += STEP
		_direct(now)
		stage.advance(STEP)
	_direct(t)
	stage.view = view
	stage.advance(0.0)


func _curve(points: Array, t: float) -> float:
	var previous: Array = points[0]
	for point: Array in points:
		if t < point[0]:
			return lerpf(previous[1], point[1], clampf((t - previous[0]) / maxf(0.001, point[0] - previous[0]), 0.0, 1.0))
		previous = point
	return previous[1]


func _direct(t: float) -> void:
	var off: bool = t >= cue.blackout[0] and t < cue.blackout[1]
	if off and not dark:
		stage.reset_interactions()  # 暗転中に足跡を消す
	dark = off

	var weather := {}
	for channel: String in cue.weather:
		weather[channel] = _curve(cue.weather[channel], t)
	stage.set_weather(weather)
	var level := clampi(int(floor(float(weather.cover) * 7.0)), 0, 4)
	for id: String in cue.snowy:
		stage.play_actor(id, "s%d" % level)

	# 点灯。消灯前と点灯後は全点灯。
	var lit := {}
	var flash := {}
	for event: Dictionary in cue.ignition:
		var on: bool = t < cue.blackout[0] or t >= event.at
		var boost := 1.0 if t < cue.blackout[0] or t < event.at else 1.0 + 0.9 * maxf(0.0, 1.0 - (t - event.at) / 0.35)
		for id: String in event.get("lamps", []):
			lit[id] = on
			flash[id] = boost
		for id: String in event.get("surfaces", []):
			stage.set_surface_light(id, boost if on else 0.0, 1.0 if on else 0.07, 1.0 if on else 0.0, 1.0 if on else 0.1)
	for bulb: Dictionary in stage.recipe.lights:
		var c := Color8(int(bulb.color[0]), int(bulb.color[1]), int(bulb.color[2]))
		var on: bool = lit.get(bulb.name, true)
		var boost: float = flash.get(bulb.name, 1.0)
		stage.set_light(bulb.name, c, float(bulb.power) * boost if on else 0.0, bulb.range, float(bulb.glow) * boost if on else 0.0)
	stage.set_surface_light("backdrop", 0.55 if off and t < cue.sky_back else 1.0)

	var walked := fposmod(t - float(cue.blackout[0]), float(cue.seconds))  # 暗転で巻き戻す
	for w: Dictionary in cue.walkers:
		var x: float = w.from[0] + w.speed[0] * walked
		var y: float = w.from[1] + w.speed[1] * walked
		stage.flip_actor(w.name, w.speed[0] < 0)
		stage.place_actor(w.name, Vector2i(roundi(x), roundi(y)), 0)
