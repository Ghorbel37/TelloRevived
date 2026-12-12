"""The app: creates the parts, connects them, and runs the main loop.

Each part keeps its own state, and reaches the others through the App it is given:

    window       the window, its fonts and drawing on it            ui/window.py
    tello        the link to the drone                              drone/link.py
    video        its video stream                                   video/stream.py
    pad          the gamepad                                        input/gamepad.py
    alerts       tones and vibration                                core/alerts.py
    flight       take off, land, flips, emergency stop, auto-land   core/flight.py
    missions     the autopilot                                      core/missions.py
    camera       photos, recordings, the media folder               core/camera.py
    connection   the drone's Wi-Fi and the firewall prompt          core/connection.py
    updates      checking for a newer release                       core/updates.py
    controls     buttons, keys and sticks -> actions, rc commands   input/controls.py
    menu         help and settings                                  ui/menu/menu.py
    touch        on-screen sticks and buttons                       ui/touch.py
    hud          the flight screen                                  ui/hud/hud.py
"""

import threading
import time

import pygame

from tello_revived import i18n
from tello_revived.config.paths import ANDROID
from tello_revived.config.settings import Settings
from tello_revived.core.alerts import Alerts
from tello_revived.core.camera import Camera
from tello_revived.core.connection import Connection
from tello_revived.core.flight import Flight
from tello_revived.core.missions import Missions
from tello_revived.core.updates import Updates
from tello_revived.drone.link import Tello
from tello_revived.i18n import t
from tello_revived.input.controls import RC_HZ, Controls
from tello_revived.input.gamepad import Gamepad
from tello_revived.input.labels import set_pad_style
from tello_revived.telemetry.flight_log import FlightLog
from tello_revived.ui.hud.hud import Hud
from tello_revived.ui.menu.menu import Menu
from tello_revived.ui.touch import TouchControls
from tello_revived.ui.window import Window
from tello_revived.video.process import ProcessVideo
from tello_revived.video.stream import Video


class App:
    """The running app. Its parts are listed at the top of this file."""

    def __init__(self):
        self.window = Window()
        self.settings = Settings()
        i18n.set_language(self.settings["app"]["language"])

        # the drone and the gamepad
        self.tello = Tello(self.settings)
        # a phone decodes in a process of its own, so drawing can't hold the video up (video/process.py)
        self.video = (ProcessVideo if ANDROID else Video)(self.tello.log)
        self.pad = Gamepad()
        set_pad_style(self.settings["hud"]["button_names"], self.pad.name)

        # what the app does
        self.alerts = Alerts(self.settings, self.pad)
        self.flight = Flight(self)
        self.missions = Missions(self)
        self.camera = Camera(self)
        self.connection = Connection(self)
        self.updates = Updates(self)
        self.flight_log = FlightLog(self.tello, self.settings)
        self.controls = Controls(self)

        # what's on screen
        self.menu = Menu(self)
        self.touch = TouchControls(self)
        self.hud = Hud(self)
        self.draw_stats = [0, 0.0, time.monotonic()]  # frames, seconds drawing, since (Android log)

        self.connection.start()
        self.updates.start()
        self.camera.media_dir().mkdir(parents=True, exist_ok=True)

    # ---- settings and display ----------------------------------------------

    def on_setting_changed(self, section, key):
        if section == "app" and key == "language":
            i18n.set_language(self.settings["app"]["language"])
        if section == "hud":
            set_pad_style(self.settings["hud"]["button_names"], self.pad.name)
            self.alerts.apply_settings()
        stream_keys = (None, "resolution", "stream_fps", "bitrate")
        if (section == "drone" or section == "power" and key in stream_keys) and self.tello.session:
            threading.Thread(target=self.tello.apply_stream_settings, daemon=True).start()

    def leave_fullscreen(self):
        """Before a system dialog, which would open behind a fullscreen window."""
        if self.window.fullscreen:
            self.window.toggle_fullscreen()

    def fps(self):
        """Frames a second to draw. A phone draws at most 30, like the drone's video: drawing faster
        (14 ms a frame on a Pixel 8 Pro) left the video thread too little time, and the video lagged."""
        fps = self.settings["power"]["app_fps"]
        return min(fps, 30) if ANDROID else fps

    # ---- main loop ---------------------------------------------------------

    def run(self):
        clock = pygame.time.Clock()
        running = True
        self.window.minimized = False
        while running:
            for ev in pygame.event.get():
                result = self.handle_event(ev)
                if result is not None:
                    running = result
            if not self.update(draw=not self.window.minimized):  # nothing to see when minimised: save power
                running = False
            clock.tick(RC_HZ if self.window.minimized else self.fps())
        self.shutdown()

    def handle_event(self, ev):
        """One pygame event. Returns False to quit, True to keep running, None when it doesn't decide."""
        if ev.type == pygame.QUIT:
            return self.controls.request_quit()
        if ev.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
            self.pad.rescan()
            set_pad_style(self.settings["hud"]["button_names"], self.pad.name)  # Xbox or PlayStation names
            self.tello.log(t("app.gamepad_name", name=self.pad.name) if self.pad.name else t("app.gamepad_disconnected"))
        elif ev.type == pygame.KEYDOWN:
            self.controls.held_scans.add(ev.scancode)
            return self.controls.on_key(ev)
        elif ev.type == pygame.KEYUP:
            self.controls.held_scans.discard(ev.scancode)
        elif ev.type == pygame.WINDOWFOCUSLOST:
            self.controls.held_scans.clear()
        elif ANDROID and ev.type == pygame.WINDOWSIZECHANGED:
            self.window.phone_turned()
        elif ev.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
            self.controls.last_input = "touch"
            self.touch.handle(ev)
        elif ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL):
            if self.menu.is_open:
                self.menu.handle_mouse(ev)
            elif ev.type == pygame.MOUSEBUTTONDOWN:
                self.hud.click(ev)
        elif ev.type == pygame.WINDOWMINIMIZED:
            self.window.minimized = True
        elif ev.type in (pygame.WINDOWRESTORED, pygame.WINDOWMAXIMIZED, pygame.WINDOWSHOWN):
            self.window.minimized = False
        else:
            button = self.pad.handle(ev)
            if button:
                self.controls.on_pad_button(button)
        return None

    def update(self, draw=True):
        """One frame after input: battery check, sticks, rc, drawing. False once it's time to quit."""
        if self.controls.quit_after_land and not self.flight.landing:
            self.controls.quit_after_land = False
            if not self.tello.flying:
                return False
            self.tello.log(t("app.quit_cancelled_the_drone_is_still_flying"))
        self.flight.update()
        self.connection.update()
        self.flight_log.update(self.flight.taking_off, self.controls.sticks, self.camera.media_dir())
        self.camera.update()
        self.touch.update()
        self.controls.read_sticks()
        self.controls.send_rc()
        if draw:
            start = time.monotonic()
            self.hud.draw()
            pygame.display.flip()
            if ANDROID:
                self.log_draw_time(start)
        return True

    def log_draw_time(self, start):
        """Android: drawing time in the phone's log every 5 seconds, next to the video's (video/process.py)."""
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
