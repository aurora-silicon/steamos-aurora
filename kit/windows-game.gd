# Plays Godot's demo "Platformer 3D" by itself, for kit/windows: runs, jumps,
# shoots and collects coins. Godot starts it instead of the game's own scene
# (--script).
#
# arguments, after "--": OUTPUT PICTURE NAME SECONDS FRAMES
#   OUTPUT    gets the three results: "ok ..." or "FAIL ..."
#   PICTURE   gets what the game's camera saw at the end
#   NAME      begins each result
#   SECONDS   of the game, after one second of standing still
#   FRAMES    that it must draw in each second
extends SceneTree

const COINS := 5
# On a platform with 16 coins, and a view of it with an enemy, trees and the sky.
const START := Vector3(-12.0, 5.0, 3.0)
const VIEW := START + Vector3(0.0, 2.0, 5.0)
const REFERENCE := \
	"192822528b596981b16981b16981b1676277657fb05558725659726c84b06e85b06f8ab36981b16981b16981b16982b1" + \
	"27252a4a383826252e463537353137104723114a24104a240e4022114a25275936738ab03230362c2a312c2b32392d30" + \
	"27252926252927252a4c3b394a393a36292e614d3c8e82552a23293526295e6073294c37392f3329293026262e2b292f" + \
	"27252927262a3d34336456444836372e313a4e4336614d3c3527292123296c957364906c392e332b2a302b2a2f382c2f" + \
	"4733344733344734342d2c3035272a50653c104a28566e7614352011381f133d212345312d2c322c2c3228293029292e" + \
	"26252c322e3228272c2a2a2f3c88463a82454990504171472a292e27262b282a3122322e2b2c32971e26392d30322b2f" + \
	"28272b47333326442d3c81413f7d4133793e387c41465d322b2a2e27282d37393f174a2b43864d3e8149326141588b63" + \
	"4a37352b7638327e3e3685402f783a378141155f29387a4136282b34292b2d2b2d42854b2b2e3431333a254932244632" + \
	"2b763744944b378a42327e3c2e773930783b22632f44924b114925104524124926418949164828174b2a2237281b3b29"

var output: FileAccess
var arguments := OS.get_cmdline_user_args()
var player: Player
var goal: Area3D
var skipped := {}
var ticks := 0
var goal_since := 0
var nearest := INF
var times: Array[float] = []
var last := 0
var eye: SubViewport


func say(word: String, rest: String) -> void:
	var line := "%s %s: %s" % [word, arguments[2], rest]
	print(line)
	output.store_line(line)
	output.flush()


func _initialize() -> void:
	output = FileAccess.open(arguments[0], FileAccess.WRITE)
	change_scene_to_file("res://game.tscn")


func _process(_delta: float) -> bool:
	var now := Time.get_ticks_usec()
	if ticks > 60:
		times.append((now - last) / 1e6)
	last = now
	return false


func _physics_process(_delta: float) -> bool:
	if current_scene == null:
		return false
	ticks += 1
	if ticks == 1:
		player = current_scene.get_node("Player")
		player.initial_position = START
		player.position = START
		player.reset_physics_interpolation()
		player.get_node("Target/Camera3D").position = START + Vector3(-3, 1, 0)
		look()
	elif ticks == 60:
		compare(eye.get_texture().get_image())
		eye.queue_free()
	elif ticks > 60:
		play()
	if ticks < 60 * (int(arguments[3]) + 1):
		return false
	finish()
	return true


# The same view in every run, however large the window is.
func look() -> void:
	eye = SubViewport.new()
	eye.size = Vector2i(640, 360)
	eye.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	eye.world_3d = root.find_world_3d()
	var camera := Camera3D.new()
	eye.add_child(camera)
	root.add_child(eye)
	camera.look_at_from_position(VIEW, START)
	camera.current = true


# With the view as a GPU of software drew it: 16 x 9 fields, the mean colour of
# each. A few may be off, where sparks fly and coins turn: 3 were in CI, and 128
# with another view.
func compare(image: Image) -> void:
	image.save_png(arguments[1].replace(".png", "-view.png"))
	image.convert(Image.FORMAT_RGB8)
	image.resize(16, 9, Image.INTERPOLATE_TRILINEAR)
	var seen := image.get_data()
	var right := REFERENCE.hex_decode()
	var sum := 0
	var off := 0
	for field in range(0, seen.size(), 3):
		var most := 0
		for i in range(field, field + 3):
			sum += absi(seen[i] - right[i])
			most = maxi(most, absi(seen[i] - right[i]))
		if most > 20:
			off += 1
	var mean := float(sum) / seen.size()
	var words := "%d of 144 fields are off, %.1f of 255 in the mean" % [off, mean]
	if off <= 6 and mean < 5:
		say("ok", "the view of the level is right (%s)" % words)
	else:
		say("FAIL", "the view of the level is wrong (%s): %s" % [words, seen.hex_encode()])


func finish() -> void:
	root.get_texture().get_image().save_png(arguments[1])
	var enemies := current_scene.get_node("Enemies").get_child_count()
	say("ok" if player.coins >= COINS else "FAIL", "%d coins collected by running and jumping, %d of 4 enemies left" % [player.coins, enemies])
	var whole: float = times.reduce(func(sum: float, time: float) -> float: return sum + time, 0.0)
	times.sort()
	var rate := times.size() / whole
	say("ok" if rate >= float(arguments[4]) else "FAIL", "%.0f frames per second, %.0f in the slowest hundredth, at %dx%d on %s" % [rate,
		1 / times[times.size() * 99 / 100], root.size.x, root.size.y, RenderingServer.get_video_adapter_name()])


# To the nearest coin, and to another one after three seconds without getting nearer.
func play() -> void:
	var here := player.global_position
	if goal != null and (goal.taken or ticks - goal_since > 180):
		if not goal.taken:
			skipped[goal] = ticks
		goal = null
	if goal == null:
		nearest = INF
		for coin: Area3D in current_scene.get_node("Coins").get_children():
			var far := coin.global_position.distance_to(here)
			var up := coin.global_position.y - here.y
			if up < -1.5 or up > 3.3:    # on another floor
				far += 100
			if not coin.taken and far < nearest and ticks - skipped.get(coin, -9999) > 1200:
				nearest = far
				goal = coin
		goal_since = ticks
	if goal == null:
		return
	var way := goal.global_position - here
	if goal_since == ticks:
		nearest = way.length()
	if way.length() < nearest - 0.3:
		nearest = way.length()
		goal_since = ticks
	var view: Basis = player.get_node("Target/Camera3D").global_transform.basis
	var flat := Vector3(way.x, 0, way.z).normalized()
	var right := flat.dot(Vector3(view.x.x, 0, view.x.z).normalized())
	var back := flat.dot(Vector3(view.z.x, 0, view.z.z).normalized())
	press(&"move_right", right)
	press(&"move_left", -right)
	press(&"move_back", back)
	press(&"move_forward", -back)
	press(&"jump", 1.0 if (way.y > 0.8 or ticks - goal_since > 60) and ticks % 60 < 40 else 0.0)
	press(&"shoot", 1.0 if ticks % 90 < 5 else 0.0)


func press(action: StringName, strength: float) -> void:
	if strength > 0.0:
		Input.action_press(action, strength)
	else:
		Input.action_release(action)
