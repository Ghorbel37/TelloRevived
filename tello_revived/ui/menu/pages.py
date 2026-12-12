"""The menu's pages: which rows each tab shows, and the one-line hint for each setting."""

import platform
import time
import webbrowser

import av
import pygame

from tello_revived import REPO_URL, VERSION
from tello_revived.system import desktop_entry as desktop
from tello_revived.telemetry import flight_history as flights_module
from tello_revived.core import missions
from tello_revived.i18n import N_, languages, t
from tello_revived.input.labels import pad_label
from tello_revived.config.paths import ANDROID, MEDIA_DIR
from tello_revived.config.settings import DRONE_MODELS, KEY_ACTIONS, PAD_ACTIONS, help_rows, stream_settings_supported

STREAM_KEYS = ("resolution", "stream_fps", "bitrate")  # SDK 3.0 only
TABS = ["Help", "Keyboard", "Gamepad", "HUD", "Flight", "Video & Power", "Flights", "Autopilot", "About"]
TAB_LABELS = {"Help": N_("common.help"), "Keyboard": N_("menu.keyboard"), "Gamepad": N_("menu.gamepad"), "HUD": N_("menu.hud"),
              "Flight": N_("menu.flight"), "Video & Power": N_("menu.video_power"), "Flights": N_("menu.flights"),
              "Autopilot": N_("menu.missions"), "About": N_("menu.about")}  # shown
if ANDROID:
    TABS.remove("Keyboard")  # a phone has no keyboard to bind

# One short line per setting, shown above the button bar while it's highlighted.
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


class Row:
    def __init__(self, kind, label, section=None, key=None, options=None,
                 lo=0, hi=0, step=1, fmt="{}", fn=None, hint=None):
        self.kind, self.label, self.section, self.key = kind, label, section, key
        self.options, self.lo, self.hi, self.step, self.fmt, self.fn = options, lo, hi, step, fmt, fn
        self.hint = hint or HINTS.get(section, {}).get(key)

    @property
    def selectable(self):
        return self.kind not in ("info", "help", "text")


class MenuPages:
    """Part of Menu: the rows on each page. Rows are rebuilt each time, so they always show the current state."""

    def rows(self):
        """The rows of the page that's showing."""
        pages = {"Help": self.help_page, "Keyboard": self.keyboard_page, "Gamepad": self.gamepad_page,
                 "HUD": self.hud_page, "Flight": self.flight_page, "Video & Power": self.video_page,
                 "Flights": self.flight_rows, "Autopilot": self.mission_rows, "About": self.about_rows}
        return pages[TABS[self.tab]]()

    def reset_row(self, section, label):
        return Row("button", label, fn=lambda: self.reset(section), hint=N_("menu.puts_this_page_back_to_its_defaults"))

    def help_page(self):
        return [Row("help", r) for r in help_rows(self.settings)]

    def keyboard_page(self):
        return [Row("key", label, "keys", a) for a, label in KEY_ACTIONS] + [self.reset_row("keys", N_("menu.reset_keyboard_to_defaults"))]

    def gamepad_page(self):
        return [Row("pad", label, "pad", a) for a, label in PAD_ACTIONS] + [self.reset_row("pad", N_("menu.reset_gamepad_to_defaults"))]

    def hud_page(self):
        items = [("top_bar", N_("menu.top_bar_battery_wi_fi_flight_time")), ("flight_data", N_("menu.altitude_speed_panel")),
                 ("heading", N_("menu.heading")), ("attitude", N_("menu.horizon_line")), ("sticks", N_("menu.stick_boxes")),
                 ("messages", N_("menu.messages")), ("hint_bar", N_("menu.button_guide_bottom_bar")),
                 ("sound_alerts", N_("menu.sound_alerts")), ("vibration_alerts", N_("menu.vibration_alerts_gamepad")),
                 ("video_fps", N_("menu.video_fps_and_app_delay"))]
        names = Row("choice", N_("menu.gamepad_buttons"), "hud", "button_names",
                    [("auto", N_("menu.auto")), ("playstation", N_("menu.playstation")), ("xbox", N_("menu.xbox"))])
        units = Row("choice", N_("menu.units"), "hud", "units", [("metric", N_("menu.metric_m_m_s")),
                    ("metric_kmh", N_("menu.metric_m_km_h")), ("imperial", N_("menu.imperial_ft_mph"))])
        language = Row("choice", N_("menu.language"), "app", "language",
                       [("auto", N_("menu.auto_system_language"))] + languages())
        return [language, names, units] + [Row("toggle", label, "hud", k) for k, label in items] \
            + [self.reset_row("hud", N_("menu.reset_hud_to_defaults"))]

    def flight_page(self):
        return [
            Row("choice", N_("menu.drone_model"), "drone", "model", DRONE_MODELS),
            Row("choice", N_("menu.move_with"), "flight", "move_stick",
                [("left", N_("common.left_stick")), ("right", N_("common.right_stick"))]),
            Row("number", N_("menu.slow_speed"), "flight", "speed_slow", lo=5, hi=100, step=5, fmt="{}%"),
            Row("number", N_("menu.normal_speed"), "flight", "speed_normal", lo=5, hi=100, step=5, fmt="{}%"),
            Row("number", N_("menu.fast_speed"), "flight", "speed_fast", lo=5, hi=100, step=5, fmt="{}%"),
            Row("number", N_("menu.precision_speed"), "flight", "precision",
                lo=0.1, hi=1.0, step=0.05, fmt="{:.0%}"),
            Row("number", N_("menu.stick_deadzone"), "flight", "deadzone", lo=0.0, hi=0.3, step=0.01, fmt="{:.2f}"),
            Row("number", N_("menu.stick_expo_softer_centre"), "flight", "expo", lo=0.0, hi=1.0, step=0.05,
                fmt="{:.2f}"),
            Row("toggle", N_("menu.retry_landing_automatically"), "flight", "retry_landing"),
            Row("number", N_("menu.failed_landings_before_warning"), "flight", "land_attempts", lo=1, hi=6),
            Row("number", N_("menu.pause_sticks_after_takeoff"), "flight", "takeoff_pause", lo=0, hi=10,
                fmt="{} s"),
            Row("toggle", N_("menu.land_before_quitting"), "flight", "land_on_quit"),
            Row("toggle", N_("menu.rejoin_the_drones_wi_fi_if_it_drops"), "flight", "rejoin_wifi"),
            self.reset_row("flight", N_("menu.reset_flight_settings_to_defaults")),
        ]

    def video_page(self):
        stream = [
            Row("choice", N_("menu.stream_resolution"), "power", "resolution",
                [("default", N_("menu.drone_default")), ("high", N_("menu.high_720p")), ("low", N_("menu.low_480p"))]),
            Row("choice", N_("menu.stream_frame_rate"), "power", "stream_fps",
                [("default", N_("menu.drone_default")), ("high", N_("menu.high_30")), ("middle", N_("menu.middle_15")), ("low", N_("menu.low_5"))]),
            Row("choice", N_("menu.stream_bitrate"), "power", "bitrate",
                [("default", N_("menu.drone_default")), ("auto", N_("menu.auto"))] + [(str(n), f"{n} Mbps") for n in range(1, 6)]),
        ] if stream_settings_supported(self.settings) else []
        return [
            Row("choice", N_("menu.video_stream"), "power", "video",
                [("flying", N_("menu.only_while_flying")), ("on", N_("menu.option_on")), ("off", N_("menu.option_off"))]),
            *stream,
            Row("choice", N_("menu.app_frame_rate"), "power", "app_fps", [(20, N_("menu.fps_20")), (30, N_("menu.fps_30")), (60, N_("menu.fps_60"))]),
            Row("choice", N_("menu.auto_land_at_battery"), "power", "auto_land_battery",
                [(0, N_("menu.option_off"))] + [(n, f"{n}%") for n in (10, 15, 20, 25, 30)]),
            Row("number", N_("menu.low_battery_warning"), "power", "low_battery_warning", lo=5, hi=50, step=5, fmt="{}%"),
            *self.media_rows(),
            self.reset_row("power", N_("menu.reset_video_power_to_defaults")),
        ]

    def flight_rows(self):
        """Past flights from the flight logs, newest first, and the battery trend across them."""
        folder = self.app.media_dir()
        flights = self.app.flights.list(folder)
        if not flights:
            return [Row("info", N_("menu.no_flight_logs_yet")),
                    Row("info", N_("menu.turn_on_video_power_save_flight_logs_and")),
                    Row("info", t("menu.looking_in_folder", folder=folder))]
        rows = [Row("text", t("menu.flights_count", count=len(flights)) if len(flights) > 1 else t("menu.one_flight"))]
        trend = flights_module.battery_trend(flights)
        if trend:
            recent, earlier = trend
            line = t("menu.battery_use", recent=f"{recent:.1f}")
            if earlier:
                line = t("menu.battery_use_and_earlier",
                         recent=f"{recent:.1f}", earlier=f"{earlier:.1f}")
            rows.append(Row("info", line))
            if earlier and recent > earlier * 1.15:
                rows.append(Row("info", N_("menu.recent_flights_drain_the_battery_faster")))
        dist, dist_unit = self.app.distance_units()
        for f in flights[:40]:
            minutes, seconds = divmod(int(f.duration), 60)
            label = t("menu.date_time_max_height_battery_start_end", date=f"{f.started:%Y-%m-%d %H:%M}",
                      time=f"{minutes}:{seconds:02d}", height=f"{f.max_height / 100 * dist:.1f} {dist_unit}",
                      start=f.battery_start, end=f.battery_end)
            row = Row("button", label, fn=lambda f=f: self.show_graph(f),
                      hint=self.delete_hint(f) or N_("menu.shows_height_battery_and_speed_over_this"))
            row.flight = f
            rows.append(row)
        return rows

    def delete_hint(self, flight):
        if self.pending_delete == flight.path:
            return t("menu.press_key_again_to_delete_this_flight", key=pad_label("square") if self.device == "gamepad" else "Del")
        return None

    def mission_list(self):
        """[(path, steps or the problem)] for the missions folder, read again at most once a second."""
        now = time.monotonic()
        if now - self._missions[0] > 1.0:
            found = []
            for path in missions.mission_files():
                try:
                    found.append((path, missions.load(path)))
                except missions.MissionError as e:
                    found.append((path, str(e)))
            self._missions = (now, found)
        return self._missions[1]

    def mission_rows(self):
        """Missions in the folder: running one closes the menu; a running one can be stopped here."""
        app = self.app
        rows = []
        if app.mission:
            rows += [Row("info", app.mission_status()),
                     Row("button", N_("menu.stop_the_mission"), fn=lambda: app.stop_mission(t("menu.reason_stopped_from_menu")),
                         hint=N_("menu.the_drone_hovers_where_it_is"))]
        else:
            rows.append(Row("info", N_("menu.take_off_then_pick_a_mission_moving_a")))
        rows.append(Row("text", N_("menu.ready_made")))
        for number, (name, what, _) in enumerate(missions.PRESETS):
            rows.append(Row("button", name, fn=lambda n=number: self.run_preset(n), hint=what))
        rows.append(Row("text", N_("menu.your_missions")))
        files = self.mission_list()
        if not files:
            rows.append(Row("info", N_("menu.none_yet_write_one_as_a_txt_file_in_the")))
        for path, steps in files:
            if isinstance(steps, str):  # a problem in the file
                rows.append(Row("button", t("menu.name_cant_fly_see_hint", name=path.stem),
                                fn=lambda p=path: self.run_mission(p), hint=steps))
            else:
                preview = ", ".join(step.label for step in steps[:4]) + (", ..." if len(steps) > 4 else "")
                rows.append(Row("button", t("menu.name_count_steps", name=path.stem, count=len(steps)),
                                fn=lambda p=path: self.run_mission(p), hint=preview))
        rows.append(Row("button", N_("menu.open_the_missions_folder"), fn=lambda: webbrowser.open(missions.MISSIONS_DIR.as_uri()),
                        hint=N_("menu.one_txt_file_per_mission_one_step_per")))
        return rows

    def about_rows(self):
        media = self.app.media_dir()
        return [
            Row("text", f"Tello Revived v{VERSION}"),
            Row("info", N_("menu.fly_a_dji_ryze_tello_with_a_gamepad_or")),
            Row("info", ""),
            Row("button", REPO_URL.removeprefix("https://"), fn=lambda: webbrowser.open(REPO_URL),
                hint=N_("menu.opens_in_your_browser")),
            Row("button", N_("menu.open_the_photos_and_videos_folder"), fn=lambda: webbrowser.open(media.as_uri()),
                hint=N_("menu.opens_in_your_file_manager")),
            *self.update_rows(),
            *self.menu_entry_rows(),
            Row("info", ""),
            Row("info", t("menu.settings_file_path", path=self.settings.path)),
            Row("info", t("menu.photos_videos_folder", folder=media)),
            Row("info", f"Python {platform.python_version()}, pygame-ce {pygame.version.ver}, "
                        f"PyAV {av.__version__}, {platform.system()} {platform.release()}"),
        ]

    def update_rows(self):
        app = self.app
        if app.new_release:
            tag, url = app.new_release
            first = Row("button", t("menu.update_available_version_open_the", version=tag),
                        fn=lambda: webbrowser.open(url), hint=N_("menu.opens_the_release_page_in_your_browser"))
        else:
            first = Row("info", app.update_state)
        return [first,
                Row("button", N_("menu.check_for_updates_now"), fn=app.check_for_updates,
                    hint=N_("menu.asks_github_for_the_latest_version")),
                Row("toggle", N_("menu.check_for_updates_when_the_app_opens"), "app", "check_updates",
                    hint=N_("menu.asks_github_once_at_start_never_shows"))]

    def menu_entry_rows(self):
        """Linux only: one button that adds the app to the applications menu, or removes it."""
        if not desktop.supported():
            return []
        if desktop.installed():
            return [Row("button", N_("menu.remove_from_the_applications_menu"), fn=self.app.toggle_menu_entry,
                        hint=N_("menu.deletes_the_menu_entry_and_icon_this_app"))]
        return [Row("button", N_("menu.add_to_the_applications_menu"), fn=self.app.toggle_menu_entry,
                    hint=N_("menu.so_it_appears_in_your_app_menu_with_its"))]

    def media_rows(self):
        folder = str(self.app.media_dir())
        if len(folder) > 48:
            folder = "..." + folder[-45:]
        rows = [Row("button", t("menu.photos_and_videos_folder", folder=folder), fn=self.app.choose_media_dir,
                    hint=N_("menu.choose_where_photos_and_recordings_are")),
                Row("toggle", N_("menu.save_flight_logs"), "files", "flight_log",
                    hint=N_("menu.a_csv_of_the_drones_telemetry_for_each"))]
        if self.settings["files"]["media_dir"]:
            rows.append(Row("button", N_("menu.use_the_default_folder"), fn=lambda: self.app.set_media_dir(""),
                            hint=t("menu.back_to_folder", folder=MEDIA_DIR)))
        return rows
