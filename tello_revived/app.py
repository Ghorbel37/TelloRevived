"""The app: ties the drone, video, gamepad, HUD and settings screen together and runs the loop."""

import datetime
import threading
import time
from pathlib import Path

import pygame

from tello_revived.battery import FlightTime
from tello_revived.drone import Tello
from tello_revived.flightlog import FlightLog
from tello_revived.flights import Flights
from tello_revived.flight import FlightActions
from tello_revived.gamepad import Gamepad, shape
from tello_revived.hud import MONO, UNITS, HudDrawing, rgb_surface
from tello_revived.i18n import t
from tello_revived.labels import key_label, set_pad_style
from tello_revived.menu import TABS, Menu
from tello_revived.missions import MissionActions
from tello_revived.sounds import Sounds
from tello_revived.touch import TouchControls
from tello_revived import VERSION, desktop, firewall, folder_picker, i18n, updates, wifi
from tello_revived.paths import ANDROID, ICON_PATH, MEDIA_DIR
from tello_revived.settings import SPEED_LABELS, SPEED_NAMES, Settings
from tello_revived.video import Video
from tello_revived.video_process import ProcessVideo

RC_HZ = 20
REJOIN_WITHIN = 120.0  # seconds after losing the drone during which its Wi-Fi is rejoined automatically
WIFI_SCAN_EVERY = 5.0  # seconds between looks for the drone's network, while it isn't connected

FLIP_DIRS = {"up": "f", "down": "b", "left": "l", "right": "r"}
MOVE_FLIPS = {"forward": "f", "back": "b", "left": "l", "right": "r"}


class App(FlightActions, MissionActions, HudDrawing):
    """The running app. Flying actions live in flight.py and drawing in hud.py; both are mixed in here."""

    def __init__(self):
        pygame.display.set_caption("Tello Revived")
        try:
            pygame.display.set_icon(pygame.image.load(str(ICON_PATH)))
        except (pygame.error, FileNotFoundError):
            pass
        self.windowed_size = (960, 720)
        if ANDROID:
            self.screen = self.phone_window()
        else:
            self.screen = pygame.display.set_mode(self.windowed_size, pygame.RESIZABLE)
        self.fullscreen = ANDROID
        self.settings = Settings()
        i18n.set_language(self.settings["app"]["language"])
        self.tello = Tello(self.settings)
        # a phone decodes in a process of its own, so drawing can't hold the video up (video_process.py)
        self.video = (ProcessVideo if ANDROID else Video)(self.tello.log)
        self.pad = Gamepad()
        set_pad_style(self.settings["hud"]["button_names"], self.pad.name)
        self.speed_idx = 1
        self.menu = Menu(self)
        self.sticks = (0.0, 0.0, 0.0, 0.0)  # roll, pitch, throttle, yaw (-1..1, after scaling)
        self.last_rc = 0.0
        self.landing = False
        self.land_kick = 0.0
        self.land_fails = 0
        self.land_failed = False
        self.auto_landed = False
        self.takeoff_until = 0.0
        self.flip_until = 0.0
        self.throw_until = 0.0  # waiting to be thrown until then
        self.mission_stopped = False
        self.quit_after_land = False
        self.held_scans = set()
        self.taking_off = False  # takeoff sent, no answer yet
        self.flight_log = FlightLog()
        self.flights = Flights()  # past flights, for the Flights page
        self.flight_time = FlightTime()
        self.camera_down = False  # EDU / RoboMaster TT: streaming the downward camera
        self.app_delay = None  # seconds from a video packet arriving to its frame on screen
        self.sounds = Sounds()
        self.sounds.enable(self.settings["hud"]["sound_alerts"])
        self.low_battery_warned = False
        self.firewall_alerted = False
        self.firewall_button = None  # where the HUD drew "Allow it now", for mouse clicks
        self.firewall_status = None  # what happened after pressing it
        self.firewall_asking = False
        self.drone_networks = []  # TELLO-... networks in range, while the drone isn't connected
        self.current_wifi = None  # the network this computer is on
        self.wifi_button = None
        self.wifi_status = None
        self.wifi_connecting = False
        self.drone_wifi = None  # the network the drone answered on, to rejoin if the computer drops it
        self.drone_seen = 0.0  # when the drone was last connected
        self.lost_while_flying = False  # whether it was in the air the last time it answered
        self.last_rejoin = 0.0
        if wifi.available():
            threading.Thread(target=self._watch_wifi, daemon=True).start()
        self.new_release = None  # (tag, url) of a newer release, once found
        self.update_state = t("app.not_checked")
        self.checking_updates = False
        self.ask_about_updates = self.settings["app"]["check_updates"] is None  # first run: ask
        self.update_buttons = {}  # "yes"/"no" -> where the question's buttons are drawn
        if self.settings["app"]["check_updates"]:
            self.check_for_updates()
        self.last_input = "touch" if ANDROID else "pad"  # which device the button guide shows
        self.touch = TouchControls(self)
        self.draw_stats = [0, 0.0, time.monotonic()]  # frames, seconds drawing, since (Android log)
        self.frame_surface = None  # the video frame on screen (already scaled to the window)
        self.shown_frame_id = -1
        self.font = pygame.font.SysFont(MONO, 18, bold=True)
        self.font_big = pygame.font.SysFont(MONO, 30, bold=True)
        self.font_small = pygame.font.SysFont(MONO, 15)
        self.font_tiny = pygame.font.SysFont(MONO, 12)
        self.media_dir().mkdir(parents=True, exist_ok=True)

    # ---- camera and display ------------------------------------------------

    def app_fps(self):
        """Frames a second to draw. A phone draws at most 30, like the drone's video: drawing faster
        (14 ms a frame on a Pixel 8 Pro) left the video thread too little time, and the video lagged."""
        fps = self.settings["power"]["app_fps"]
        return min(fps, 30) if ANDROID else fps

    @staticmethod
    def phone_window(current=None):
        """Android: the whole screen, in landscape, drawn at half its resolution and scaled up, so the
        HUD (laid out for a computer screen) is readable on a phone. Keeps current if it fits."""
        w, h = pygame.display.get_desktop_sizes()[0]
        size = (max(w, h) // 2, min(w, h) // 2)
        if current and current.get_size() == size:
            return current
        return pygame.display.set_mode(size, pygame.FULLSCREEN | pygame.SCALED)

    def cycle_speed(self, idx=None):
        self.speed_idx = (self.speed_idx + 1) % len(SPEED_NAMES) if idx is None else idx
        self.tello.log(t("common.speed_value", speed=t(SPEED_LABELS[self.speed_idx]).upper()))

    def toggle_help(self):
        self.menu.toggle("Help")

    def toggle_settings(self):
        self.menu.toggle("Keyboard")

    def toggle_autopilot(self):
        """The Autopilot page (ready-made and your own routes): opens it, or closes it if it's showing."""
        if self.menu.is_open and self.menu.tab == TABS.index("Autopilot") and not self.menu.graph:
            self.menu.close()
        elif self.menu.is_open:
            self.menu.switch_tab(TABS.index("Autopilot") - self.menu.tab)
        else:
            self.menu.open("Autopilot")

    def on_setting_changed(self, section, key):
        if section == "app" and key == "language":
            i18n.set_language(self.settings["app"]["language"])
        if section == "hud":
            set_pad_style(self.settings["hud"]["button_names"], self.pad.name)
            self.sounds.enable(self.settings["hud"]["sound_alerts"])
        stream_keys = (None, "resolution", "stream_fps", "bitrate")
        if (section == "drone" or section == "power" and key in stream_keys) and self.tello.session:
            threading.Thread(target=self.tello.apply_stream_settings, daemon=True).start()

    def camera_live(self):
        """True while the stream is wanted and frames are actually arriving."""
        return self.tello.want_video() and self.video.frame_age() < 1.5

    def camera_off_reason(self):
        mode = self.settings["power"]["video"]
        if mode == "off":
            return t("app.camera_is_off_settings_video_power")
        if not self.tello.want_video():
            return t("app.camera_starts_at_takeoff")
        return t("app.no_video_from_the_drone")

    def photo(self):
        if not self.camera_live():
            return self.tello.log(t("app.no_photo_reason", reason=self.camera_off_reason()))
        folder = self.media_dir()
        path = folder / f"photo_{stamp()}.png"
        n = 2
        while path.exists():  # several photos in the same second
            path = folder / f"photo_{stamp()}_{n}.png"
            n += 1
        size, pitch, rgb = self.video.snapshot()  # full size, not the window-sized picture
        pygame.image.save(rgb_surface(size, pitch, rgb), str(path))
        self.tello.log(t("common.saved_file", file=path.name))

    def toggle_record(self):
        if self.video.recording:
            self.video.stop_recording()
            self.tello.log(t("app.recording_stopped_saving"))
        elif not self.camera_live():
            self.tello.log(t("app.not_recording_reason", reason=self.camera_off_reason()))
        else:
            self.video.start_recording(self.media_dir() / f"video_{stamp()}.h264")
            self.tello.log(t("app.recording"))

    def media_dir(self):
        """Where photos and recordings go: the folder chosen in settings, or the default one."""
        chosen = self.settings["files"]["media_dir"]
        return Path(chosen) if chosen else MEDIA_DIR

    def choose_media_dir(self):
        """Ask for a new photos and videos folder with the system's folder dialog."""
        if not folder_picker.available():
            return self.tello.log(t("app.no_folder_dialog_on_this_system_set"))
        if self.fullscreen:
            self.toggle_fullscreen()  # the dialog would open behind a fullscreen window
        # in a thread, so the drone keeps getting stick commands while the dialog is open
        threading.Thread(target=self._pick_media_dir, daemon=True).start()

    def _pick_media_dir(self):
        chosen = folder_picker.pick_folder(t("app.folder_for_tello_revived_photos_and"), self.media_dir())
        if chosen:
            self.set_media_dir(chosen)

    def set_media_dir(self, folder):
        """Use folder for photos and recordings ("" = the default), if it can be written to."""
        path = Path(folder) if folder else MEDIA_DIR
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".tello_revived_write_test"
            probe.write_bytes(b"")
            probe.unlink()
        except OSError as e:
            return self.tello.log(t("app.cant_save_to_folder_error", folder=path, error=e.strerror or e))
        self.settings["files"]["media_dir"] = str(path) if folder else ""
        self.settings.save()
        self.tello.log(t("app.photos_and_videos_now_go_to_folder", folder=path))

    def switch_camera(self):
        """Tello EDU / RoboMaster TT: switch the video between the front and the downward camera."""
        if self.settings["drone"]["model"] not in ("edu", "tt"):
            return self.tello.log(t("app.only_the_tello_edu_and_robomaster_tt"))
        if not self.tello.connected:
            return self.tello.log(t("common.not_connected"))
        threading.Thread(target=self._switch_camera, args=(not self.camera_down,), daemon=True).start()

    def _switch_camera(self, down):
        # "downvision" isn't in the official SDK guides, but the EDU (recent firmware) and the TT accept it
        reply = self.tello.query(f"downvision {int(down)}", 2.0)
        if reply == "ok":
            self.camera_down = down
            self.tello.log(t("app.camera_down") if down else t("app.camera_front"))
        else:
            self.tello.log(t("app.the_drone_didnt_switch_cameras_reply_its", reply=reply or t("common.no_reply")))

    def distance_units(self):
        """(factor from metres, name) for heights, from HUD > Units."""
        return UNITS[self.settings["hud"]["units"]][0:2]

    def speed_units(self):
        """(factor from m/s, name) for speeds, from HUD > Units."""
        return UNITS[self.settings["hud"]["units"]][2:4]

    def alert(self, name):
        """warning / alarm / error: a tone and a vibration, for whichever is switched on."""
        self.sounds.play(name)
        if self.settings["hud"]["vibration_alerts"]:
            self.pad.rumble(name)

    def toggle_menu_entry(self):
        """Linux: add Tello Revived to the applications menu, or remove it if it's there."""
        if desktop.installed():
            desktop.remove()
            self.tello.log(t("app.removed_from_the_applications_menu"))
        elif problem := desktop.add():
            self.tello.log(t("app.couldnt_add_to_the_applications_menu", problem=problem))
        else:
            self.tello.log(t("app.added_to_the_applications_menu"))

    def check_for_updates(self):
        """Ask GitHub for the latest release, in the background (at start, or from About)."""
        if self.checking_updates:
            return
        self.checking_updates = True
        self.update_state = t("app.checking_for_updates")
        threading.Thread(target=self._check_updates, daemon=True).start()

    def _check_updates(self):
        latest = updates.latest_release()
        self.checking_updates = False
        if not latest:
            self.update_state = t("app.couldnt_check_for_updates_offline")
        elif updates.is_newer(latest[0]):
            self.new_release = latest
            self.update_state = t("app.version_is_available", version=latest[0])
            if not self.tello.flying:  # never a message while flying; About shows it anyway
                self.tello.log(t("app.tello_revived_version_is_available_see", version=latest[0]))
        else:
            self.update_state = t("app.up_to_date_v_version", version=VERSION)

    def update_question_open(self):
        """The first-run question is on screen. Never while flying, so it can't lock the controls in the air."""
        return self.ask_about_updates and not self.tello.flying

    def answer_update_question(self, yes):
        """The first-run question: check for updates when the app opens?"""
        self.ask_about_updates = False
        self.settings["app"]["check_updates"] = yes
        self.settings.save()
        if yes:
            self.check_for_updates()

    def _watch_wifi(self):
        """While the drone isn't connected, look for its network (TELLO-...) every few seconds."""
        while self.tello.running:
            if self.tello.connected or self.tello.blocked:
                self.drone_networks = []
                if self.tello.connected:
                    if not self.drone_wifi and wifi.DRONE_NETWORK.match(current := wifi.current_network() or ""):
                        self.drone_wifi = current
            else:
                self.current_wifi = wifi.current_network()
                seen = wifi.drone_networks()
                self.drone_networks = [n for n in seen if n != self.current_wifi]
                self._rejoin(seen)
            time.sleep(WIFI_SCAN_EVERY)

    def _rejoin(self, seen):
        """The drone was lost mid-flight and the computer moved to another network: go back to the drone's.

        Only if it was flying when it went quiet, and only shortly after: switching networks on the
        ground, or after landing, is left alone.
        """
        now = time.monotonic()
        lost_recently = self.drone_seen and now - self.drone_seen < REJOIN_WITHIN
        if (self.settings["flight"]["rejoin_wifi"] and self.lost_while_flying and lost_recently
                and self.drone_wifi in seen
                and self.current_wifi != self.drone_wifi and now - self.last_rejoin > 10):
            self.last_rejoin = now
            self.tello.log(t("app.wi_fi_moved_away_from_network_rejoining", network=self.drone_wifi))
            self._connect_wifi(self.drone_wifi)

    def connect_wifi(self):
        """Join the first drone network found (the system's tools do it; takes a few seconds)."""
        if not self.drone_networks or self.wifi_connecting:
            return
        ssid = self.drone_networks[0]
        self.wifi_connecting = True
        self.wifi_status = t("app.connecting_to_network", network=ssid)
        threading.Thread(target=self._connect_wifi, args=(ssid,), daemon=True).start()

    def _connect_wifi(self, ssid):
        problem = wifi.connect(ssid)
        self.wifi_connecting = False
        if problem:
            self.wifi_status = t("app.couldnt_connect_to_network_problem", network=ssid, problem=problem)
        else:
            self.wifi_status = None
            self.current_wifi = ssid
            self.drone_networks = []
            self.tello.log(t("app.connected_to_network", network=ssid))

    def allow_firewall(self):
        """Ask the system (with its admin prompt) to let the drone's telemetry and video in."""
        if not firewall.can_allow():
            return self.tello.log(t("app.cant_change_the_firewall_from_here_see"))
        if self.firewall_asking:
            return
        if self.fullscreen:
            self.toggle_fullscreen()  # the prompt would open behind a fullscreen window
        self.firewall_asking = True
        self.firewall_status = t("app.waiting_for_your_answer_to_the_admin")
        threading.Thread(target=self._allow_firewall, daemon=True).start()

    def _allow_firewall(self):
        try:
            ok = firewall.allow()
        except OSError:
            ok = False
        self.firewall_asking = False
        self.firewall_status = (t("app.allowed_waiting_for_the_drones_telemetry") if ok
                                else t("app.not_changed_cancelled_or_failed_you_can"))

    def toggle_fullscreen(self):
        if ANDROID:
            return  # always the whole screen
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            self.windowed_size = self.screen.get_size()
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            self.screen = pygame.display.set_mode(self.windowed_size, pygame.RESIZABLE)

    # ---- input -------------------------------------------------------------

    def on_pad_button(self, b):
        self.last_input = "pad"
        pad = self.settings["pad"]
        emergency = {pad["emergency_1"], pad["emergency_2"]} - {None}
        if b in emergency and emergency <= self.pad.held:
            return self.emergency()
        if self.update_question_open():  # it must be answered: everything else waits
            if b in ("cross", "circle"):
                self.answer_update_question(b == "cross")
            return
        if self.menu.is_open:
            return self.menu.handle_pad(b)
        if self.tello.blocked and b == "square":  # nothing to record while blocked anyway
            return self.allow_firewall()
        if self.drone_networks and not self.tello.connected and b == "square":
            return self.connect_wifi()
        if b in FLIP_DIRS and pad["flip"] in self.pad.held:
            return self.flip(FLIP_DIRS[b])
        actions = {"takeoff": self.takeoff, "land": self.land, "speed": self.cycle_speed,
                   "photo": self.photo, "record": self.toggle_record, "menu": self.toggle_help,
                   "camera": self.switch_camera, "throw": self.throw_and_go, "autopilot": self.toggle_autopilot}
        for action, fn in actions.items():
            if pad[action] == b:
                fn()

    def on_key(self, ev):
        keys = self.settings["keys"]
        sc = ev.scancode
        self.last_input = "keys"
        if sc == keys["emergency"] and not self.menu.capture:
            self.emergency()
            return True
        if self.update_question_open():  # it must be answered: everything else waits
            if sc in (pygame.KSCAN_Y, pygame.KSCAN_N):
                self.answer_update_question(sc == pygame.KSCAN_Y)
            return True
        if self.menu.is_open:
            self.menu.handle_key(ev)
            return True
        if self.tello.blocked and sc == pygame.KSCAN_F:
            self.allow_firewall()
            return True
        if self.drone_networks and not self.tello.connected and sc == pygame.KSCAN_C:
            self.connect_wifi()
            return True
        if keys["flip"] in self.held_scans:
            for action, d in MOVE_FLIPS.items():
                if keys[action] == sc:
                    self.flip(d)
                    return True
        if sc == keys["quit"]:
            return self.request_quit()
        actions = {"takeoff": self.takeoff, "land": self.land, "speed": self.cycle_speed,
                   "speed_slow": lambda: self.cycle_speed(0), "speed_normal": lambda: self.cycle_speed(1),
                   "speed_fast": lambda: self.cycle_speed(2), "photo": self.photo,
                   "record": self.toggle_record, "help": self.toggle_help, "settings": self.toggle_settings,
                   "fullscreen": self.toggle_fullscreen, "camera": self.switch_camera, "throw": self.throw_and_go,
                   "autopilot": self.toggle_autopilot}
        for action, fn in actions.items():
            if keys[action] == sc:
                fn()
        return True

    def request_quit(self):
        """Land before quitting; a second request quits right away."""
        if self.quit_after_land or not self.tello.flying or not self.settings["flight"]["land_on_quit"]:
            return False
        self.quit_after_land = True
        self.tello.log(t("app.landing_before_quit_key_again_to_quit", key=key_label(self.settings['keys']['quit'])))
        self.land()
        return True

    def read_sticks(self):
        fl, keys, held = self.settings["flight"], self.settings["keys"], self.held_scans
        pad = self.pad.axes()
        if max(abs(v) for v in pad[:4]) > 0.5:
            self.last_input = "pad"
        # the on-screen sticks act like the gamepad's: whichever is pushed further wins
        axes = tuple(max(p, s, key=abs) for p, s in zip(pad[:4], self.touch.axes())) + pad[4:]
        lx, ly, rx, ry, l2, _ = axes if fl["move_stick"] == "left" else self._swapped(axes)
        s = lambda v: shape(v, fl["deadzone"], fl["expo"])
        roll, pitch, throttle, yaw = s(lx), -s(ly), -s(ry), s(rx)
        # the arrow keys etc. drive the menu while it's open, so only the pad flies then
        typing = self.menu.is_open or self.update_question_open()  # keys drive the menu / the question
        down = lambda action: not typing and keys[action] is not None and keys[action] in held
        if not down("flip"):
            roll += down("right") - down("left")
            pitch += down("forward") - down("back")
        throttle += down("up") - down("down")
        yaw += down("turn_right") - down("turn_left")
        pad_precision = self.settings["pad"]["precision"]
        if pad_precision == "l2":
            pad_slow = l2  # analog: the further it's pulled, the slower
        else:
            pad_slow = 1.0 if pad_precision in self.pad.held else 0.0
        precision = max(pad_slow, 1.0 if down("precision") else 0.0)
        scale = 1 - (1 - fl["precision"]) * precision
        clamp = lambda v: max(-1.0, min(1.0, v)) * scale
        self.sticks = (clamp(roll), clamp(pitch), clamp(throttle), clamp(yaw))

    @staticmethod
    def _swapped(axes):
        lx, ly, rx, ry, l2, r2 = axes
        return rx, ry, lx, ly, l2, r2

    def speed_limit(self):
        return self.settings["flight"][f"speed_{SPEED_NAMES[self.speed_idx]}"]

    def send_rc(self):
        now = time.monotonic()
        if now - self.last_rc < 1 / RC_HZ - 0.005:
            return
        self.last_rc = now
        idle = not any(self.sticks)
        pause_for_landing = self.landing and self.settings["flight"]["retry_landing"]
        if pause_for_landing and not idle:
            self.landing = False
            self.tello.log(t("app.landing_cancelled_by_stick_input"))
        if self.mission and not idle:
            self.stop_mission(t("app.reason_stick_moved"))
        if idle and self.mission_moving:
            return  # rc would cut the mission's move short
        if idle and (pause_for_landing or now < self.takeoff_until or now < self.flip_until):
            return  # don't let rc interrupt takeoff / landing / a flip
        if self.tello.connected:
            top = self.speed_limit()
            self.tello.send("rc " + " ".join(str(int(round(v * top))) for v in self.sticks))

    # ---- main loop ---------------------------------------------------------

    def run(self):
        clock = pygame.time.Clock()
        running = True
        minimized = False
        while running:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    running = self.request_quit()
                elif ev.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
                    self.pad.rescan()
                    set_pad_style(self.settings["hud"]["button_names"], self.pad.name)  # Xbox or PlayStation names
                    self.tello.log(t("app.gamepad_name", name=self.pad.name) if self.pad.name else t("app.gamepad_disconnected"))
                elif ev.type == pygame.KEYDOWN:
                    self.held_scans.add(ev.scancode)
                    running = self.on_key(ev)
                elif ev.type == pygame.KEYUP:
                    self.held_scans.discard(ev.scancode)
                elif ev.type == pygame.WINDOWFOCUSLOST:
                    self.held_scans.clear()
                elif ANDROID and ev.type == pygame.WINDOWSIZECHANGED:
                    # turned or resized: the old surface points at the old buffer, so drawing on it crashes
                    self.screen = self.phone_window(self.screen)
                elif ev.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                    self.last_input = "touch"
                    self.touch.handle(ev)
                elif ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL):
                    if self.menu.is_open:
                        self.menu.handle_mouse(ev)
                    elif ev.type == pygame.MOUSEBUTTONDOWN:
                        clicked = [a for a, r in self.update_buttons.items() if r.collidepoint(ev.pos)]
                        if self.update_question_open():
                            if clicked:
                                self.answer_update_question(clicked[0] == "yes")
                        elif ev.button == 1 and self.click_hint_bar(ev.pos):
                            pass  # a button in the guide at the bottom
                        elif self.tello.blocked and self.firewall_button and self.firewall_button.collidepoint(ev.pos):
                            self.allow_firewall()
                        elif self.wifi_button and self.wifi_button.collidepoint(ev.pos):
                            self.connect_wifi()
                elif ev.type == pygame.WINDOWMINIMIZED:
                    minimized = True
                elif ev.type in (pygame.WINDOWRESTORED, pygame.WINDOWMAXIMIZED, pygame.WINDOWSHOWN):
                    minimized = False
                else:
                    button = self.pad.handle(ev)
                    if button:
                        self.on_pad_button(button)
            if not self.update(draw=not minimized):  # nothing to see when minimised: save power
                running = False
            clock.tick(RC_HZ if minimized else self.app_fps())
        self.shutdown()

    def update(self, draw=True):
        """One frame after input: battery check, sticks, rc, drawing. False once it's time to quit."""
        if self.quit_after_land and not self.landing:
            self.quit_after_land = False
            if not self.tello.flying:
                return False
            self.tello.log(t("app.quit_cancelled_the_drone_is_still_flying"))
        self.check_battery()
        if self.tello.connected:  # for rejoining the Wi-Fi: was it in the air when it went quiet?
            self.drone_seen, self.lost_while_flying = time.monotonic(), self.tello.flying
        if self.tello.blocked != self.firewall_alerted:  # once each time it gets blocked
            self.firewall_alerted = self.tello.blocked
            if self.tello.blocked:
                self.alert("error")
        self.flight_time.update(self.tello.flying, self.tello.state.get("bat"), time.monotonic())
        self.flight_log.update(self)
        if self.video.recording and not self.tello.want_video():
            self.toggle_record()  # e.g. landed with video set to "only while flying"
        self.touch.update()
        self.read_sticks()
        self.send_rc()
        if draw:
            start = time.monotonic()
            self.draw_hud(self.draw_video())
            pygame.display.flip()
            if ANDROID:  # drawing time in the phone's log, next to the video's (video.py)
                now = time.monotonic()
                self.draw_stats[0] += 1
                self.draw_stats[1] += now - start
                if now - self.draw_stats[2] > 5:
                    frames, spent, since = self.draw_stats
                    print(f"draw: {frames / (now - since):.0f} fps, {spent / frames * 1000:.1f} ms a frame")
                    self.draw_stats = [0, 0.0, now]
        return True

    def shutdown(self):
        self.flight_log.close()
        if self.tello.flying:  # forced quit mid-flight: last-ditch land
            for _ in range(3):
                self.tello.send("land")
                time.sleep(0.1)
        self.video.close()
        self.tello.close()
        pygame.quit()


def stamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
