"""In-app help and settings screen, driven by keyboard, gamepad or mouse."""

import platform
import time
import webbrowser

import av
import pygame

from tello_revived import REPO_URL, VERSION, desktop
from tello_revived import flights as flights_module
from tello_revived import missions
from tello_revived.i18n import N_, languages, t
from tello_revived.labels import key_label, pad_label
from tello_revived.paths import ANDROID, MEDIA_DIR
from tello_revived.settings import DRONE_MODELS, KEY_ACTIONS, PAD_ACTIONS, help_rows, stream_settings_supported

STREAM_KEYS = ("resolution", "stream_fps", "bitrate")  # SDK 3.0 only
TABS = ["Help", "Keyboard", "Gamepad", "HUD", "Flight", "Video & Power", "Flights", "Autopilot", "About"]
TAB_LABELS = {"Help": N_("common.help"), "Keyboard": N_("menu.keyboard"), "Gamepad": N_("menu.gamepad"), "HUD": N_("menu.hud"),
              "Flight": N_("menu.flight"), "Video & Power": N_("menu.video_power"), "Flights": N_("menu.flights"),
              "Autopilot": N_("menu.missions"), "About": N_("menu.about")}  # shown
if ANDROID:
    TABS.remove("Keyboard")  # a phone has no keyboard to bind

ACCENT = (120, 190, 255)
YELLOW = (240, 200, 60)
RED = (240, 70, 60)
GREEN = (90, 220, 120)
DIM = (150, 150, 150)
ROW_H = 28
HINT_H = 26  # line above the button bar for the highlighted setting's hint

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


class Menu:
    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self.is_open = False
        self.tab = 0
        self.sel = 0
        self.scroll = 0
        self.capture = None  # ("key" | "pad", action) while waiting for a new binding
        self.graph = None  # the Flight shown as a graph on the Flights page
        self.pending_delete = None  # a flight log waiting for the second Del / Square
        self._missions = (0.0, [])  # (when read, mission_list())
        self.device = "mouse" if ANDROID else "keyboard"  # on a phone, taps come as mouse clicks
        self.box = None  # where the window was drawn: a click outside it closes it
        self.close_rect = None  # its X button
        self.tab_rects = []
        self.row_rects = []

    # ---- content -------------------------------------------------------------

    def rows(self):
        name = TABS[self.tab]
        reset = lambda section, label: Row("button", label, fn=lambda: self.reset(section),
                                          hint=N_("menu.puts_this_page_back_to_its_defaults"))
        if name == "Help":
            return [Row("help", r) for r in help_rows(self.settings)]
        if name == "About":
            return self.about_rows()
        if name == "Flights":
            return self.flight_rows()
        if name == "Autopilot":
            return self.mission_rows()
        if name == "Keyboard":
            return [Row("key", label, "keys", a) for a, label in KEY_ACTIONS] + [reset("keys", N_("menu.reset_keyboard_to_defaults"))]
        if name == "Gamepad":
            return [Row("pad", label, "pad", a) for a, label in PAD_ACTIONS] + [reset("pad", N_("menu.reset_gamepad_to_defaults"))]
        if name == "HUD":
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
                + [reset("hud", N_("menu.reset_hud_to_defaults"))]
        if name == "Flight":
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
                reset("flight", N_("menu.reset_flight_settings_to_defaults")),
            ]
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
            reset("power", N_("menu.reset_video_power_to_defaults")),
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

    def run_mission(self, path):
        self.app.start_mission(path)
        if self.app.mission:
            self.close()  # watch it fly

    def run_preset(self, number):
        self.app.start_preset(number)
        if self.app.mission:
            self.close()

    def show_graph(self, flight):
        self.graph = flight

    def delete_hint(self, flight):
        if self.pending_delete == flight.path:
            return t("menu.press_key_again_to_delete_this_flight", key=pad_label("square") if self.device == "gamepad" else "Del")
        return None

    def selected_flight(self):
        """The flight Del / Square applies to: the one shown, or the one highlighted in the list."""
        if self.graph:
            return self.graph
        rows = self.rows()
        return getattr(rows[self.sel], "flight", None) if self.sel < len(rows) else None

    def delete_flight(self, flight):
        """First press asks, the second deletes the log (it can't be undone)."""
        if self.pending_delete != flight.path:
            self.pending_delete = flight.path
            return
        self.pending_delete = None
        try:
            flight.path.unlink()
        except OSError as e:
            return self.app.tello.log(t("menu.couldnt_delete_file_error", file=flight.path.name, error=e.strerror or e))
        self.app.flights.cache.pop(flight.path, None)
        self.graph = None
        self.app.tello.log(t("menu.deleted_file", file=flight.path.name))
        self._fix_selection(-1)

    def menu_entry_rows(self):
        """Linux only: one button that adds the app to the applications menu, or removes it."""
        if not desktop.supported():
            return []
        if desktop.installed():
            return [Row("button", N_("menu.remove_from_the_applications_menu"), fn=self.app.toggle_menu_entry,
                        hint=N_("menu.deletes_the_menu_entry_and_icon_this_app"))]
        return [Row("button", N_("menu.add_to_the_applications_menu"), fn=self.app.toggle_menu_entry,
                    hint=N_("menu.so_it_appears_in_your_app_menu_with_its"))]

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

    # ---- open / close --------------------------------------------------------

    def open(self, tab="Help"):
        self.is_open = True
        self.tab = TABS.index(tab)
        self.sel = self.scroll = 0
        self.capture = None
        self._fix_selection(1)

    def close(self):
        self.is_open = False
        self.capture = None
        self.graph = None

    def toggle(self, tab):
        if self.is_open:
            self.close()
        else:
            self.open(tab)

    # ---- editing -------------------------------------------------------------

    def changed(self, section, key):
        self.settings.save()
        self.app.on_setting_changed(section, key)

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

    def reset(self, section):
        self.settings.reset(section)
        self.app.on_setting_changed(section, None)
        self.app.tello.log(t("menu.page_reset_to_defaults", page=t(TAB_LABELS[TABS[self.tab]])))

    def activate(self, row, direction=1):
        s = self.settings
        if row.kind == "toggle":
            s[row.section][row.key] = not s[row.section][row.key]
        elif row.kind == "choice":
            values = [v for v, _ in row.options]
            cur = s[row.section][row.key]
            i = values.index(cur) if cur in values else 0
            s[row.section][row.key] = values[(i + direction) % len(values)]
        elif row.kind == "number":
            v = s[row.section][row.key] + direction * row.step
            v = min(row.hi, max(row.lo, v))
            s[row.section][row.key] = round(v, 4) if isinstance(row.step, float) else int(v)
        elif row.kind in ("key", "pad"):
            self.capture = (row.kind, row.key)
            return
        elif row.kind == "button":
            row.fn()
            return
        else:
            return
        self.changed(row.section, row.key)

    def clear_binding(self, row):
        if row.kind in ("key", "pad"):
            self.settings[row.section][row.key] = None
            self.changed(row.section, row.key)

    def bind(self, value):
        kind, action = self.capture
        section = "keys" if kind == "key" else "pad"
        self.settings[section][action] = value
        self.capture = None
        self.changed(section, action)

    # ---- input ---------------------------------------------------------------

    def handle_key(self, ev):
        self.device = "keyboard"
        if self.capture:
            if ev.key == pygame.K_ESCAPE:
                self.capture = None
            elif self.capture[0] == "key":
                self.bind(ev.scancode)
            return
        keys = self.settings["keys"]
        if TABS[self.tab] == "Flights" and ev.key == pygame.K_DELETE:
            if flight := self.selected_flight():
                self.delete_flight(flight)
            return
        self.pending_delete = None  # any other key cancels a delete
        if self.graph:  # back to the list (Tab still changes page)
            if ev.key == pygame.K_TAB:
                self.switch_tab(-1 if ev.mod & pygame.KMOD_SHIFT else 1)
            elif ev.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE, pygame.K_RETURN, pygame.K_SPACE):
                self.graph = None
            return
        rows = self.rows()
        row = rows[self.sel] if self.sel < len(rows) else None
        k = ev.key
        if ev.scancode == keys["autopilot"]:
            self.app.toggle_autopilot()
        elif k == pygame.K_ESCAPE or ev.scancode in (keys["help"], keys["settings"]):
            self.close()
        elif k == pygame.K_TAB:
            self.switch_tab(-1 if ev.mod & pygame.KMOD_SHIFT else 1)
        elif k in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            self.switch_tab(-1 if k == pygame.K_PAGEUP else 1)
        elif k in (pygame.K_UP, pygame.K_DOWN):
            self.move(-1 if k == pygame.K_UP else 1)
        elif row and k in (pygame.K_LEFT, pygame.K_RIGHT):
            if row.kind in ("toggle", "choice", "number"):
                self.activate(row, -1 if k == pygame.K_LEFT else 1)
        elif row and k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self.activate(row)
        elif row and k == pygame.K_DELETE:
            self.clear_binding(row)

    def handle_pad(self, b):
        self.device = "gamepad"
        if self.capture:
            if self.capture[0] == "pad":
                self.bind(b)
            return
        if TABS[self.tab] == "Flights" and b == "square":
            if flight := self.selected_flight():
                self.delete_flight(flight)
            return
        self.pending_delete = None  # any other button cancels a delete
        if self.graph:
            if b in ("l1", "r1"):
                self.switch_tab(-1 if b == "l1" else 1)
            elif b in ("circle", "cross"):
                self.graph = None
            return
        rows = self.rows()
        row = rows[self.sel] if self.sel < len(rows) else None
        if b == self.settings["pad"]["autopilot"] and b not in ("up", "down", "left", "right", "cross"):
            self.app.toggle_autopilot()
        elif b in ("circle",) or b == self.settings["pad"]["menu"]:
            self.close()
        elif b in ("l1", "r1"):
            self.switch_tab(-1 if b == "l1" else 1)
        elif b in ("up", "down"):
            self.move(-1 if b == "up" else 1)
        elif row and b in ("left", "right") and row.kind in ("toggle", "choice", "number"):
            self.activate(row, -1 if b == "left" else 1)
        elif row and b == "cross":
            self.activate(row)
        elif row and b == "square":
            self.clear_binding(row)

    def handle_mouse(self, ev):
        self.device = "mouse"
        if ev.type == pygame.MOUSEWHEEL:
            self.move(-ev.y)
            return
        if ev.type != pygame.MOUSEBUTTONDOWN or ev.button not in (1, 3):
            return
        self.capture = None
        if self.box and not self.box.collidepoint(ev.pos) or self.close_rect and self.close_rect.collidepoint(ev.pos):
            return self.close()  # clicked (or tapped) outside the window, or its X
        if self.graph and not any(r.collidepoint(ev.pos) for r in self.tab_rects):
            self.graph = None  # a click goes back to the list
            return
        for i, rect in enumerate(self.tab_rects):
            if rect.collidepoint(ev.pos):
                self.switch_tab(i - self.tab)
                return
        rows = self.rows()
        for rect, i, value_rect in self.row_rects:
            if rect.collidepoint(ev.pos) and rows[i].selectable:
                self.sel = i
                back = ev.button == 3 or (value_rect and ev.pos[0] < value_rect.centerx
                                          and rows[i].kind in ("choice", "number"))
                self.activate(rows[i], -1 if back else 1)
                return

    def switch_tab(self, delta):
        self.graph = None
        self.tab = (self.tab + delta) % len(TABS)
        self.sel = self.scroll = 0
        self._fix_selection(1)

    def move(self, delta):
        rows = self.rows()
        if not any(r.selectable for r in rows):
            self.scroll = max(0, self.scroll + delta)
            return
        self.sel = (self.sel + delta) % len(rows)
        self._fix_selection(delta)

    def _fix_selection(self, delta):
        rows = self.rows()
        if not any(r.selectable for r in rows):
            return
        while not rows[self.sel].selectable:
            self.sel = (self.sel + (1 if delta >= 0 else -1)) % len(rows)

    # ---- drawing -------------------------------------------------------------

    def value_text(self, row):
        s = self.settings
        if row.kind == "key":
            sc = s["keys"][row.key]
            dup = sc is not None and list(s["keys"].values()).count(sc) > 1
            return key_label(sc), RED if dup else YELLOW
        if row.kind == "pad":
            b = s["pad"][row.key]
            singles = [v for a, v in s["pad"].items() if not a.startswith("emergency")]
            dup = b is not None and not row.key.startswith("emergency") and singles.count(b) > 1
            return pad_label(b), RED if dup else YELLOW
        if row.kind == "toggle":
            on = s[row.section][row.key]
            return (t("menu.toggle_on") if on else t("menu.toggle_off")), GREEN if on else DIM
        if row.kind == "choice":
            cur = s[row.section][row.key]
            label = t(next((name for v, name in row.options if v == cur), str(cur)))
            if row.key in STREAM_KEYS and self.app.tello.stream_settings_ok is False:
                return f"<  {label}  >  {t("menu.not_supported")}", DIM
            return f"<  {label}  >", YELLOW
        if row.kind == "number":
            v = s[row.section][row.key]
            text = t("menu.pause_off") if row.key == "takeoff_pause" and v == 0 else row.fmt.format(v)
            return f"<  {text}  >", YELLOW
        return "", YELLOW

    def draw(self):
        app, screen = self.app, self.app.screen
        sw, sh = screen.get_size()
        box = pygame.Rect(0, 0, min(880, sw - 24), sh - 24)
        box.center = (sw // 2, sh // 2)
        self.box = box
        app.panel(box, 228)
        pygame.draw.rect(screen, (70, 80, 100), box, 1)

        # tabs
        self.tab_rects = []
        x = box.left + 16
        for i, name in enumerate(TABS):
            name = t(TAB_LABELS[name])
            img = app.font_small.render(name, True, (255, 255, 255))
            rect = pygame.Rect(x, box.top + 12, img.get_width() + 20, 28)
            if i == self.tab:
                pygame.draw.rect(screen, (50, 75, 120), rect, border_radius=6)
            app.text(name, rect.center, (255, 255, 255) if i == self.tab else DIM, app.font_small, "center")
            self.tab_rects.append(rect)
            x = rect.right + 6
        # close button, drawn as an X (phone fonts may not have the character)
        self.close_rect = pygame.Rect(box.right - 44, box.top + 12, 30, 28)
        inner = self.close_rect.inflate(-14, -12)
        for a, b in ((inner.topleft, inner.bottomright), (inner.bottomleft, inner.topright)):
            pygame.draw.line(screen, (200, 205, 215), a, b, 3)
        version = app.font_small.render(f"Tello Revived v{VERSION}", True, DIM)
        if x + version.get_width() + 16 < self.close_rect.left:  # skip on narrow windows
            app.text(f"Tello Revived v{VERSION}", (self.close_rect.left - 12, box.top + 26), DIM, app.font_small,
                     "midright")
        pygame.draw.line(screen, (70, 80, 100), (box.left, box.top + 50), (box.right, box.top + 50))

        if self.graph:
            self.draw_graph(pygame.Rect(box.left + 20, box.top + 62, box.width - 40, box.height - 62 - 48))
            pygame.draw.line(screen, (70, 80, 100), (box.left, box.bottom - 36), (box.right, box.bottom - 36))
            app.text(self.footer(), (box.centerx, box.bottom - 27), DIM, app.font_small, "midtop")
            return

        top, bottom = box.top + 62, box.bottom - 44 - HINT_H
        rows = self.rows()
        visible = max(1, (bottom - top) // ROW_H)
        if len(rows) + (TABS[self.tab] == "Help") > visible:
            visible -= 1  # leave room for the "more" line
        if any(r.selectable for r in rows):
            self.scroll = min(max(self.scroll, self.sel - visible + 1), self.sel)
        self.scroll = max(0, min(self.scroll, max(0, len(rows) - visible + (1 if TABS[self.tab] == "Help" else 0))))
        self.row_rects = []
        y = top
        if TABS[self.tab] == "Help":
            heads = [(20, N_("menu.column_control")), (330, N_("menu.column_gamepad"))] if ANDROID else                 [(20, N_("menu.column_control")), (330, N_("menu.column_keyboard")), (560, N_("menu.column_gamepad"))]
            for x_off, head in heads:
                app.text(t(head), (box.left + x_off, y), ACCENT, app.font_small)
            y += ROW_H
            visible -= 1
        for i in range(self.scroll, min(len(rows), self.scroll + visible)):
            row = rows[i]
            rect = pygame.Rect(box.left + 8, y, box.width - 16, ROW_H - 2)
            value_rect = None
            if row.kind == "help":
                what, kb, pad = row.label
                app.text(t(what), (box.left + 20, y + 5), font=app.font_small)
                if ANDROID:  # no keyboard column
                    app.text(pad, (box.left + 330, y + 5), YELLOW, app.font_small)
                else:
                    app.text(kb, (box.left + 330, y + 5), YELLOW, app.font_small)
                    app.text(pad, (box.left + 560, y + 5), YELLOW, app.font_small)
            elif row.kind == "info":
                app.text(t(row.label), (box.left + 20, y + 5), DIM, app.font_small)
            elif row.kind == "text":
                app.text(t(row.label), (box.left + 20, y + 3), font=app.font)
            else:
                if i == self.sel:
                    pygame.draw.rect(screen, (45, 65, 105), rect, border_radius=5)
                color = ACCENT if row.kind == "button" else (235, 235, 235)
                app.text(t(row.label), (box.left + 20, y + 5), color, app.font_small)
                value, vcolor = self.value_text(row)
                if self.capture and i == self.sel:
                    blink = int(time.monotonic() * 3) % 2 == 0
                    value = (t("menu.press_a_key") if self.capture[0] == "key" else t("menu.press_a_pad_button")) if blink else ""
                    vcolor = (255, 255, 255)
                if value:
                    value_rect = app.text(value, (box.right - 24, y + 5), vcolor, app.font_small, "topright")
            self.row_rects.append((rect, i, value_rect))
            y += ROW_H
        if self.scroll + visible < len(rows):
            app.text(f"v  {t("menu.more_below")}  v", (box.centerx, y + 5), DIM, app.font_small, "midtop")
        elif self.scroll > 0:
            app.text(f"^  {t("menu.more_above")}  ^", (box.centerx, y + 5), DIM, app.font_small, "midtop")

        row = rows[self.sel] if self.sel < len(rows) and rows[self.sel].selectable else None
        if row and row.hint and not self.capture:
            app.text(t(row.hint), (box.left + 20, box.bottom - 36 - HINT_H + 4), ACCENT, app.font_small)
        pygame.draw.line(screen, (70, 80, 100), (box.left, box.bottom - 36), (box.right, box.bottom - 36))
        app.text(self.footer(), (box.centerx, box.bottom - 27), DIM, app.font_small, "midtop")

    def draw_graph(self, area):
        """Height, battery and speed over one flight, as three stacked line charts."""
        app, f = self.app, self.graph
        app.screen.fill((16, 18, 24), area.inflate(12, 8))  # solid: nothing behind shows through the charts
        minutes, seconds = divmod(int(f.duration), 60)
        app.text(t("menu.flight_of_date_time_battery_start_end", date=f"{f.started:%Y-%m-%d %H:%M}",
                   time=f"{minutes}:{seconds:02d}", start=f.battery_start, end=f.battery_end),
                 (area.left, area.top), font=app.font)
        dist, dist_unit = app.distance_units()
        speed, speed_unit = app.speed_units()
        charts = [(t("menu.chart_height", unit=dist_unit), [h / 100 * dist for h in f.heights], ACCENT),
                  (t("menu.chart_battery"), f.batteries, GREEN),
                  (t("menu.chart_speed", unit=speed_unit), [v / 10 * speed for v in f.speeds], YELLOW)]
        top, gap = area.top + 34, 14
        height = (area.bottom - top - gap * (len(charts) - 1)) // len(charts)
        for i, (title, values, colour) in enumerate(charts):
            chart = pygame.Rect(area.left + 60, top + i * (height + gap), area.width - 60, height)
            self.draw_chart(chart, title, f.times, values, colour, last=i == len(charts) - 1)

    def draw_chart(self, rect, title, times, values, colour, last):
        app, screen = self.app, self.app.screen
        pygame.draw.rect(screen, (40, 46, 60), rect, 1)
        app.text(title, (rect.left + 6, rect.top + 4), DIM, app.font_small)
        if len(values) < 2 or times[-1] <= times[0]:
            return
        low, high = min(values), max(values)
        if high - low < 1e-6:
            low, high = low - 1, high + 1
        span = times[-1] - times[0]
        inner = rect.inflate(-8, -24).move(0, 8)
        points = [(inner.left + (t - times[0]) / span * inner.width,
                   inner.bottom - (v - low) / (high - low) * inner.height) for t, v in zip(times, values)]
        pygame.draw.lines(screen, colour, False, points, 2)
        app.text(f"{high:.1f}", (rect.left - 6, inner.top), DIM, app.font_small, "topright")
        app.text(f"{low:.1f}", (rect.left - 6, inner.bottom), DIM, app.font_small, "bottomright")
        if last:  # time axis under the bottom chart
            app.text("0:00", (rect.left, rect.bottom + 2), DIM, app.font_small, "topleft")
            m, s = divmod(int(span), 60)
            app.text(f"{m}:{s:02d}", (rect.right, rect.bottom + 2), DIM, app.font_small, "topright")

    def footer(self):
        if self.graph:
            if self.pending_delete == self.graph.path:
                key = pad_label("square") if self.device == "gamepad" else "Del"
                return t("menu.press_key_again_to_delete_this_flight", key=key)
            pages = f"{pad_label('l1')} / {pad_label('r1')}"
            return {"gamepad": t("menu.back_back_to_the_list_delete_delete", back=pad_label("circle"),
                                 delete=pad_label("square"), pages=pages),
                    "mouse": t("menu.click_back_to_the_list")}.get(self.device,
                                                               t("menu.esc_back_to_the_list_del_delete_tab_page"))
        if self.capture:
            return t("menu.esc_cancel") if self.capture[0] == "pad" else t("menu.press_the_new_key_esc_cancel")
        if self.device == "gamepad":
            return t("menu.d_pad_move_change_edit_edit_clear_clear",
                     edit=pad_label("cross"), clear=pad_label("square"), close=pad_label("circle"),
                     pages=f"{pad_label('l1')} / {pad_label('r1')}")
        if self.device == "mouse":
            if ANDROID:
                return t("menu.tap_change_left_half_goes_back_tap")
            return t("menu.click_change_left_half_right_click_goes")
        return t("menu.up_down_move_left_right_change_enter")
