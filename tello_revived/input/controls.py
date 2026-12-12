"""Gamepad and keyboard: button and key actions, the sticks, and the rc commands they become."""

import time

import pygame

from tello_revived.input.gamepad import shape
from tello_revived.i18n import t
from tello_revived.input.labels import key_label
from tello_revived.ui.menu.menu import TABS
from tello_revived.config.settings import SPEED_LABELS, SPEED_NAMES

RC_HZ = 20  # stick commands a second

FLIP_DIRS = {"up": "f", "down": "b", "left": "l", "right": "r"}  # d-pad button -> flip direction
MOVE_FLIPS = {"forward": "f", "back": "b", "left": "l", "right": "r"}  # move key -> flip direction


class Controls:
    """Part of App: what each button and key does, and turning the sticks into rc commands."""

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
