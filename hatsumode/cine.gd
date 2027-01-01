## カメラ演出版の演出。capture.gd が呼ぶ wet_pixels_seek(ms) の ms は、暗い夜空から数えた番組時刻 u。
## Wet Pixels のステージは平行投影だが、照明はワールド座標で計算されるので、
## カメラだけを透視投影に差し替えて実際に 3D 空間を動かす。
extends Node3D

const S := 0.4472135955
const C := 0.894427191
const STEP := 1.0 / 60.0

var stage: Node3D
var cam: Camera3D
var cue: Dictionary
var flakes: MultiMesh
var flake_paint: StandardMaterial3D
var seeds: Array = []
var cranes: Array[Sprite3D] = []
var people: Array[Sprite3D] = []
var shades: Array[Sprite3D] = []
var lamps_now := {}  # 灯りの名前 -> 今の強さ (0 は消灯)
var now := 0.0  # 進めた分の世界時刻
var ready_to_play := false


func _setup() -> void:
	cue = JSON.parse_string(FileAccess.get_file_as_string("res://timeline.json"))
	stage = load("res://stage.tscn").instantiate()
	add_child(stage)
	stage.set_process(false)
	cam = stage.get_node("PixelCamera")
	RenderingServer.set_default_clear_color(Color8(5, 7, 24))
	_make_flakes()
	_make_cranes()
	_make_crowd()
	ready_to_play = true


func wet_pixels_seek(ms: int) -> void:
	if not ready_to_play:
		_setup()
	var u := float(ms) / 1000.0
	var sim := _sim(u)
	stage.defer_updates = true
	while now + STEP <= sim:
		now += STEP
		_world(now)
		stage.advance(STEP)
	_world(sim)
	_lights(u)
	_camera(u)
	_snow(sim, u)
	_fly(sim)
	_walk(sim, u)
	stage.advance(0.0)


## 時間停止中は世界の時計だけを止める。カメラは動き続ける。
func _sim(u: float) -> float:
	var a: float = cue.freeze[0]
	var b: float = cue.freeze[1]
	return u if u < a else (a if u < b else u - (b - a))


func _curve(points: Array, t: float) -> float:
	var previous: Array = points[0]
	for point: Array in points:
		if t < point[0]:
			return lerpf(previous[1], point[1], clampf((t - previous[0]) / maxf(0.001, point[0] - previous[0]), 0.0, 1.0))
		previous = point
	return previous[1]


func _world(sim: float) -> void:
	var cover := _curve(cue.cover, sim)
	stage.set_weather({"cover": cover, "snow": 0.0, "wind": 0.28, "wet": 1.0, "mist": 0.05})
	var level := clampi(int(floor(cover * 7.0)), 0, 4)
	for id: String in cue.snowy:
		stage.play_actor(id, "s%d" % level)
	for w: Dictionary in cue.walkers:
		var x: float = w.from[0] + w.speed[0] * sim
		var y: float = w.from[1] + w.speed[1] * sim
		stage.flip_actor(w.name, w.speed[0] < 0)
		stage.place_actor(w.name, Vector2i(roundi(x), roundi(y)), 0)


func _lights(u: float) -> void:
	# 最後は空を向いたところで、灯りが静かに落ちる
	var fade := 1.0 - smoothstep(cue.lights_out[0], cue.lights_out[1], u)
	var lit := {}
	var flash := {}
	for event: Dictionary in cue.ignition:
		var on: bool = u >= event.at and fade > 0.0
		var boost := 1.0
		if on:
			var age: float = u - event.at
			boost = 1.0 + 1.1 * maxf(0.0, 1.0 - age / 0.45)
			if event.get("flicker", false) and age < 0.5:  # 火が入るときのまたたき
				boost *= 0.35 if int(age * 16.0) % 3 == 1 else 1.0
		for id: String in event.get("lamps", []):
			lit[id] = on
			flash[id] = boost
		for id: String in event.get("surfaces", []):
			var k := fade if on else 0.0
			stage.set_surface_light(id, boost * k, lerpf(0.06, 1.0, k), k, lerpf(0.1, 1.0, k))
	for bulb: Dictionary in stage.recipe.lights:
		var c := Color8(int(bulb.color[0]), int(bulb.color[1]), int(bulb.color[2]))
		var on: bool = lit.get(bulb.name, false)
		var boost: float = flash.get(bulb.name, 1.0)
		lamps_now[bulb.name] = boost * fade if on else 0.0
		stage.set_light(bulb.name, c, float(bulb.power) * boost * fade if on else 0.0, bulb.range, float(bulb.glow) * boost * fade if on else 0.0)
	stage.set_surface_light("backdrop", 1.0)
	stage.play_actor("sheep", "up" if u >= cue.sheep_up[0] and u < cue.sheep_up[1] else "idle")


## 鍵 [時刻, x, 接地の y, 高さ, 画面に入る縦幅, 回り込み角, 見下ろし角, 距離, 緩急]
func _camera(u: float) -> void:
	var keys: Array = cue.camera
	var i := 0
	while i < keys.size() - 2 and u >= keys[i + 1][0]:
		i += 1
	var a: Array = keys[i]
	var b: Array = keys[i + 1]
	var k := clampf((u - a[0]) / (b[0] - a[0]), 0.0, 1.0)
	match b[8]:
		"soft": k = k * k * k * (k * (6.0 * k - 15.0) + 10.0)
		"whip": k = 16.0 * pow(k, 5) if k < 0.5 else 1.0 - pow(-2.0 * k + 2.0, 5) / 2.0
		"in": k = k * k
		"out": k = 1.0 - (1.0 - k) * (1.0 - k)
		"ease": k = k * k * (3.0 - 2.0 * k)
	var v := []
	for n in range(1, 8):
		v.append(lerpf(a[n], b[n], k))
	var height := exp(lerpf(log(a[4]), log(b[4]), k))
	var dist := exp(lerpf(log(a[7]), log(b[7]), k))
	var yaw := deg_to_rad(v[4])
	var pitch := deg_to_rad(v[5])
	var target := Vector3(v[0], v[2] / C, v[1] / S)
	cam.projection = Camera3D.PROJECTION_PERSPECTIVE
	cam.keep_aspect = Camera3D.KEEP_HEIGHT
	cam.fov = rad_to_deg(2.0 * atan(height * 0.5 / dist))
	cam.near = maxf(20.0, dist - 1600.0)
	cam.far = dist + 6000.0
	cam.position = target + Vector3(sin(yaw) * cos(pitch), sin(pitch), cos(yaw) * cos(pitch)) * dist
	cam.rotation = Vector3(-pitch, yaw, 0.0)


## 時間停止の直前に空を渡る鶴。奥行きの違う位置に置き、回り込むと視差が出る。
func _make_cranes() -> void:
	var texture := ImageTexture.create_from_image(Image.load_from_file("res://cranes.png"))
	for i in cue.cranes.size():
		var bird := Sprite3D.new()
		bird.texture = texture
		bird.hframes = 3
		bird.pixel_size = 1.35
		bird.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		bird.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
		bird.alpha_cut = SpriteBase3D.ALPHA_CUT_DISCARD
		bird.shaded = false
		bird.visible = false
		add_child(bird)
		cranes.append(bird)


func _fly(sim: float) -> void:
	var stop: float = cue.freeze[0]
	for i in cranes.size():
		var c: Array = cue.cranes[i]
		var bird := cranes[i]
		var age := sim - stop
		bird.visible = age > -2.6 and age < 4.5
		var sx: float = c[0] - 62.0 * age
		var sy: float = c[1] - 16.0 * age + 3.0 * sin(sim * 5.0 + i * 1.7)
		var depth: float = c[2]
		bird.position = Vector3(sx + cue.offset[0], (depth - sy) / C, (depth + cue.offset[1]) / S)
		bird.frame = [0, 1, 2, 1][int(sim * 8.0 + i * 1.3) % 4]


## 参拝客。一人ずつ地面に立てるので、どの角度から見ても足が浮かない。
func _make_crowd() -> void:
	var sheet := ImageTexture.create_from_image(Image.load_from_file("res://crowd.png"))
	var blot := Image.create(11, 7, false, Image.FORMAT_RGBA8)
	for y in 7:
		for x in 11:
			if Vector2((x - 5) / 5.5, (y - 3) / 3.5).length() <= 1.0:
				blot.set_pixel(x, y, Color(0.02, 0.02, 0.08, 0.45))
	var shade_texture := ImageTexture.create_from_image(blot)
	for i in cue.crowd.size():
		var body := Sprite3D.new()
		body.texture = sheet
		body.hframes = 8
		body.vframes = cue.crowd.size()
		body.pixel_size = 1.0
		body.offset = Vector2(0, 10)
		body.scale = Vector3(1.0, 1.0 / C, 1.0)
		body.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
		body.alpha_cut = SpriteBase3D.ALPHA_CUT_DISCARD
		body.shaded = false
		add_child(body)
		people.append(body)
		var shade := Sprite3D.new()
		shade.texture = shade_texture
		shade.axis = Vector3.AXIS_Y
		shade.pixel_size = 1.0
		shade.scale = Vector3(1.0, 1.0, 0.5 / S)
		shade.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
		shade.shaded = false
		add_child(shade)
		shades.append(shade)


func _walk(sim: float, u: float) -> void:
	var fade := 1.0 - smoothstep(cue.lights_out[0], cue.lights_out[1], u)
	# 点灯前も近くの灯りは受ける。番が来たら 0.5 秒かけて明るくする
	var on: float = fade * smoothstep(cue.crowd_on - 0.1, cue.crowd_on + 0.4, u)
	for i in people.size():
		var p: Array = cue.crowd[i]
		var cycle := fposmod(sim / 2.4 + p[3], 1.0)  # 2.4 秒で一往復
		var x: float = p[0] + roundf(p[2] * (4.0 * absf(cycle - 0.5) - 1.0))
		var step := (int(sim / 0.15) + int(p[3] * 4.0)) % 4
		people[i].frame = i * 8 + (4 if cycle < 0.5 else 0) + step
		people[i].position = Vector3(x, 0.0, p[1] / S)
		var near := _lamps(x, p[1])
		var unlit := Color(0.2, 0.21, 0.36) + Color(near.x, near.y, near.z, 0.0)
		var lit := Color(minf(0.46 + near.x, 1.1), minf(0.44 + near.y, 1.05), minf(0.56 + near.z, 1.05))
		people[i].modulate = unlit.lerp(lit, on)
		shades[i].position = Vector3(x, 0.6, p[1] / S)


## 素材の面と違い人物には照明計算が掛からないので、近くの灯りの色を足して近づける。
func _lamps(x: float, depth: float) -> Vector3:
	var light := Vector3.ZERO
	for bulb: Dictionary in stage.recipe.lights:
		if not bulb.has("at"):
			continue
		var away := Vector3(x - bulb.at[0], bulb.height, depth - bulb.at[1]).length()
		var reach := maxf(0.0, 1.0 - away / float(bulb.range))
		var color := Vector3(bulb.color[0], bulb.color[1], bulb.color[2]) / 255.0
		light += color * float(bulb.power) * lamps_now.get(bulb.name, 0.0) * reach * reach * 0.35
	return light


## 3D 空間に浮かぶ雪。カメラが動くと視差が出て、時間停止中は空中で止まる。
func _make_flakes() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 2027
	var quad := QuadMesh.new()
	quad.size = Vector2(1, 1)
	flake_paint = StandardMaterial3D.new()
	flake_paint.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	flake_paint.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	flake_paint.billboard_keep_scale = true
	flake_paint.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	flake_paint.albedo_color = Color(0.86, 0.9, 1.0, 0.85)
	quad.material = flake_paint
	flakes = MultiMesh.new()
	flakes.transform_format = MultiMesh.TRANSFORM_3D
	flakes.mesh = quad
	flakes.instance_count = int(cue.flakes)
	var node := MultiMeshInstance3D.new()
	node.multimesh = flakes
	node.custom_aabb = AABB(Vector3(-4000, -4000, -4000), Vector3(9000, 9000, 9000))
	add_child(node)
	for i in flakes.instance_count:
		seeds.append([rng.randf_range(0, 720), rng.randf_range(0, 720), rng.randf_range(590 / S, 1000 / S),
			rng.randi_range(1, 2), rng.randf_range(0, TAU), rng.randi_range(2, 6), rng.randf_range(0.8, 1.9)])


func _snow(sim: float, u: float) -> void:
	var period: float = cue.period  # ループの継ぎ目で雪の位置が一致する周期
	var size := sqrt(float(_height()) / 660.0)
	flake_paint.albedo_color.a = 0.6 if u < cue.ignition[0].at or u >= cue.lights_out[1] else 0.85
	for i in flakes.instance_count:
		var s: Array = seeds[i]
		var phase := sim / period
		var y := fposmod(s[1] - 720.0 * s[3] * phase, 720.0)
		var x: float = s[0] + 7.0 * sin(s[4] + TAU * s[5] * phase)
		var basis := Basis.from_scale(Vector3.ONE * s[6] * size)
		flakes.set_instance_transform(i, Transform3D(basis, Vector3(x, y, s[2])))


func _height() -> float:
	return 2.0 * tan(deg_to_rad(cam.fov) * 0.5) * cam.position.distance_to(Vector3(cam.position.x, 0, 1600))
