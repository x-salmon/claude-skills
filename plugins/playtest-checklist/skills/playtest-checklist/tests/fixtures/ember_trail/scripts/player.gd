extends CharacterBody2D

func _ready():
	print("Player ready at spawn point")

func _process(delta):
	if Input.is_action_just_pressed("debug_skip_level"):
		print("Debug: skipping level")
		get_parent().next_level()

func take_hit():
	push_warning("Player hit with no shield")
	$Hud.show_message("You were scorched! Find water.")
	var vol = ProjectSettings.get_setting("audio/master_volume")
