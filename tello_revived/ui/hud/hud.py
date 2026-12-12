"""Everything drawn on screen during flight: video, flight data, button guide, warnings."""

import math
import sys
import time
from pathlib import Path

import pygame

from tello_revived.system import firewall, wifi
from tello_revived.telemetry import battery
from tello_revived.core.flight import HOT_TEMP
from tello_revived.i18n import N_, t
from tello_revived.input.labels import key_label, pad_label
from tello_revived.core.flight import DIRECTIONS
from tello_revived.config.paths import ANDROID
from tello_revived.config.settings import SPEED_LABELS
from tello_revived.video.stream import clock

MONO = "consolas,dejavusansmono,menlo,couriernew"  # first one installed wins
BAR_H = 30  # height of the button guide at the bottom
# HUD units: (factor from metres, name) for distances, then speeds and climb rate (from m/s)
UNITS = {
    "metric": (1, "m", 1, "m/s", 1, "m/s"),
    "metric_kmh": (1, "m", 3.6, "km/h", 1, "m/s"),
    "imperial": (3.28084, "ft", 2.23694, "mph", 3.28084, "ft/s"),
}
STALE_VIDEO = 1.0  # seconds without frames before the last picture is dropped
CLICK_AGAIN = 1.5  # seconds: clicking Emergency stop in the button guide needs a second click within this


def rgb_surface(size, pitch, data):
    """A surface for a decoded frame, whose rows FFmpeg may pad to pitch bytes."""
    if pitch == size[0] * 3:
        return pygame.image.frombuffer(data, size, "RGB")
    if getattr(pygame, "IS_CE", False):  # only pygame-ce takes the row length (Android has pygame)
        return pygame.image.frombuffer(data, size, "RGB", pitch)
    row = size[0] * 3
    return pygame.image.frombuffer(b"".join(data[y * pitch:y * pitch + row] for y in range(size[1])), size, "RGB")


class HudDrawing:
    """Part of App: drawing. Reads the app's state directly; the settings screen is in menu.py."""

    hint_rects = []  # [(rect, click)]: the buttons the guide at the bottom drew, for mouse clicks
    showing_hand = False  # the mouse pointer is a hand (over one of them)
    emergency_clicked = 0.0  # when Emergency stop was first clicked in the guide

    def text(self, s, pos, color=(235, 235, 235), font=None, anchor="topleft"):
        font = font or self.font
        s = s.replace(chr(0), "")  # pygame can't render NUL
        img = font.render(s, True, color)
        rect = img.get_rect(**{anchor: pos})
        self.screen.blit(font.render(s, True, (0, 0, 0)), rect.move(2, 2))
        self.screen.blit(img, rect)
        return rect

    def dot_text(self, s, x, color, filled=True):
        """A status dot and text at the top bar's left. The dot is drawn: phone fonts may not have one."""
        r = self.font.get_height() // 4
        rect = self.text(s, (x + 2 * r + 6, 7), color)
        pygame.draw.circle(self.screen, color, (x + r, rect.centery), r, 0 if filled else 2)
        return rect

    def panel(self, rect, alpha=140):
        s = pygame.Surface(rect.size, pygame.SRCALPHA)
        s.fill((0, 0, 0, alpha))
        self.screen.blit(s, rect.topleft)

    def draw_video(self):
        with self.video.lock:
            frame, fid, native = self.video.frame, self.video.frame_id, self.video.native_size
        sw, sh = self.screen.get_size()
        if native:  # the video thread scales the next frames to fit the window
            k = min(sw / native[0], sh / native[1])
            self.video.display_size = (max(2, int(native[0] * k)), max(2, int(native[1] * k)))
        if frame and fid != self.shown_frame_id:
            self.frame_surface = rgb_surface(*frame)
            self.shown_frame_id = fid
            # the app's part of the video delay: packet received -> on screen (smoothed)
            delay = clock() - self.video.frame_received
            self.app_delay = delay if self.app_delay is None else 0.9 * self.app_delay + 0.1 * delay
        self.screen.fill((12, 14, 18))
        if self.frame_surface and (not self.tello.want_video()
                                   or self.video.frame_age() > STALE_VIDEO):
            # stream stopped or link dropped: forget the old picture, so it doesn't flash up at the
            # next takeoff (a new frame replaces it as soon as one arrives)
            self.frame_surface = None
        if not self.frame_surface:
            return pygame.Rect(0, 0, sw, sh)
        picture = self.frame_surface
        if self.video.display_size and picture.get_size() != self.video.display_size:
            # the window was just resized: stretch this frame until a correctly sized one arrives
            picture = pygame.transform.scale(picture, self.video.display_size)
        rect = picture.get_rect(center=(sw // 2, sh // 2))
        self.screen.blit(picture, rect)
        return rect

    def draw_hud(self, area):
        drone, st, now = self.tello, self.tello.state, time.monotonic()
        sw, sh = self.screen.get_size()
        blink = int(now * 2) % 2 == 0

        hud = self.settings["hud"]
        if hud["top_bar"]:
            self.draw_top_bar(blink, now)

        if drone.blocked and not drone.connected:
            self.draw_firewall_help()
        elif not drone.connected:
            self.draw_connect_help()
        else:
            video_mode = self.settings["power"]["video"]
            if video_mode == "off":
                self.text(t("hud.video_off_battery_saver"), (sw // 2, sh // 2 - 80), (160, 160, 160), self.font, "center")
            elif not drone.want_video():
                self.text(t("hud.video_starts_at_takeoff"), (sw // 2, sh // 2 - 80), (160, 160, 160),
                          self.font, "center")
            elif self.video.frame_age() > 2:
                self.text(t("hud.no_video"), (sw // 2, sh // 2 - 80), (240, 200, 60), self.font_big, "center")
            if hud["attitude"]:
                self.draw_attitude(area.center, st)
            if hud["flight_data"]:
                y = 50
                dist, dist_unit, speed, speed_unit, climb, climb_unit = UNITS[hud["units"]]
                h = st.get("h", 0) / 100 * dist  # the drone reports cm, and dm/s for speeds
                tof = st.get("tof", 0) / 100 * dist
                spd = math.hypot(st.get("vgx", 0), st.get("vgy", 0)) / 10 * speed
                vs = -st.get("vgz", 0) / 10 * climb
                for label, value in (("ALT", f"{h:4.1f} {dist_unit}"), ("TOF", f"{tof:4.2f} {dist_unit}"),
                                     ("SPD", f"{spd:4.1f} {speed_unit}"), ("VS", f"{vs:+4.1f} {climb_unit}")):
                    self.panel(pygame.Rect(8, y - 2, 160, 30), 110)
                    self.text(label, (14, y + 3), (160, 160, 160), self.font_small)
                    self.text(value, (160, y + 1), anchor="topright")
                    y += 34
            if hud["heading"]:
                hdg = int(st.get("yaw", 0)) % 360
                self.text(f"HDG {hdg:03d}°", (sw // 2, 42), anchor="midtop")
            if st.get("bat", 100) <= self.settings["power"]["low_battery_warning"] and blink:
                self.text(t("hud.low_battery_land"), (sw // 2, 80), (240, 70, 60), self.font_big, "midtop")
            if hud["video_fps"] and self.video.fps:
                label = f"{self.video.fps:.0f} fps"
                if self.app_delay is not None and self.video.frame_age() < 2:
                    label += " · " + t("hud.app_delay", ms=f"{self.app_delay * 1000:.0f}")
                self.text(label, (sw - 10, 42), (160, 160, 160), self.font_small, "topright")

        bar = BAR_H if hud["hint_bar"] and not self.menu.is_open else 0
        touch = self.input_device() == "touch"
        if hud["sticks"] and not touch:  # with touch, the sticks are drawn where the fingers are
            self.draw_stick((70, sh - 70 - bar), *self.stick_pair("left"))
            self.draw_stick((sw - 70, sh - 70 - bar), *self.stick_pair("right"))

        if bar and drone.connected and not drone.flying and not self.landing:
            self.draw_takeoff_hint()
        if status := self.mission_status():
            self.text(status, (sw // 2, sh // 2 + 110), (240, 200, 60), self.font, "center")

        if hud["messages"]:
            y = sh - 30 - bar
            for ts, msg in reversed(list(drone.log_lines)):
                age = now - ts
                if age > 5:
                    continue
                self.text(msg, (sw // 2, y), (235, 235, 235) if age < 4 else (130, 130, 130),
                          self.font_small, "midbottom")
                y -= 20

        if self.land_failed and drone.flying:
            self.draw_land_failed()

        if touch and not self.menu.is_open and not self.update_question_open():
            self.touch.draw()

        self.hint_rects = []
        if self.menu.is_open:
            self.menu.draw()
        elif bar:
            self.draw_hint_bar()
        self.hand_cursor(not touch and any(r.collidepoint(pygame.mouse.get_pos()) for r, _ in self.hint_rects))

        self.update_buttons = {}
        if self.update_question_open():  # on top of everything, until it's answered
            self.draw_update_question()

    def input_device(self):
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

    def hint_items(self):
        """(mode, [(button, what, colour, click)]) for the bottom bar, most important first.

        click is what a mouse click on that button does (None: nothing, like the hold-to-flip one)."""
        drone, keys, pad = self.tello, self.settings["keys"], self.settings["pad"]
        k = lambda a: key_label(keys[a]) if keys[a] is not None else None
        p = lambda a: pad_label(pad[a]) if pad[a] else None
        on_pad = self.input_device() == "pad"
        b = p if on_pad else k
        red, amber = (240, 90, 80), (240, 200, 60)
        if on_pad:
            emergency = f"{p('emergency_1')} + {p('emergency_2')}" if pad["emergency_1"] and pad["emergency_2"] else None
            speed = p("speed")
            help_items = [(p("menu"), t("hud.help_settings"), None, self.toggle_help)]
        else:
            emergency = k("emergency")
            speed = " ".join(filter(None, (k("speed_slow"), k("speed_normal"), k("speed_fast")))) or k("speed")
            help_items = [(k("help"), t("common.help"), None, self.toggle_help),
                          (k("settings"), t("common.settings"), None, self.toggle_settings)]
        autopilot = (b("autopilot"), t("menu.missions"), None, self.toggle_autopilot)
        stop = (emergency, t("hud.emergency_stop"), red, self.click_emergency)
        quit_item = (k("quit"), t("common.quit"), None, lambda: pygame.event.post(pygame.event.Event(pygame.QUIT)))

        if drone.flying and (flip := self.flip_held()):
            if flip == "pad":
                dirs = [("↑", N_("common.forward")), ("↓", N_("common.back")), ("←", N_("common.left")), ("→", N_("common.right"))]
                items = [(f"D-pad {arrow}", t("common.flip_direction", direction=t(what)), amber, None) for arrow, what in dirs]
            else:  # "forward" -> "f" and so on: the letter flip() takes
                items = [(k(a), t("common.flip_direction", direction=t(DIRECTIONS[a])), amber,
                          lambda d=a[0]: self.flip(d)) for a in DIRECTIONS]
            bat = drone.state.get("bat", 0)
            items.append(("!", t("hud.needs_50_battery") if bat > 50 else
                          t("hud.battery_battery_too_low_to_flip", battery=f"{bat:.0f}"), red, None))
            mode = (t("hud.mode_flip"), amber)
        elif self.mission:
            stick = t("hud.any_stick") if on_pad else t("hud.any_move_key")
            items = [(stick, t("hud.stop_mission"), amber, lambda: self.stop_mission(t("hud.reason_stopped_by_you"))),
                     (b("land"), t("common.land"), None, self.land), stop, autopilot]
            mode = (t("hud.mode_mission"), amber)
        elif drone.flying or self.taking_off:
            items = []
            if self.landing or self.land_failed:
                items.append(stop)
            items += [(b("land"), t("common.land"), None, self.land),
                      (speed, t("common.speed_value", speed=t(SPEED_LABELS[self.speed_idx])), None, self.cycle_speed),
                      autopilot,
                      *self.camera_items(b),
                      (b("flip"), t("hud.hold_flips"), None, None)]
            if self.settings["drone"]["model"] in ("edu", "tt"):
                items.append((b("camera"), t("hud.front_camera") if self.camera_down else t("hud.down_camera"), None,
                              self.switch_camera))
            items += help_items
            mode = ((t("hud.mode_landing"), amber) if self.landing else (t("hud.mode_taking_off"), amber) if not drone.flying
                    else (t("hud.mode_flying"), (90, 220, 120)))
        elif drone.connected:
            items = [(b("takeoff"), t("common.take_off"), None, self.takeoff),
                     (b("throw"), t("common.throw_go"), None, self.throw_and_go),
                     *self.camera_items(b), autopilot] + help_items
            mode = (t("hud.mode_ready"), (120, 190, 255))
        elif drone.blocked:
            allow = (pad_label("square") if on_pad else "F") if firewall.can_allow() else None
            items = [(allow, t("hud.allow_through_firewall"), None, self.allow_firewall)] + help_items + [quit_item]
            mode = (t("hud.mode_blocked"), red)
        else:
            items = help_items + [quit_item]
            if self.drone_networks:
                items.insert(0, (pad_label("square") if on_pad else "C",
                                 t("hud.connect_to_network", network=self.drone_networks[0]), None, self.connect_wifi))
            mode = (t("hud.mode_offline"), (150, 150, 150))
        if self.input_device() == "touch":
            return mode, []  # the buttons are on screen themselves
        return mode, [item for item in items if item[0] and item[0] != "-"]

    def camera_items(self, b):
        """Photo / record buttons, only while there is a picture (stop is always offered)."""
        live = self.camera_live()
        items = [(b("photo"), t("common.photo"), None, self.photo)] if live else []
        if self.video.recording:
            items.append((b("record"), t("common.stop_recording"), None, self.toggle_record))
        elif live:
            items.append((b("record"), t("common.record"), None, self.toggle_record))
        return items

    def draw_hint_bar(self):
        """Zellij-style strip of the buttons that matter right now."""
        sw, sh = self.screen.get_size()
        bar = pygame.Rect(0, sh - BAR_H, sw, BAR_H)
        self.panel(bar, 190)
        (mode, mode_col), items = self.hint_items()
        f = self.font_small
        img = f.render(f" {mode} ", True, (15, 18, 24))
        chip = img.get_rect(midleft=(6, bar.centery)).inflate(0, 8)
        pygame.draw.rect(self.screen, mode_col, chip)
        self.screen.blit(img, img.get_rect(center=chip.center))
        x = chip.right + 14
        mouse = pygame.mouse.get_pos()
        for btn, what, col, click in items:
            kimg = f.render(f" {btn} ", True, (15, 18, 24))
            wimg = f.render(what, True, (225, 225, 225))
            if x + kimg.get_width() + 5 + wimg.get_width() > sw - 6:
                break  # narrow window: drop the less important ones
            chip = kimg.get_rect(midleft=(x, bar.centery)).inflate(0, 6)
            whole = pygame.Rect(chip.left - 4, bar.top + 2, kimg.get_width() + 5 + wimg.get_width() + 8, BAR_H - 4)
            if click and whole.collidepoint(mouse):  # it can be clicked: light it up under the pointer
                pygame.draw.rect(self.screen, (60, 72, 96), whole, border_radius=5)
            pygame.draw.rect(self.screen, col or (200, 205, 215), chip, border_radius=4)
            self.screen.blit(kimg, kimg.get_rect(center=chip.center))
            x = self.screen.blit(wimg, wimg.get_rect(midleft=(chip.right + 5, bar.centery))).right + 16
            if click:
                self.hint_rects.append((whole, click))

    def click_hint_bar(self, pos):
        """A mouse click on the button guide does what that button does. True if it hit one."""
        if self.input_device() == "touch":
            return False  # a phone's taps come as clicks too, but it has buttons of its own
        for rect, click in self.hint_rects:
            if rect.collidepoint(pos):
                click()
                return True
        return False

    def click_emergency(self):
        """Emergency stop from the button guide takes a second click, so a stray one can't drop the drone."""
        now = time.monotonic()
        if now - self.emergency_clicked < CLICK_AGAIN:
            self.emergency_clicked = 0.0
            return self.emergency()
        self.emergency_clicked = now
        self.tello.log(t("hud.click_again_to_stop_the_motors"))

    def hand_cursor(self, on):
        """The pointing hand while the mouse is over a button in the guide."""
        if on == self.showing_hand or ANDROID:
            return
        self.showing_hand = on
        try:
            pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_HAND if on else pygame.SYSTEM_CURSOR_ARROW)
        except pygame.error:
            pass  # no system cursors here

    def draw_takeoff_hint(self):
        sw, sh = self.screen.get_size()
        device = self.input_device()
        if device == "touch":
            btn, hint = t("common.take_off"), N_("hud.tap_button_to_take_off")  # the on-screen button
        else:
            btn = pad_label(self.settings["pad"]["takeoff"]) if device == "pad" else key_label(self.settings["keys"]["takeoff"])
            hint = N_("hud.press_button_to_take_off")
        if btn == "-":
            return
        if self.taking_off:
            self.text(t("hud.taking_off_hint"), (sw // 2, sh // 2 + 110), (120, 255, 160), self.font_big, "center")
            return
        if problem := self.takeoff_problem():
            rect = self.text(t("hud.cant_take_off"), (sw // 2, sh // 2 + 110), (240, 70, 60), self.font_big, "center")
            self.text(problem[0].upper() + problem[1:], (sw // 2, rect.bottom + 6), (235, 235, 235),
                      self.font_small, "midtop")
            return
        rect = self.text(t(hint, button=btn), (sw // 2, sh // 2 + 110), (120, 255, 160),
                         self.font_big, "center")
        if warning := self.heat_warning():
            self.text(warning[0].upper() + warning[1:], (sw // 2, rect.bottom + 6), (240, 200, 60),
                      self.font_small, "midtop")
        else:
            self.text(t("hud.check_there_is_space_around_and_above"), (sw // 2, rect.bottom + 6),
                      (170, 170, 170), self.font_small, "midtop")

    def draw_connect_help(self):
        """Not connected: what to do, with a button when a drone network is in range."""
        sw, sh = self.screen.get_size()
        self.wifi_button = None
        if self.current_wifi and wifi.DRONE_NETWORK.match(self.current_wifi):
            title = t("hud.on_network_waiting_for_the_drone_to", network=self.current_wifi)
        else:
            title = t("hud.power_on_the_drone_and_connect_to_its_wi")
        self.text(title, (sw // 2, sh // 2), (220, 220, 220), anchor="center")
        y = sh // 2 + 30
        if self.drone_networks:
            keys = t("hud.key_or_button", key="C", button=pad_label("square")) if self.pad.name else "C"
            label = self.font.render(f"{t('hud.connect_to_network', network=self.drone_networks[0])} ({keys})", True, (15, 18, 24))
            rect = label.get_rect(midtop=(sw // 2, y)).inflate(28, 12)
            pygame.draw.rect(self.screen, (120, 190, 255), rect, border_radius=6)
            self.screen.blit(label, label.get_rect(center=rect.center))
            self.wifi_button = rect
            y = rect.bottom + 10
        if self.wifi_status:
            self.text(self.wifi_status, (sw // 2, y), (240, 200, 60), self.font_small, "midtop")
            y += 24
        hint = (t("hud.tap_button_for_controls", button=t("common.menu")) if self.input_device() == "touch"
                else t("hud.press_keys_for_controls", keys=self.help_keys()))
        self.text(hint, (sw // 2, y), (160, 160, 160), self.font_small, "midtop")

    def draw_update_question(self):
        """First run: a full-screen question that has to be answered (never shown while flying)."""
        sw, sh = self.screen.get_size()
        self.screen.fill((12, 14, 18))  # a screen of its own: nothing behind it shows
        cy = sh // 2
        self.text(t("hud.check_for_updates_when_the_app_opens"), (sw // 2, cy - 90), (255, 255, 255), self.font_big, "center")
        for i, line in enumerate((t("hud.tello_revived_can_ask_github_for_the"),
                                  t("hud.nothing_else_is_sent_you_can_change_this"))):
            self.text(line, (sw // 2, cy - 40 + 24 * i), (190, 190, 190), self.font_small, "center")
        device = self.input_device()
        keys = {"pad": (f" ({pad_label('cross')})", f" ({pad_label('circle')})"),
                "keys": (" (Y)", " (N)")}.get(device, ("", ""))  # touch: tap
        buttons = [("yes", self.font_big.render(t("hud.yes") + keys[0], True, (15, 18, 24))),
                   ("no", self.font_big.render(t("hud.no") + keys[1], True, (15, 18, 24)))]
        gap, pad = 40, (32, 16)
        x = sw // 2 - (sum(img.get_width() + pad[0] for _, img in buttons) + gap) // 2
        for answer, img in buttons:
            rect = pygame.Rect(x, 0, img.get_width() + pad[0], img.get_height() + pad[1])
            rect.centery = cy + 50
            pygame.draw.rect(self.screen, (120, 190, 255) if answer == "yes" else (200, 205, 215), rect, border_radius=8)
            self.screen.blit(img, img.get_rect(center=rect.center))
            self.update_buttons[answer] = rect
            x = rect.right + gap
        self.text(t("hud.choose_one_to_continue"), (sw // 2, cy + 110), (130, 130, 130), self.font_small, "center")

    def draw_firewall_help(self):
        """The drone answers commands but its telemetry and video don't get through."""
        sw, sh = self.screen.get_size()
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
        self.panel(box, 210)
        pygame.draw.rect(self.screen, (240, 70, 60), box, 3)
        self.text(t("hud.blocked_by_firewall"), (box.centerx, box.top + 12), (240, 70, 60), self.font_big, "midtop")
        for i, line in enumerate(lines):
            self.text(line, (box.centerx, box.top + 56 + 24 * i), font=self.font_small, anchor="midtop")
        self.firewall_button = None
        if button:
            keys = t("hud.key_or_button", key="F", button=pad_label("square")) if self.pad.name else "F"
            label = self.font.render(f"{t('hud.allow_it_now')} ({keys})", True, (15, 18, 24))
            rect = label.get_rect(midtop=(box.centerx, box.bottom - 76)).inflate(28, 12)
            pygame.draw.rect(self.screen, (120, 190, 255), rect, border_radius=6)
            self.screen.blit(label, label.get_rect(center=rect.center))
            self.firewall_button = rect
            note = self.firewall_status or t("hud.asks_for_administrator_permission_then")
            self.text(note, (box.centerx, rect.bottom + 8), (170, 170, 170), self.font_small, "midtop")

    def draw_land_failed(self):
        sw, sh = self.screen.get_size()
        keys, pad = self.settings["keys"], self.settings["pad"]
        stick = t("hud.right_stick") if self.settings["flight"]["move_stick"] == "left" else t("hud.left_stick")
        emergency = key_label(keys["emergency"])
        if self.pad.name:
            emergency = t("hud.key_or_button", key=emergency,
                          button=f"{pad_label(pad['emergency_1'])} + {pad_label(pad['emergency_2'])}")
        lines = [t("hud.landing_didnt_work_count_times", count=self.land_fails),
                 t("hud.fly_it_down_slowly_yourself_key_stick", key=key_label(keys["down"]), stick=stick),
                 t("hud.then_when_its_just_above_the_ground"),
                 t("hud.stop_the_motors_with_emergency_keys", keys=emergency)]
        box = pygame.Rect(0, 0, min(sw - 20, 640), 70 + 24 * len(lines))
        box.midtop = (sw // 2, 200)  # below the flight data panel
        self.panel(box, 200)
        pygame.draw.rect(self.screen, (240, 70, 60), box, 3)
        self.text(t("hud.landing_failed"), (box.centerx, box.top + 12), (240, 70, 60), self.font_big, "midtop")
        for i, line in enumerate(lines):
            self.text(line, (box.centerx, box.top + 56 + 24 * i), font=self.font_small, anchor="midtop")

    def stick_pair(self, side):
        """(x, y) the HUD shows for a physical stick."""
        roll, pitch, throttle, yaw = self.sticks
        return (roll, pitch) if self.settings["flight"]["move_stick"] == side else (yaw, throttle)

    def help_keys(self):
        k = key_label(self.settings["keys"]["help"])
        menu = self.settings["pad"]["menu"]
        return t("hud.key_or_button", key=k, button=pad_label(menu)) if self.pad.name and menu else k

    def draw_top_bar(self, blink, now):
        drone, st = self.tello, self.tello.state
        sw = self.screen.get_width()
        self.panel(pygame.Rect(0, 0, sw, 34))
        x = 10
        if drone.connected:
            x = self.dot_text("LINK", x, (90, 220, 120)).right + 18
            bat = int(st.get("bat", 0))
            low = self.settings["power"]["low_battery_warning"]
            col = (90, 220, 120) if bat > 2 * low else (240, 200, 60) if bat > low else (240, 70, 60)
            label = f"BAT {bat}%"
            if (minutes := self.flight_minutes_left()) is not None:
                label += f" {battery.describe(minutes)}"
            x = self.text(label, (x, 7), col).right + 18
            if drone.wifi is not None:
                col = (90, 220, 120) if drone.wifi > 60 else (240, 200, 60) if drone.wifi > 30 else (240, 70, 60)
                x = self.text(f"WIFI {drone.wifi}", (x, 7), col).right + 18
            tm = int(st.get("time", 0))
            x = self.text(f"FLT {tm // 60}:{tm % 60:02d}", (x, 7)).right + 18
            temp = (st.get("templ", 0) + st.get("temph", 0)) / 2
            self.text(f"{temp:.0f}°C", (x, 7), (240, 70, 60) if temp > HOT_TEMP else (235, 235, 235))
        elif drone.blocked:
            self.dot_text(t("hud.blocked_by_firewall"), x, (240, 70, 60), filled=blink)
        else:
            self.dot_text(t("hud.searching_for_tello"), x, (240, 200, 60), filled=blink)
        right = sw - 10
        right = self.text(t(SPEED_LABELS[self.speed_idx]).upper(), (right, 7), (120, 190, 255),
                          anchor="topright").left - 18
        device = t("hud.touch") if self.input_device() == "touch" else self.pad.name or t("hud.keyboard")
        right = self.text(device, (right, 7), (180, 180, 180), self.font_small,
                          "topright").left - 18
        if self.video.recording:
            secs = int(now - self.video.rec_start)
            rect = self.text(f"REC {secs // 60}:{secs % 60:02d}", (right, 7), (240, 70, 60), anchor="topright")
            if blink:
                r = self.font.get_height() // 4
                pygame.draw.circle(self.screen, (240, 70, 60), (rect.left - r - 6, rect.centery), r)

    def draw_attitude(self, center, st):
        cx, cy = center
        roll = math.radians(st.get("roll", 0))
        dy = -st.get("pitch", 0) * 4
        dx, ddy = math.cos(roll) * 110, -math.sin(roll) * 110
        col = (120, 255, 160)
        for gap in (-1, 1):  # horizon in two halves around the centre
            pygame.draw.line(self.screen, col, (cx + gap * dx * 0.35, cy + dy + gap * ddy * 0.35),
                             (cx + gap * dx, cy + dy + gap * ddy), 2)
        pygame.draw.lines(self.screen, (255, 255, 255), False,
                          [(cx - 34, cy), (cx - 12, cy), (cx, cy + 8), (cx + 12, cy), (cx + 34, cy)], 2)

    def draw_stick(self, center, x, y):
        r = pygame.Rect(0, 0, 90, 90)
        r.center = center
        self.panel(r, 110)
        pygame.draw.rect(self.screen, (120, 120, 120), r, 1)
        pygame.draw.line(self.screen, (80, 80, 80), r.midleft, r.midright)
        pygame.draw.line(self.screen, (80, 80, 80), r.midtop, r.midbottom)
        pygame.draw.circle(self.screen, (120, 190, 255), (center[0] + x * 40, center[1] - y * 40), 7)
