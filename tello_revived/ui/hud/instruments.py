"""The instruments: the top bar, flight data, heading, horizon line and stick boxes."""

import math

import pygame

from tello_revived.core.flight import HOT_TEMP
from tello_revived.i18n import t
from tello_revived.input.controls import SPEED_LABELS
from tello_revived.telemetry import battery
from tello_revived.ui.theme import ACCENT, GREEN, GREY, HORIZON, RED, TEXT, YELLOW
from tello_revived.ui.units import climb_units, distance_units, speed_units


class Instruments:
    def __init__(self, app):
        self.app = app
        self.window = app.window
        self.settings = app.settings
        self.tello = app.tello
        self.flight = app.flight
        self.controls = app.controls

    def draw_top_bar(self, blink, now):
        drone, st = self.tello, self.tello.state
        sw = self.window.screen.get_width()
        self.window.panel(pygame.Rect(0, 0, sw, 34))
        x = 10
        if drone.connected:
            x = self.window.dot_text("LINK", x, GREEN).right + 18
            bat = int(st.get("bat", 0))
            low = self.settings["power"]["low_battery_warning"]
            col = GREEN if bat > 2 * low else YELLOW if bat > low else RED
            label = f"BAT {bat}%"
            if (minutes := self.flight.minutes_left()) is not None:
                label += f" {battery.describe(minutes)}"
            x = self.window.text(label, (x, 7), col).right + 18
            if drone.wifi is not None:
                col = GREEN if drone.wifi > 60 else YELLOW if drone.wifi > 30 else RED
                x = self.window.text(f"WIFI {drone.wifi}", (x, 7), col).right + 18
            tm = int(st.get("time", 0))
            x = self.window.text(f"FLT {tm // 60}:{tm % 60:02d}", (x, 7)).right + 18
            temp = (st.get("templ", 0) + st.get("temph", 0)) / 2
            self.window.text(f"{temp:.0f}°C", (x, 7), RED if temp > HOT_TEMP else TEXT)
        elif drone.blocked:
            self.window.dot_text(t("hud.blocked_by_firewall"), x, RED, filled=blink)
        else:
            self.window.dot_text(t("hud.searching_for_tello"), x, YELLOW, filled=blink)
        right = sw - 10
        right = self.window.text(t(SPEED_LABELS[self.controls.speed_idx]).upper(), (right, 7), ACCENT,
                                 anchor="topright").left - 18
        device = t("hud.touch") if self.controls.device() == "touch" else self.app.pad.name or t("hud.keyboard")
        right = self.window.text(device, (right, 7), (180, 180, 180), self.window.font_small,
                                 "topright").left - 18
        if self.app.video.recording:
            secs = int(now - self.app.video.rec_start)
            rect = self.window.text(f"REC {secs // 60}:{secs % 60:02d}", (right, 7), RED, anchor="topright")
            if blink:
                r = self.window.font.get_height() // 4
                pygame.draw.circle(self.window.screen, RED, (rect.left - r - 6, rect.centery), r)

    def draw_flight_data(self, st):
        """Height, distance to the ground, speed and climb rate, down the left side."""
        dist, dist_unit = distance_units(self.settings)
        speed, speed_unit = speed_units(self.settings)
        climb, climb_unit = climb_units(self.settings)
        h = st.get("h", 0) / 100 * dist  # the drone reports cm, and dm/s for speeds
        tof = st.get("tof", 0) / 100 * dist
        spd = math.hypot(st.get("vgx", 0), st.get("vgy", 0)) / 10 * speed
        vs = -st.get("vgz", 0) / 10 * climb
        y = 50
        for label, value in (("ALT", f"{h:4.1f} {dist_unit}"), ("TOF", f"{tof:4.2f} {dist_unit}"),
                             ("SPD", f"{spd:4.1f} {speed_unit}"), ("VS", f"{vs:+4.1f} {climb_unit}")):
            self.window.panel(pygame.Rect(8, y - 2, 160, 30), 110)
            self.window.text(label, (14, y + 3), GREY, self.window.font_small)
            self.window.text(value, (160, y + 1), anchor="topright")
            y += 34

    def draw_heading(self, st):
        hdg = int(st.get("yaw", 0)) % 360
        self.window.text(f"HDG {hdg:03d}°", (self.window.screen.get_width() // 2, 42), anchor="midtop")

    def draw_video_rate(self, delay):
        """The video's frame rate, and the app's part of its delay, at the top right."""
        video = self.app.video
        label = f"{video.fps:.0f} fps"
        if delay is not None and video.frame_age() < 2:
            label += " · " + t("hud.app_delay", ms=f"{delay * 1000:.0f}")
        self.window.text(label, (self.window.screen.get_width() - 10, 42), GREY, self.window.font_small, "topright")

    def draw_attitude(self, center, st):
        cx, cy = center
        roll = math.radians(st.get("roll", 0))
        dy = -st.get("pitch", 0) * 4
        dx, ddy = math.cos(roll) * 110, -math.sin(roll) * 110
        col = HORIZON
        for gap in (-1, 1):  # horizon in two halves around the centre
            pygame.draw.line(self.window.screen, col, (cx + gap * dx * 0.35, cy + dy + gap * ddy * 0.35),
                             (cx + gap * dx, cy + dy + gap * ddy), 2)
        pygame.draw.lines(self.window.screen, (255, 255, 255), False,
                          [(cx - 34, cy), (cx - 12, cy), (cx, cy + 8), (cx + 12, cy), (cx + 34, cy)], 2)

    def draw_sticks(self, bar):
        """Both stick boxes, in the bottom corners above the button guide (bar: its height)."""
        sw, sh = self.window.screen.get_size()
        self.draw_stick((70, sh - 70 - bar), *self.stick_pair("left"))
        self.draw_stick((sw - 70, sh - 70 - bar), *self.stick_pair("right"))

    def stick_pair(self, side):
        """(x, y) the HUD shows for a physical stick."""
        roll, pitch, throttle, yaw = self.controls.sticks
        return (roll, pitch) if self.settings["flight"]["move_stick"] == side else (yaw, throttle)

    def draw_stick(self, center, x, y):
        r = pygame.Rect(0, 0, 90, 90)
        r.center = center
        self.window.panel(r, 110)
        pygame.draw.rect(self.window.screen, (120, 120, 120), r, 1)
        pygame.draw.line(self.window.screen, (80, 80, 80), r.midleft, r.midright)
        pygame.draw.line(self.window.screen, (80, 80, 80), r.midtop, r.midbottom)
        pygame.draw.circle(self.window.screen, ACCENT, (center[0] + x * 40, center[1] - y * 40), 7)
