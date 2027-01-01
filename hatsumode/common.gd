## director.gd と cine.gd が共に使う処理。


static func curve(points: Array, t: float) -> float:
	var previous: Array = points[0]
	for point: Array in points:
		if t < point[0]:
			return lerpf(previous[1], point[1], clampf((t - previous[0]) / maxf(0.001, point[0] - previous[0]), 0.0, 1.0))
		previous = point
	return previous[1]


## 積雪の量に合わせて、雪をかぶる素材の絵を切り替える。
static func snow_cels(stage: Node3D, ids: Array, cover: float) -> void:
	var level := clampi(int(floor(cover * 7.0)), 0, 4)
	for id: String in ids:
		stage.play_actor(id, "s%d" % level)


static func walk(stage: Node3D, walkers: Array, t: float) -> void:
	for w: Dictionary in walkers:
		var x: float = w.from[0] + w.speed[0] * t
		var y: float = w.from[1] + w.speed[1] * t
		stage.flip_actor(w.name, w.speed[0] < 0)
		stage.place_actor(w.name, Vector2i(roundi(x), roundi(y)), 0)
