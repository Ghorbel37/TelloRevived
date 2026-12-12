"""The app: ties the drone, video, gamepad, HUD and settings screen together and runs the loop.

App is built from parts, one file each, that all read and change the same state (set up in __init__):

    controls.py    buttons, keys and sticks -> actions and rc commands
    flight.py      take off, land, flips, emergency stop, auto-land
    missions.py    the autopilot's routes
    camera.py      photos, recordings, the media folder
    connection.py  the drone's Wi-Fi and the firewall prompt
    updates.py     checking for a newer release
    hud.py         everything drawn during flight
"""

import threading
import time

import pygame

from tello_revived.telemetry.battery import FlightTime
from tello_revived.core.camera import CameraActions
from tello_revived.core.connection import ConnectionHelp
from tello_revived.input.controls import RC_HZ, Controls
from tello_revived.drone.link import Tello
from tello_revived.telemetry.flight_log import FlightLog
from tello_revived.telemetry.flight_history import Flights
from tello_revived.core.flight import FlightActions
from tello_revived.input.gamepad import Gamepad
from tello_revived.ui.hud.hud import MONO, UNITS, HudDrawing
from tello_revived.i18n import t
from tello_revived.input.labels import set_pad_style
from tello_revived.ui.menu.menu import Menu
from tello_revived.core.missions import MissionActions
from tello_revived.system.sounds import Sounds
from tello_revived.ui.touch import TouchControls
from tello_revived import i18n
from tello_revived.system import desktop_entry as desktop
from tello_revived.config.paths import ANDROID, ICON_PATH
from tello_revived.config.settings import Settings
from tello_revived.core.updates import UpdateChecks
from tello_revived.video.stream import Video
from tello_revived.video.process import ProcessVideo


class App(Controls, FlightActions, MissionActions, CameraActions, ConnectionHelp, UpdateChecks, HudDrawing):
    """The running app. Its parts are listed at the top of this file."""

    def __init__(self):
        # the window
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
        self.minimized = False  # nothing is drawn while the window is minimised

        # settings, the drone, its video, the gamepad and the menu
        self.settings = Settings()
        i18n.set_language(self.settings["app"]["language"])
        self.tello = Tello(self.settings)
        # a phone decodes in a process of its own, so drawing can't hold the video up (video_process.py)
        self.video = (ProcessVideo if ANDROID else Video)(self.tello.log)
        self.pad = Gamepad()
        set_pad_style(self.settings["hud"]["button_names"], self.pad.name)
        self.speed_idx = 1
        self.menu = Menu(self)

        # flying (controls.py, flight.py, missions.py)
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

        # flight records, camera, alerts
        self.flight_log = FlightLog()
        self.flights = Flights()  # past flights, for the Flights page
        self.flight_time = FlightTime()
        self.camera_down = False  # EDU / RoboMaster TT: streaming the downward camera
        self.app_delay = None  # seconds from a video packet arriving to its frame on screen
        self.sounds = Sounds()
        self.sounds.enable(self.settings["hud"]["sound_alerts"])
        self.low_battery_warned = False

        # getting connected (connection.py)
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
        self.start_wifi_watch()

        # updates (updates.py)
        self.new_release = None  # (tag, url) of a newer release, once found
        self.update_state = t("app.not_checked")
        self.checking_updates = False
        self.ask_about_updates = self.settings["app"]["check_updates"] is None  # first run: ask
        self.update_buttons = {}  # "yes"/"no" -> where the question's buttons are drawn
        if self.settings["app"]["check_updates"]:
            self.check_for_updates()

        # input and drawing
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

    # ---- display and settings ----------------------------------------------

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

    def on_setting_changed(self, section, key):
        if section == "app" and key == "language":
            i18n.set_language(self.settings["app"]["language"])
        if section == "hud":
            set_pad_style(self.settings["hud"]["button_names"], self.pad.name)
            self.sounds.enable(self.settings["hud"]["sound_alerts"])
        stream_keys = (None, "resolution", "stream_fps", "bitrate")
        if (section == "drone" or section == "power" and key in stream_keys) and self.tello.session:
            threading.Thread(target=self.tello.apply_stream_settings, daemon=True).start()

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

    def toggle_fullscreen(self):
        if ANDROID:
            return  # always the whole screen
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            self.windowed_size = self.screen.get_size()
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            self.screen = pygame.display.set_mode(self.windowed_size, pygame.RESIZABLE)

    # ---- main loop ---------------------------------------------------------

    def run(self):
        clock = pygame.time.Clock()
        running = True
        self.minimized = False
        while running:
            for ev in pygame.event.get():
                result = self.handle_event(ev)
                if result is not None:
                    running = result
            if not self.update(draw=not self.minimized):  # nothing to see when minimised: save power
                running = False
            clock.tick(RC_HZ if self.minimized else self.app_fps())
        self.shutdown()

    def handle_event(self, ev):
        """One pygame event. Returns False to quit, True to keep running, None when it doesn't decide."""
        if ev.type == pygame.QUIT:
            return self.request_quit()
        if ev.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
            self.pad.rescan()
            set_pad_style(self.settings["hud"]["button_names"], self.pad.name)  # Xbox or PlayStation names
            self.tello.log(t("app.gamepad_name", name=self.pad.name) if self.pad.name else t("app.gamepad_disconnected"))
        elif ev.type == pygame.KEYDOWN:
            self.held_scans.add(ev.scancode)
            return self.on_key(ev)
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
                self.on_click(ev)
        elif ev.type == pygame.WINDOWMINIMIZED:
            self.minimized = True
        elif ev.type in (pygame.WINDOWRESTORED, pygame.WINDOWMAXIMIZED, pygame.WINDOWSHOWN):
            self.minimized = False
        else:
            button = self.pad.handle(ev)
            if button:
                self.on_pad_button(button)
        return None

    def on_click(self, ev):
        """A mouse click on the flight screen (the menu handles its own)."""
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
            if ANDROID:
                self.log_draw_time(start)
        return True

    def log_draw_time(self, start):
        """Android: drawing time in the phone's log every 5 seconds, next to the video's (video.py)."""
        now = time.monotonic()
        self.draw_stats[0] += 1
        self.draw_stats[1] += now - start
        if now - self.draw_stats[2] > 5:
            frames, spent, since = self.draw_stats
            print(f"draw: {frames / (now - since):.0f} fps, {spent / frames * 1000:.1f} ms a frame")
            self.draw_stats = [0, 0.0, now]

    def shutdown(self):
        self.flight_log.close()
        if self.tello.flying:  # forced quit mid-flight: last-ditch land
            for _ in range(3):
                self.tello.send("land")
                time.sleep(0.1)
        self.video.close()
        self.tello.close()
        pygame.quit()


