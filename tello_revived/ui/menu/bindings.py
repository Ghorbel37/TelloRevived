"""The keys and buttons the menu shows: what can be bound, and the help table of the current bindings."""

from tello_revived.i18n import N_, t
from tello_revived.input.labels import key_label, pad_label

KEY_ACTIONS = [
    ("forward", N_("settings.move_forward")), ("back", N_("settings.move_back")), ("left", N_("settings.move_left")), ("right", N_("settings.move_right")),
    ("up", N_("settings.climb")), ("down", N_("settings.descend")), ("turn_left", N_("settings.turn_left")), ("turn_right", N_("settings.turn_right")),
    ("precision", N_("settings.precision_hold")), ("flip", N_("settings.flip_hold_move_key")),
    ("takeoff", N_("common.take_off")), ("throw", N_("common.throw_go")), ("land", N_("common.land")),
    ("emergency", N_("settings.emergency_motor_stop")),
    ("photo", N_("common.photo")), ("record", N_("settings.start_stop_recording")), ("speed", N_("settings.cycle_speed_mode")),
    ("speed_slow", N_("settings.speed_slow")), ("speed_normal", N_("settings.speed_normal")), ("speed_fast", N_("settings.speed_fast")),
    ("help", N_("common.help")), ("settings", N_("common.settings")), ("autopilot", N_("menu.missions")), ("fullscreen", N_("settings.fullscreen")), ("quit", N_("common.quit")),
    ("camera", N_("settings.front_down_camera_edu_tt")),
]

PAD_ACTIONS = [
    ("takeoff", N_("common.take_off")), ("throw", N_("common.throw_go")), ("land", N_("common.land")), ("speed", N_("settings.cycle_speed_mode")),
    ("photo", N_("common.photo")), ("record", N_("settings.start_stop_recording")),
    ("flip", N_("settings.flip_hold_d_pad")), ("precision", N_("settings.precision_hold")),
    ("menu", N_("settings.help_settings")), ("autopilot", N_("menu.missions")), ("camera", N_("settings.front_down_camera_edu_tt")),
    ("emergency_1", N_("settings.emergency_button_1")), ("emergency_2", N_("settings.emergency_button_2_press_both")),
]


def help_rows(settings):
    """(what, keyboard, gamepad) rows describing the current bindings."""
    k = {a: key_label(s) for a, s in settings["keys"].items()}
    p = {a: pad_label(b) for a, b in settings["pad"].items()}
    stick = {"left": t("common.left_stick"), "right": t("common.right_stick")}
    move = settings["flight"]["move_stick"]
    other = stick["right" if move == "left" else "left"]
    return [
        (N_("settings.forward_back_sideways"), f"{k['forward']} {k['left']} {k['back']} {k['right']}", stick[move]),
        (N_("settings.climb_descend"), f"{k['up']} / {k['down']}", t("settings.stick_up_down", stick=other)),
        (N_("settings.turn"), f"{k['turn_left']} / {k['turn_right']}", t("settings.stick_left_right", stick=other)),
        (N_("settings.precision_hold"), k["precision"], p["precision"]),
        (N_("common.take_off"), k["takeoff"], p["takeoff"]),
        (N_("common.throw_go"), k["throw"], p["throw"]),
        (N_("common.land"), k["land"], p["land"]),
        (N_("settings.speed_mode"), f"{k['speed_slow']} {k['speed_normal']} {k['speed_fast']}"
                           + (f" / {k['speed']}" if settings["keys"]["speed"] else ""), p["speed"]),
        (N_("common.photo"), k["photo"], p["photo"]),
        (N_("settings.start_stop_recording"), k["record"], p["record"]),
        (N_("settings.flip"), t("settings.key_move_key", key=k["flip"]), t("settings.button_d_pad", button=p["flip"])),
        (N_("settings.emergency_motor_stop"), k["emergency"], f"{p['emergency_1']} + {p['emergency_2']}"),
        (N_("settings.help_settings"), f"{k['help']} / {k['settings']}", p["menu"]),
        (N_("menu.missions"), k["autopilot"], p["autopilot"]),
        (N_("settings.front_down_camera_edu_tt"), k["camera"], p["camera"]),
        (N_("settings.fullscreen"), k["fullscreen"], "-"),
        (N_("settings.quit_lands_first"), k["quit"], "-"),
    ]
