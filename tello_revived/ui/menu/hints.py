"""One short line per setting, shown above the menu's button bar while it's highlighted."""

from tello_revived.i18n import N_

_MOVE = {"forward": N_("menu.flies_forward"), "back": N_("menu.flies_backward"), "left": N_("menu.slides_left_without_turning"),
         "right": N_("menu.slides_right_without_turning"), "up": N_("menu.climbs"), "down": N_("menu.descends"),
         "turn_left": N_("menu.turns_left_on_the_spot"), "turn_right": N_("menu.turns_right_on_the_spot")}
_ACTIONS = {"precision": N_("menu.hold_for_slow_fine_moves"), "takeoff": N_("menu.takes_off_and_hovers"),
            "throw": N_("menu.starts_the_motors_toss_the_drone_within"),
            "land": N_("menu.lands_where_it_is"), "emergency": N_("menu.cuts_the_motors_at_once_the_drone_falls"),
            "photo": N_("menu.saves_the_current_frame_to_the_media"), "record": N_("menu.starts_or_stops_a_video"),
            "speed": N_("menu.cycles_slow_normal_fast"), "speed_slow": N_("menu.switches_to_slow_speed"),
            "speed_normal": N_("menu.switches_to_normal_speed"), "speed_fast": N_("menu.switches_to_fast_speed")}
HINTS = {
    "keys": {**_MOVE, **_ACTIONS, "flip": N_("menu.hold_then_a_move_key_to_flip_that_way"), "help": N_("menu.shows_the_controls"),
             "settings": N_("menu.opens_this_screen"), "autopilot": N_("menu.opens_the_autopilot_page"), "fullscreen": N_("menu.fullscreen_on_off"),
             "quit": N_("menu.quits_lands_first_if_flying"),
             "camera": N_("menu.tello_edu_robomaster_tt_switch_to_the")},
    "pad": {**_ACTIONS, "flip": N_("menu.hold_then_the_d_pad_to_flip_that_way"), "menu": N_("menu.opens_help_and_settings"), "autopilot": N_("menu.opens_the_autopilot_page"),
            "emergency_1": N_("menu.press_both_emergency_buttons_together"), "emergency_2": N_("menu.press_both_emergency_buttons_together"),
            "camera": N_("menu.tello_edu_robomaster_tt_switch_to_the")},
    "hud": {"top_bar": N_("menu.battery_wi_fi_flight_time_temperature"), "flight_data": N_("menu.altitude_height_speed_climb_rate"),
            "heading": N_("menu.angle_turned_since_power_on_no_compass"), "attitude": N_("menu.shows_the_drones_tilt"),
            "sticks": N_("menu.shows_your_stick_positions"), "messages": N_("menu.short_status_messages"),
            "hint_bar": N_("menu.the_buttons_you_can_use_right_now"), "video_fps": N_("menu.video_frames_per_second_and_the_apps_own"),
            "sound_alerts": N_("menu.beeps_for_low_battery_auto_land_failed"),
            "vibration_alerts": N_("menu.the_same_alerts_felt_through_the_gamepad"),
            "units": N_("menu.for_height_and_speed_in_the_flight_data"),
            "button_names": N_("menu.how_gamepad_buttons_are_named_auto_goes")},
    "drone": {"model": N_("menu.hides_settings_your_drone_cant_use")},
    "app": {"language": N_("menu.the_apps_language_auto_follows_the")},
    "flight": {"move_stick": N_("menu.this_stick_moves_the_other_climbs_and"),
               "speed_slow": N_("menu.top_speed_in_slow_mode"), "speed_normal": N_("menu.top_speed_in_normal_mode"),
               "speed_fast": N_("menu.top_speed_in_fast_mode"), "precision": N_("menu.speed_while_precision_is_held"),
               "deadzone": N_("menu.ignores_small_stick_drift"), "expo": N_("menu.gentler_near_the_centre_full_at_the_edge"),
               "retry_landing": N_("menu.resends_land_until_it_touches_down"), "land_attempts": N_("menu.failed_landings_before_the_warning"),
               "takeoff_pause": N_("menu.ignores_the_sticks_right_after_takeoff"), "land_on_quit": N_("menu.quitting_while_flying_lands_first"),
               "rejoin_wifi": N_("menu.only_if_it_drops_mid_flight_switching")},
    "power": {"video": N_("menu.streaming_heats_the_drone_and_uses"), "resolution": N_("menu.lower_uses_less_wi_fi_and_battery"),
              "stream_fps": N_("menu.lower_uses_less_battery"), "bitrate": N_("menu.lower_is_smoother_on_weak_wi_fi"),
              "app_fps": N_("menu.lower_saves_pc_battery"), "auto_land_battery": N_("menu.lands_by_itself_at_this_level"),
              "low_battery_warning": N_("menu.warns_at_this_battery_level")},
}
