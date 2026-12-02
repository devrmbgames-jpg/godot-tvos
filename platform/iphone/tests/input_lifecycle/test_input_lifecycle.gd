extends SceneTree

# These tests use the compiled engine's InputDefault, Viewport and BaseButton.
# UIKit readiness and actual background/foreground transitions require iOS.

const INSIDE = Vector2(40, 40)
const CANCEL_POSITION = Vector2(-1, -1)

class EventRecorder:

	extends Node

	var touches = []
	var mouse_buttons = []

	func _input(event):
		if event is InputEventScreenTouch:
			touches.append(event)
		elif event is InputEventMouseButton:
			mouse_buttons.append(event)

class DropReceiver:

	extends Control

	var drops = 0
	var drag_ends = 0
	var last_drag_succeeded = false

	func can_drop_data(_position, data):
		return data == "ios-input-test"

	func drop_data(_position, _data):
		drops += 1

	func _notification(what):
		if what == NOTIFICATION_DRAG_END:
			drag_ends += 1
			last_drag_succeeded = is_drag_successful()

var checks = 0
var failures = 0
var activations = 0
var toggles = 0
var button_downs = 0
var button_ups = 0
var cancel_on_button_down = false
var focus_out_on_button_down = false
var stop_callback_count = 0
var recorder


func _init():
	call_deferred("_run")


func _check(condition, description):
	checks += 1
	if not condition:
		failures += 1
		printerr("FAIL: ", description)


func _on_pressed():
	activations += 1


func _on_toggled(_pressed):
	toggles += 1


func _on_button_down():
	button_downs += 1
	if cancel_on_button_down:
		cancel_on_button_down = false
		stop_callback_count += 1
		# Match native stopRendering inside an input callback: enqueue cancellation,
		# flush while no more frames can run, then propagate focus loss if requested.
		_queue_touch(0, false, true, CANCEL_POSITION)
		Input.flush_buffered_events()
		if focus_out_on_button_down:
			notification(MainLoop.NOTIFICATION_WM_FOCUS_OUT)


func _on_button_up():
	button_ups += 1


func _make_button(toggle_mode = false):
	activations = 0
	toggles = 0
	button_downs = 0
	button_ups = 0
	stop_callback_count = 0
	recorder.touches.clear()
	recorder.mouse_buttons.clear()
	var button = Button.new()
	button.rect_position = Vector2(20, 20)
	button.rect_size = Vector2(100, 60)
	button.toggle_mode = toggle_mode
	button.connect("pressed", self, "_on_pressed")
	button.connect("toggled", self, "_on_toggled")
	button.connect("button_down", self, "_on_button_down")
	button.connect("button_up", self, "_on_button_up")
	get_root().add_child(button)
	return button


func _queue_touch(index, pressed, canceled = false, position = INSIDE):
	var event = InputEventScreenTouch.new()
	event.index = index
	event.pressed = pressed
	event.canceled = canceled
	event.position = position
	Input.parse_input_event(event)


func _queue_mouse(pressed, canceled = false, position = INSIDE):
	var event = InputEventMouseButton.new()
	event.button_index = BUTTON_LEFT
	event.button_mask = BUTTON_MASK_LEFT if pressed else 0
	event.pressed = pressed
	event.canceled = canceled
	event.position = position
	event.global_position = position
	Input.parse_input_event(event)


func _queue_mouse_move():
	var event = InputEventMouseMotion.new()
	event.position = INSIDE
	event.global_position = INSIDE
	event.relative = Vector2(1, 0)
	event.button_mask = BUTTON_MASK_LEFT
	Input.parse_input_event(event)


func _check_canceled_button(button, label):
	_check(button_downs == 1, label + ": one accepted press")
	_check(button_ups == 1, label + ": cancellation still releases the button")
	_check(activations == 0, label + ": canceled release does not activate")
	_check(toggles == 0, label + ": canceled release does not toggle")
	_check(button.get_draw_mode() != BaseButton.DRAW_PRESSED, label + ": press attempt cleared")
	_check(not Input.is_mouse_button_pressed(BUTTON_LEFT), label + ": mouse released")


func _test_buffered_finger_cancel():
	var button = _make_button()
	_queue_touch(0, true)
	_queue_touch(0, false, true, CANCEL_POSITION)
	_check(button_downs == 0, "buffered press waits for flush")
	Input.flush_buffered_events()
	_check_canceled_button(button, "buffered finger")
	_check(recorder.touches.size() == 2, "finger press and cancellation both delivered")
	_check(recorder.mouse_buttons.size() == 2, "emulated mouse press and cancellation delivered")
	if recorder.touches.size() == 2 and recorder.mouse_buttons.size() == 2:
		_check(recorder.touches[1].is_canceled(), "screen cancellation flag preserved")
		_check(recorder.mouse_buttons[1].is_canceled(), "mouse emulation preserves cancellation")
	button.free()


func _test_toggle_cancel_and_normal_release():
	var button = _make_button(true)
	_queue_touch(0, true)
	Input.flush_buffered_events()
	_check(Input.is_mouse_button_pressed(BUTTON_LEFT), "accepted touch holds emulated mouse")
	_queue_touch(0, false, true, CANCEL_POSITION)
	Input.flush_buffered_events()
	_check_canceled_button(button, "toggle finger")
	_check(not button.pressed, "cancel keeps toggle off")
	_queue_touch(0, true)
	_queue_touch(0, false)
	Input.flush_buffered_events()
	_check(activations == 1, "normal touch release still activates")
	_check(toggles == 1 and button.pressed, "normal touch release still toggles")
	_check(button_ups == 2, "normal release still emits button_up")
	button.free()


func _test_pencil_cancel_and_normal_release():
	var button = _make_button()
	# OSIPhone represents the Pencil as a native mouse button, not a screen touch.
	_queue_mouse(true)
	Input.flush_buffered_events()
	_queue_mouse(false, true, CANCEL_POSITION)
	Input.flush_buffered_events()
	_check_canceled_button(button, "pencil mouse")
	_queue_mouse(true)
	_queue_mouse(false)
	Input.flush_buffered_events()
	_check(activations == 1, "normal pencil release still activates")
	_check(button_ups == 2, "normal pencil release still emits button_up")
	button.free()


func _test_partial_cancel_preserves_primary_mouse():
	var button = _make_button()
	_queue_touch(0, true)
	_queue_touch(1, true)
	Input.flush_buffered_events()
	_queue_touch(1, false, true, CANCEL_POSITION)
	Input.flush_buffered_events()
	_check(Input.is_mouse_button_pressed(BUTTON_LEFT), "canceling secondary finger preserves primary mouse")
	_check(button.is_pressed(), "canceling secondary finger preserves primary button attempt")
	_queue_touch(0, false, true, CANCEL_POSITION)
	Input.flush_buffered_events()
	_check_canceled_button(button, "primary after partial cancel")
	button.free()


func _test_reentrant_cancel(accumulated_input, focus_out):
	Input.use_accumulated_input = accumulated_input
	var button = _make_button()
	cancel_on_button_down = true
	focus_out_on_button_down = focus_out
	_queue_touch(0, true)
	Input.flush_buffered_events()
	cancel_on_button_down = false
	focus_out_on_button_down = false
	var label = "reentrant cancel accumulated=%s focus_out=%s" % [accumulated_input, focus_out]
	_check(stop_callback_count == 1, label + ": one stop callback")
	_check_canceled_button(button, label)
	_check(recorder.touches.size() == 2, label + ": one touch begin and cancellation")
	if recorder.touches.size() == 2:
		_check(recorder.touches[0].is_pressed(), label + ": begin delivered before cancellation")
		_check(recorder.touches[1].is_canceled(), label + ": cancellation delivered last")
	button.free()
	Input.use_accumulated_input = true


func _test_drag_end(canceled):
	var receiver = DropReceiver.new()
	receiver.rect_position = Vector2(20, 20)
	receiver.rect_size = Vector2(100, 60)
	get_root().add_child(receiver)
	_queue_mouse(true)
	Input.flush_buffered_events()
	receiver.force_drag("ios-input-test", null)
	_queue_mouse_move()
	Input.flush_buffered_events()
	_check(get_root().gui_is_dragging(), "drag begins before release")
	_queue_mouse(false, canceled, CANCEL_POSITION if canceled else INSIDE)
	Input.flush_buffered_events()
	_check(not get_root().gui_is_dragging(), "release clears dragging state")
	_check(receiver.drag_ends == 1, "release emits one drag-end notification")
	_check(receiver.drops == (0 if canceled else 1), "canceled drag never drops; normal drag still drops")
	_check(receiver.last_drag_succeeded == (not canceled), "drag success distinguishes cancel and release")
	_check(not Input.is_mouse_button_pressed(BUTTON_LEFT), "drag release clears mouse state")
	receiver.free()


func _run():
	Input.use_accumulated_input = true
	get_root().size = Vector2(640, 360)
	recorder = EventRecorder.new()
	get_root().add_child(recorder)
	_test_buffered_finger_cancel()
	_test_toggle_cancel_and_normal_release()
	_test_pencil_cancel_and_normal_release()
	_test_partial_cancel_preserves_primary_mouse()
	_test_reentrant_cancel(true, false)
	_test_reentrant_cancel(false, false)
	_test_reentrant_cancel(true, true)
	_test_reentrant_cancel(false, true)
	_test_drag_end(true)
	_test_drag_end(false)
	print("iOS input lifecycle: ", checks, " checks, ", failures, " failures")
	quit(0 if failures == 0 else 1)
