"""On-screen sticks and buttons, for flying from a phone without a gamepad.

A finger on the left or right half of the screen makes a stick there that follows it (like a gamepad's
left and right sticks); the buttons sit along the edges. Emergency needs a short hold, so a brush
against it doesn't stop the motors.
"""

import math
import time

import pygame

from tello_revived.i18n import N_, t
from tello_revived.ui.hud.button_guide import BAR_H
from tello_revived.ui.theme import ACCENT, KEY, RED

STICK_RADIUS = 0.16  # of the screen height: how far a finger moves for full stick
BUTTON = 0.13  # button size, of the screen height
EMERGENCY_HOLD = 0.6  # seconds


class TouchControls:
    def __init__(self, app):
        self.app = app
        self.window = app.window
        self.sticks = {}  # finger_id -> ["left" | "right", (origin), (position)]
        self.pressed = {}  # finger_id -> (button name, when)
        self.used = False  # set by the first touch: draws the controls from then on

    # ---- layout ------------------------------------------------------------

    def buttons(self):
        """{name: (rect, label)} for the current state."""
        app = self.app
        sw, sh = self.window.screen.get_size()
        size = int(sh * BUTTON)
        gap = size // 5
        flying = app.tello.flying or app.flight.taking_off
        right = [("takeoff", N_("common.land") if flying else N_("common.take_off"))]
        if app.camera.live() or app.video.recording:
            right += [("photo", N_("common.photo")),
                      ("record", N_("common.stop_recording") if app.video.recording else N_("common.record"))]
        right.append(("speed", N_("touch.speed")))
        found = {}
        for i, (name, label) in enumerate(right):  # down the right edge, below the frame rate
            found[name] = (pygame.Rect(sw - gap - size, 64 + i * (size + gap), size, size), label)
        # bottom left, under the flight data panel and above the button guide
        bottom = sh - BAR_H - gap - size
        for i, (name, label) in enumerate([("emergency", N_("touch.stop")), ("menu", N_("common.menu"))]):
            found[name] = (pygame.Rect(gap, bottom - i * (size + gap), size, size), label)
        return found

    # ---- input -------------------------------------------------------------

    def handle(self, ev):
        """A FINGERDOWN / FINGERMOTION / FINGERUP event."""
        app = self.app
        self.used = True
        sw, sh = self.window.screen.get_size()
        pos = (ev.x * sw, ev.y * sh)
        if ev.type == pygame.FINGERDOWN:
            if app.menu.is_open or app.updates.question_open():
                return  # those are tapped (as mouse clicks)
            for name, (rect, _) in self.buttons().items():
                if rect.collidepoint(pos):
                    self.pressed[ev.finger_id] = (name, time.monotonic())
                    if name != "emergency":
                        self.press(name)
                    return
            self.sticks[ev.finger_id] = ["left" if pos[0] < sw / 2 else "right", pos, pos]
        elif ev.type == pygame.FINGERMOTION:
            if ev.finger_id in self.sticks:
                self.sticks[ev.finger_id][2] = pos
        elif ev.type == pygame.FINGERUP:
            self.sticks.pop(ev.finger_id, None)
            self.pressed.pop(ev.finger_id, None)

    def press(self, name):
        app = self.app
        if name == "takeoff":
            app.flight.land() if app.tello.flying or app.flight.taking_off else app.flight.takeoff()
        elif name == "photo":
            app.camera.photo()
        elif name == "record":
            app.camera.toggle_record()
        elif name == "speed":
            app.controls.cycle_speed()
        elif name == "menu":
            app.menu.toggle_help()
        elif name == "emergency":
            app.flight.emergency()

    def update(self):
        """Once a frame: fire emergency once it has been held long enough."""
        for finger, (name, since) in list(self.pressed.items()):
            if name == "emergency" and time.monotonic() - since >= EMERGENCY_HOLD:
                self.pressed[finger] = ("emergency-done", since)
                self.press("emergency")

    def axes(self):
        """lx, ly, rx, ry in -1..1 (y down = +), like Gamepad.axes()."""
        radius = self.window.screen.get_height() * STICK_RADIUS
        values = {"left": (0.0, 0.0), "right": (0.0, 0.0)}
        for side, origin, pos in self.sticks.values():
            dx, dy = (pos[0] - origin[0]) / radius, (pos[1] - origin[1]) / radius
            length = math.hypot(dx, dy)
            if length > 1:
                dx, dy = dx / length, dy / length
            values[side] = (dx, dy)
        return (*values["left"], *values["right"])

    # ---- drawing -----------------------------------------------------------

    def draw(self):
        window, screen = self.window, self.window.screen
        radius = int(screen.get_height() * STICK_RADIUS)
        for side, origin, pos in self.sticks.values():
            pygame.draw.circle(screen, (120, 120, 120), origin, radius, 2)
            dx, dy = pos[0] - origin[0], pos[1] - origin[1]
            length = math.hypot(dx, dy)
            if length > radius:
                pos = (origin[0] + dx / length * radius, origin[1] + dy / length * radius)
            pygame.draw.circle(screen, ACCENT, pos, radius // 3)
        held = {name: since for name, since in self.pressed.values()}
        for name, (rect, label) in self.buttons().items():
            emergency = name == "emergency"
            window.panel(rect, 150)
            colour = RED if emergency else KEY
            pygame.draw.rect(screen, colour, rect, 2, border_radius=10)
            if emergency and "emergency" in held:  # fills up while held
                part = min(1.0, (time.monotonic() - held["emergency"]) / EMERGENCY_HOLD)
                fill = rect.inflate(-6, -6)
                fill.height = int(fill.height * part)
                fill.bottom = rect.bottom - 3
                pygame.draw.rect(screen, RED, fill, border_radius=8)
            text = t(label)
            font = window.font_small if window.font_small.size(text)[0] < rect.width - 6 else window.font_tiny
            window.text(text, rect.center, colour, font, "center")
        if "emergency" in self.buttons():
            rect = self.buttons()["emergency"][0]
            window.text(t("touch.hold"), (rect.centerx, rect.bottom + 2), RED, window.font_tiny, "midtop")
