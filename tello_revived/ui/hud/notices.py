"""Notices over the flight screen: how to connect or take off, warnings, messages, the first-run question."""

import sys
import time
from pathlib import Path

import pygame

from tello_revived.i18n import N_, t
from tello_revived.input.labels import key_label, pad_label
from tello_revived.system import firewall, wifi
from tello_revived.ui.theme import ACCENT, BACKGROUND, GREY, HORIZON, KEY, ON_KEY, RED, TEXT, YELLOW


class Notices:
    def __init__(self, app):
        self.app = app
        self.window = app.window
        self.settings = app.settings
        self.tello = app.tello
        self.flight = app.flight
        self.connection = app.connection
        self.controls = app.controls
        # where buttons were drawn, for mouse clicks
        self.wifi_button = None
        self.firewall_button = None
        self.update_buttons = {}  # "yes"/"no" -> the update question's buttons

    def click(self, ev):
        """A mouse click: on "Allow it now" or "Connect to ..."."""
        if self.tello.blocked and self.firewall_button and self.firewall_button.collidepoint(ev.pos):
            self.connection.allow_firewall()
        elif self.wifi_button and self.wifi_button.collidepoint(ev.pos):
            self.connection.connect_wifi()

    def click_update_question(self, ev):
        clicked = [a for a, r in self.update_buttons.items() if r.collidepoint(ev.pos)]
        if clicked:
            self.app.updates.answer(clicked[0] == "yes")

    def draw_no_video(self):
        """Why there is no picture, while connected."""
        sw, sh = self.window.screen.get_size()
        if self.settings["power"]["video"] == "off":
            self.window.text(t("hud.video_off_battery_saver"), (sw // 2, sh // 2 - 80), GREY, self.window.font, "center")
        elif not self.tello.want_video():
            self.window.text(t("hud.video_starts_at_takeoff"), (sw // 2, sh // 2 - 80), GREY, self.window.font, "center")
        elif self.app.video.frame_age() > 2:
            self.window.text(t("hud.no_video"), (sw // 2, sh // 2 - 80), YELLOW, self.window.font_big, "center")

    def draw_messages(self, bar):
        """The latest messages, newest at the bottom, above the button guide (bar: its height)."""
        sw, sh = self.window.screen.get_size()
        now = time.monotonic()
        y = sh - 30 - bar
        for ts, msg in reversed(list(self.tello.log_lines)):
            age = now - ts
            if age > 5:
                continue
            self.window.text(msg, (sw // 2, y), TEXT if age < 4 else (130, 130, 130), self.window.font_small, "midbottom")
            y -= 20

    def draw_takeoff_hint(self):
        sw, sh = self.window.screen.get_size()
        device = self.controls.device()
        if device == "touch":
            btn, hint = t("common.take_off"), N_("hud.tap_button_to_take_off")  # the on-screen button
        else:
            btn = pad_label(self.settings["pad"]["takeoff"]) if device == "pad" else key_label(self.settings["keys"]["takeoff"])
            hint = N_("hud.press_button_to_take_off")
        if btn == "-":
            return
        if self.flight.taking_off:
            self.window.text(t("hud.taking_off_hint"), (sw // 2, sh // 2 + 110), HORIZON, self.window.font_big, "center")
            return
        if problem := self.flight.takeoff_problem():
            rect = self.window.text(t("hud.cant_take_off"), (sw // 2, sh // 2 + 110), RED, self.window.font_big, "center")
            self.window.text(problem[0].upper() + problem[1:], (sw // 2, rect.bottom + 6), TEXT,
                             self.window.font_small, "midtop")
            return
        rect = self.window.text(t(hint, button=btn), (sw // 2, sh // 2 + 110), HORIZON,
                                self.window.font_big, "center")
        if warning := self.flight.heat_warning():
            self.window.text(warning[0].upper() + warning[1:], (sw // 2, rect.bottom + 6), YELLOW,
                             self.window.font_small, "midtop")
        else:
            self.window.text(t("hud.check_there_is_space_around_and_above"), (sw // 2, rect.bottom + 6),
                             (170, 170, 170), self.window.font_small, "midtop")

    def draw_connect_help(self):
        """Not connected: what to do, with a button when a drone network is in range."""
        sw, sh = self.window.screen.get_size()
        self.wifi_button = None
        if self.connection.current_wifi and wifi.DRONE_NETWORK.match(self.connection.current_wifi):
            title = t("hud.on_network_waiting_for_the_drone_to", network=self.connection.current_wifi)
        else:
            title = t("hud.power_on_the_drone_and_connect_to_its_wi")
        self.window.text(title, (sw // 2, sh // 2), (220, 220, 220), anchor="center")
        y = sh // 2 + 30
        if self.connection.drone_networks:
            keys = t("hud.key_or_button", key="C", button=pad_label("square")) if self.app.pad.name else "C"
            label = self.window.font.render(f"{t('hud.connect_to_network', network=self.connection.drone_networks[0])} ({keys})", True, ON_KEY)
            rect = label.get_rect(midtop=(sw // 2, y)).inflate(28, 12)
            pygame.draw.rect(self.window.screen, ACCENT, rect, border_radius=6)
            self.window.screen.blit(label, label.get_rect(center=rect.center))
            self.wifi_button = rect
            y = rect.bottom + 10
        if self.connection.wifi_status:
            self.window.text(self.connection.wifi_status, (sw // 2, y), YELLOW, self.window.font_small, "midtop")
            y += 24
        hint = (t("hud.tap_button_for_controls", button=t("common.menu")) if self.controls.device() == "touch"
                else t("hud.press_keys_for_controls", keys=self.help_keys()))
        self.window.text(hint, (sw // 2, y), GREY, self.window.font_small, "midtop")

    def draw_update_question(self):
        """First run: a full-screen question that has to be answered (never shown while flying)."""
        sw, sh = self.window.screen.get_size()
        self.window.screen.fill(BACKGROUND)  # a screen of its own: nothing behind it shows
        cy = sh // 2
        self.window.text(t("hud.check_for_updates_when_the_app_opens"), (sw // 2, cy - 90), (255, 255, 255), self.window.font_big, "center")
        for i, line in enumerate((t("hud.tello_revived_can_ask_github_for_the"),
                                  t("hud.nothing_else_is_sent_you_can_change_this"))):
            self.window.text(line, (sw // 2, cy - 40 + 24 * i), (190, 190, 190), self.window.font_small, "center")
        device = self.controls.device()
        keys = {"pad": (f" ({pad_label('cross')})", f" ({pad_label('circle')})"),
                "keys": (" (Y)", " (N)")}.get(device, ("", ""))  # touch: tap
        buttons = [("yes", self.window.font_big.render(t("hud.yes") + keys[0], True, ON_KEY)),
                   ("no", self.window.font_big.render(t("hud.no") + keys[1], True, ON_KEY))]
        gap, pad = 40, (32, 16)
        x = sw // 2 - (sum(img.get_width() + pad[0] for _, img in buttons) + gap) // 2
        for answer, img in buttons:
            rect = pygame.Rect(x, 0, img.get_width() + pad[0], img.get_height() + pad[1])
            rect.centery = cy + 50
            pygame.draw.rect(self.window.screen, ACCENT if answer == "yes" else KEY, rect, border_radius=8)
            self.window.screen.blit(img, img.get_rect(center=rect.center))
            self.update_buttons[answer] = rect
            x = rect.right + gap
        self.window.text(t("hud.choose_one_to_continue"), (sw // 2, cy + 110), (130, 130, 130), self.window.font_small, "center")

    def draw_firewall_help(self):
        """The drone answers commands but its telemetry and video don't get through."""
        sw, sh = self.window.screen.get_size()
        if sys.platform == "win32":
            if getattr(sys, "frozen", False):
                app = Path(sys.executable).name
            else:  # a venv's python.exe hands over to the installed Python, which is what the firewall sees
                app = getattr(sys, "_base_executable", sys.executable)
                if len(app) > 70:
                    app = "..." + app[-67:]
            how = [t("hud.open_windows_security_firewall_network"),
                   t("hud.allow_an_app_through_firewall_and_tick"), app]
        elif sys.platform == "darwin":
            how = [t("hud.open_system_settings_network_firewall"), t("hud.and_allow_incoming_connections_for_tello")]
        else:
            how = [t("hud.allow_incoming_udp_on_ports_8890_and"), "sudo ufw allow 8890,11111/udp"]
        lines = [t("hud.the_drone_answers_but_your_firewall"), "", *how, "",
                 t("hud.this_message_goes_away_by_itself_once")]
        button = firewall.can_allow()
        box = pygame.Rect(0, 0, min(sw - 20, 680), 70 + 24 * len(lines) + (80 if button else 0))
        box.center = (sw // 2, sh // 2)
        self.window.panel(box, 210)
        pygame.draw.rect(self.window.screen, RED, box, 3)
        self.window.text(t("hud.blocked_by_firewall"), (box.centerx, box.top + 12), RED, self.window.font_big, "midtop")
        for i, line in enumerate(lines):
            self.window.text(line, (box.centerx, box.top + 56 + 24 * i), font=self.window.font_small, anchor="midtop")
        self.firewall_button = None
        if button:
            keys = t("hud.key_or_button", key="F", button=pad_label("square")) if self.app.pad.name else "F"
            label = self.window.font.render(f"{t('hud.allow_it_now')} ({keys})", True, ON_KEY)
            rect = label.get_rect(midtop=(box.centerx, box.bottom - 76)).inflate(28, 12)
            pygame.draw.rect(self.window.screen, ACCENT, rect, border_radius=6)
            self.window.screen.blit(label, label.get_rect(center=rect.center))
            self.firewall_button = rect
            note = self.connection.firewall_status or t("hud.asks_for_administrator_permission_then")
            self.window.text(note, (box.centerx, rect.bottom + 8), (170, 170, 170), self.window.font_small, "midtop")

    def draw_land_failed(self):
        sw, sh = self.window.screen.get_size()
        keys, pad = self.settings["keys"], self.settings["pad"]
        stick = t("hud.right_stick") if self.settings["flight"]["move_stick"] == "left" else t("hud.left_stick")
        emergency = key_label(keys["emergency"])
        if self.app.pad.name:
            emergency = t("hud.key_or_button", key=emergency,
                          button=f"{pad_label(pad['emergency_1'])} + {pad_label(pad['emergency_2'])}")
        lines = [t("hud.landing_didnt_work_count_times", count=self.flight.land_fails),
                 t("hud.fly_it_down_slowly_yourself_key_stick", key=key_label(keys["down"]), stick=stick),
                 t("hud.then_when_its_just_above_the_ground"),
                 t("hud.stop_the_motors_with_emergency_keys", keys=emergency)]
        box = pygame.Rect(0, 0, min(sw - 20, 640), 70 + 24 * len(lines))
        box.midtop = (sw // 2, 200)  # below the flight data panel
        self.window.panel(box, 200)
        pygame.draw.rect(self.window.screen, RED, box, 3)
        self.window.text(t("hud.landing_failed"), (box.centerx, box.top + 12), RED, self.window.font_big, "midtop")
        for i, line in enumerate(lines):
            self.window.text(line, (box.centerx, box.top + 56 + 24 * i), font=self.window.font_small, anchor="midtop")

    def help_keys(self):
        k = key_label(self.settings["keys"]["help"])
        menu = self.settings["pad"]["menu"]
        return t("hud.key_or_button", key=k, button=pad_label(menu)) if self.app.pad.name and menu else k
