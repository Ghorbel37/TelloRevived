"""Gamepad and keyboard: button and key actions, the sticks, and the rc commands they become."""

import time

import pygame

from tello_revived.config.paths import ANDROID
from tello_revived.i18n import N_, t
from tello_revived.input.gamepad import shape
from tello_revived.input.labels import key_label

RC_HZ = 20  # stick commands a second

SPEED_NAMES = ["slow", "normal", "fast"]  # in the setting names (speed_slow...)
SPEED_LABELS = [N_("settings.slow"), N_("settings.normal"), N_("settings.fast")]  # shown

FLIP_DIRS = {"up": "f", "down": "b", "left": "l", "right": "r"}  # d-pad button -> flip direction
MOVE_FLIPS = {"forward": "f", "back": "b", "left": "l", "right": "r"}  # move key -> flip direction


class Controls:
    """What each button and key does, and turning the sticks into rc commands."""

    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self.tello = app.tello
        self.pad = app.pad
        self.last_input = "touch" if ANDROID else "pad"  # which device the button guide shows
        self.held_scans = set()
        self.speed_idx = 1
        self.sticks = (0.0, 0.0, 0.0, 0.0)  # roll, pitch, throttle, yaw (-1..1, after scaling)
        self.last_rc = 0.0
        self.quit_after_land = False

    def on_pad_button(self, b):
        self.last_input = "pad"
        pad = self.settings["pad"]
        emergency = {pad["emergency_1"], pad["emergency_2"]} - {None}
        if b in emergency and emergency <= self.pad.held:
            return self.app.flight.emergency()
        if self.app.updates.question_open():  # it must be answered: everything else waits
            if b in ("cross", "circle"):
                self.app.updates.answer(b == "cross")
            return
        if self.app.menu.is_open:
            return self.app.menu.handle_pad(b)
        connection = self.app.connection
        if self.tello.blocked and b == "square":  # nothing to record while blocked anyway
            return connection.allow_firewall()
        if connection.drone_networks and not self.tello.connected and b == "square":
            return connection.connect_wifi()
        if b in FLIP_DIRS and pad["flip"] in self.pad.held:
            return self.app.flight.flip(FLIP_DIRS[b])
        flight, camera, menu = self.app.flight, self.app.camera, self.app.menu
        actions = {"takeoff": flight.takeoff, "land": flight.land, "speed": self.cycle_speed,
                   "photo": camera.photo, "record": camera.toggle_record, "menu": menu.toggle_help,
                   "camera": camera.switch, "throw": flight.throw_and_go, "autopilot": menu.toggle_missions}
        for action, fn in actions.items():
            if pad[action] == b:
                fn()

    def on_key(self, ev):
        keys = self.settings["keys"]
        sc = ev.scancode
        self.last_input = "keys"
        if sc == keys["emergency"] and not self.app.menu.capture:
            self.app.flight.emergency()
            return True
        if self.app.updates.question_open():  # it must be answered: everything else waits
            if sc in (pygame.KSCAN_Y, pygame.KSCAN_N):
                self.app.updates.answer(sc == pygame.KSCAN_Y)
            return True
        if self.app.menu.is_open:
            self.app.menu.handle_key(ev)
            return True
        connection = self.app.connection
        if self.tello.blocked and sc == pygame.KSCAN_F:
            connection.allow_firewall()
            return True
        if connection.drone_networks and not self.tello.connected and sc == pygame.KSCAN_C:
            connection.connect_wifi()
            return True
        if keys["flip"] in self.held_scans:
            for action, d in MOVE_FLIPS.items():
                if keys[action] == sc:
                    self.app.flight.flip(d)
                    return True
        if sc == keys["quit"]:
            return self.request_quit()
        flight, camera, menu = self.app.flight, self.app.camera, self.app.menu
        actions = {"takeoff": flight.takeoff, "land": flight.land, "speed": self.cycle_speed,
                   "speed_slow": lambda: self.cycle_speed(0), "speed_normal": lambda: self.cycle_speed(1),
                   "speed_fast": lambda: self.cycle_speed(2), "photo": camera.photo,
                   "record": camera.toggle_record, "help": menu.toggle_help, "settings": menu.toggle_settings,
                   "fullscreen": self.app.window.toggle_fullscreen, "camera": camera.switch,
                   "throw": flight.throw_and_go, "autopilot": menu.toggle_missions}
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
        self.app.flight.land()
        return True

    def cycle_speed(self, idx=None):
        self.speed_idx = (self.speed_idx + 1) % len(SPEED_NAMES) if idx is None else idx
        self.tello.log(t("common.speed_value", speed=t(SPEED_LABELS[self.speed_idx]).upper()))

    def device(self):
        """'pad', 'keys' or 'touch': whichever was used last (the guide shows its buttons)."""
        if self.last_input == "touch":
            return "touch"
        return "pad" if self.pad.name and self.last_input == "pad" else "keys"

    def flip_held(self):
        """'pad' / 'keys' while the flip modifier is held, else None."""
        if self.settings["pad"]["flip"] and self.settings["pad"]["flip"] in self.pad.held:
            return "pad"
        if self.settings["keys"]["flip"] is not None and self.settings["keys"]["flip"] in self.held_scans:
            return "keys"
        return None

    def read_sticks(self):
        fl, keys, held = self.settings["flight"], self.settings["keys"], self.held_scans
        pad = self.pad.axes()
        if max(abs(v) for v in pad[:4]) > 0.5:
            self.last_input = "pad"
        # the on-screen sticks act like the gamepad's: whichever is pushed further wins
        axes = tuple(max(p, s, key=abs) for p, s in zip(pad[:4], self.app.touch.axes())) + pad[4:]
        lx, ly, rx, ry, l2, _ = axes if fl["move_stick"] == "left" else self._swapped(axes)
        s = lambda v: shape(v, fl["deadzone"], fl["expo"])
        roll, pitch, throttle, yaw = s(lx), -s(ly), -s(ry), s(rx)
        # the arrow keys etc. drive the menu while it's open, so only the pad flies then
        typing = self.app.menu.is_open or self.app.updates.question_open()  # keys drive the menu / the question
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
        flight, missions = self.app.flight, self.app.missions
        idle = not any(self.sticks)
        pause_for_landing = flight.landing and self.settings["flight"]["retry_landing"]
        if pause_for_landing and not idle:
            flight.landing = False
            self.tello.log(t("app.landing_cancelled_by_stick_input"))
        if missions.current and not idle:
            missions.stop(t("app.reason_stick_moved"))
        if idle and missions.moving:
            return  # rc would cut the mission's move short
        if idle and (pause_for_landing or now < flight.takeoff_until or now < flight.flip_until):
            return  # don't let rc interrupt takeoff / landing / a flip
        if self.tello.connected:
            top = self.speed_limit()
            self.tello.send("rc " + " ".join(str(int(round(v * top))) for v in self.sticks))
