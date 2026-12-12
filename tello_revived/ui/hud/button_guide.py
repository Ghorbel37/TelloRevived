"""The button guide at the bottom: the buttons that matter right now, which can be clicked too."""

import time

import pygame

from tello_revived.config.paths import ANDROID
from tello_revived.core.flight import DIRECTIONS
from tello_revived.i18n import N_, t
from tello_revived.input.controls import SPEED_LABELS
from tello_revived.input.labels import key_label, pad_label
from tello_revived.system import firewall
from tello_revived.ui.theme import ACCENT, DIM, GREEN, KEY, ON_KEY, YELLOW

BAR_H = 30  # height of the bar
CLICK_AGAIN = 1.5  # seconds: clicking Emergency stop needs a second click within this


class ButtonGuide:
    def __init__(self, app):
        self.app = app
        self.window = app.window
        self.settings = app.settings
        self.tello = app.tello
        self.flight = app.flight
        self.camera = app.camera
        self.connection = app.connection
        self.controls = app.controls
        self.rects = []  # [(rect, click)]: the buttons drawn, for mouse clicks
        self.showing_hand = False  # the mouse pointer is a hand (over one of them)
        self.emergency_clicked = 0.0  # when Emergency stop was first clicked

    def items(self):
        """(mode, [(button, what, colour, click)]) for the bottom bar, most important first.

        click is what a mouse click on that button does (None: nothing, like the hold-to-flip one)."""
        drone, keys, pad = self.tello, self.settings["keys"], self.settings["pad"]
        k = lambda a: key_label(keys[a]) if keys[a] is not None else None
        p = lambda a: pad_label(pad[a]) if pad[a] else None
        on_pad = self.controls.device() == "pad"
        b = p if on_pad else k
        red, amber = (240, 90, 80), YELLOW
        if on_pad:
            emergency = f"{p('emergency_1')} + {p('emergency_2')}" if pad["emergency_1"] and pad["emergency_2"] else None
            speed = p("speed")
            help_items = [(p("menu"), t("hud.help_settings"), None, self.app.menu.toggle_help)]
        else:
            emergency = k("emergency")
            speed = " ".join(filter(None, (k("speed_slow"), k("speed_normal"), k("speed_fast")))) or k("speed")
            help_items = [(k("help"), t("common.help"), None, self.app.menu.toggle_help),
                          (k("settings"), t("common.settings"), None, self.app.menu.toggle_settings)]
        autopilot = (b("autopilot"), t("menu.missions"), None, self.app.menu.toggle_missions)
        stop = (emergency, t("hud.emergency_stop"), red, self.click_emergency)
        quit_item = (k("quit"), t("common.quit"), None, lambda: pygame.event.post(pygame.event.Event(pygame.QUIT)))

        if drone.flying and (flip := self.controls.flip_held()):
            if flip == "pad":
                dirs = [("↑", N_("common.forward")), ("↓", N_("common.back")), ("←", N_("common.left")), ("→", N_("common.right"))]
                items = [(f"D-pad {arrow}", t("common.flip_direction", direction=t(what)), amber, None) for arrow, what in dirs]
            else:  # "forward" -> "f" and so on: the letter flip() takes
                items = [(k(a), t("common.flip_direction", direction=t(DIRECTIONS[a])), amber,
                          lambda d=a[0]: self.flight.flip(d)) for a in DIRECTIONS]
            bat = drone.state.get("bat", 0)
            items.append(("!", t("hud.needs_50_battery") if bat > 50 else
                          t("hud.battery_battery_too_low_to_flip", battery=f"{bat:.0f}"), red, None))
            mode = (t("hud.mode_flip"), amber)
        elif self.app.missions.current:
            stick = t("hud.any_stick") if on_pad else t("hud.any_move_key")
            items = [(stick, t("hud.stop_mission"), amber, lambda: self.app.missions.stop(t("hud.reason_stopped_by_you"))),
                     (b("land"), t("common.land"), None, self.flight.land), stop, autopilot]
            mode = (t("hud.mode_mission"), amber)
        elif drone.flying or self.flight.taking_off:
            items = []
            if self.flight.landing or self.flight.land_failed:
                items.append(stop)
            items += [(b("land"), t("common.land"), None, self.flight.land),
                      (speed, t("common.speed_value", speed=t(SPEED_LABELS[self.controls.speed_idx])), None, self.controls.cycle_speed),
                      autopilot,
                      *self.camera_items(b),
                      (b("flip"), t("hud.hold_flips"), None, None)]
            if self.settings["drone"]["model"] in ("edu", "tt"):
                items.append((b("camera"), t("hud.front_camera") if self.camera.down else t("hud.down_camera"), None,
                              self.camera.switch))
            items += help_items
            mode = ((t("hud.mode_landing"), amber) if self.flight.landing else (t("hud.mode_taking_off"), amber) if not drone.flying
                    else (t("hud.mode_flying"), GREEN))
        elif drone.connected:
            items = [(b("takeoff"), t("common.take_off"), None, self.flight.takeoff),
                     (b("throw"), t("common.throw_go"), None, self.flight.throw_and_go),
                     *self.camera_items(b), autopilot] + help_items
            mode = (t("hud.mode_ready"), ACCENT)
        elif drone.blocked:
            allow = (pad_label("square") if on_pad else "F") if firewall.can_allow() else None
            items = [(allow, t("hud.allow_through_firewall"), None, self.connection.allow_firewall)] + help_items + [quit_item]
            mode = (t("hud.mode_blocked"), red)
        else:
            items = help_items + [quit_item]
            if self.connection.drone_networks:
                items.insert(0, (pad_label("square") if on_pad else "C",
                                 t("hud.connect_to_network", network=self.connection.drone_networks[0]), None, self.connection.connect_wifi))
            mode = (t("hud.mode_offline"), DIM)
        if self.controls.device() == "touch":
            return mode, []  # the buttons are on screen themselves
        return mode, [item for item in items if item[0] and item[0] != "-"]

    def camera_items(self, b):
        """Photo / record buttons, only while there is a picture (stop is always offered)."""
        live = self.camera.live()
        items = [(b("photo"), t("common.photo"), None, self.camera.photo)] if live else []
        if self.app.video.recording:
            items.append((b("record"), t("common.stop_recording"), None, self.camera.toggle_record))
        elif live:
            items.append((b("record"), t("common.record"), None, self.camera.toggle_record))
        return items

    def draw(self):
        """Zellij-style strip of the buttons that matter right now."""
        sw, sh = self.window.screen.get_size()
        bar = pygame.Rect(0, sh - BAR_H, sw, BAR_H)
        self.window.panel(bar, 190)
        (mode, mode_col), items = self.items()
        f = self.window.font_small
        img = f.render(f" {mode} ", True, ON_KEY)
        chip = img.get_rect(midleft=(6, bar.centery)).inflate(0, 8)
        pygame.draw.rect(self.window.screen, mode_col, chip)
        self.window.screen.blit(img, img.get_rect(center=chip.center))
        x = chip.right + 14
        mouse = pygame.mouse.get_pos()
        for btn, what, col, click in items:
            kimg = f.render(f" {btn} ", True, ON_KEY)
            wimg = f.render(what, True, (225, 225, 225))
            if x + kimg.get_width() + 5 + wimg.get_width() > sw - 6:
                break  # narrow window: drop the less important ones
            chip = kimg.get_rect(midleft=(x, bar.centery)).inflate(0, 6)
            whole = pygame.Rect(chip.left - 4, bar.top + 2, kimg.get_width() + 5 + wimg.get_width() + 8, BAR_H - 4)
            if click and whole.collidepoint(mouse):  # it can be clicked: light it up under the pointer
                pygame.draw.rect(self.window.screen, (60, 72, 96), whole, border_radius=5)
            pygame.draw.rect(self.window.screen, col or KEY, chip, border_radius=4)
            self.window.screen.blit(kimg, kimg.get_rect(center=chip.center))
            x = self.window.screen.blit(wimg, wimg.get_rect(midleft=(chip.right + 5, bar.centery))).right + 16
            if click:
                self.rects.append((whole, click))

    def click(self, pos):
        """A mouse click does what that button does. True if it hit one."""
        if self.controls.device() == "touch":
            return False  # a phone's taps come as clicks too, but it has buttons of its own
        for rect, click in self.rects:
            if rect.collidepoint(pos):
                click()
                return True
        return False

    def click_emergency(self):
        """Emergency stop takes a second click, so a stray one can't drop the drone."""
        now = time.monotonic()
        if now - self.emergency_clicked < CLICK_AGAIN:
            self.emergency_clicked = 0.0
            return self.flight.emergency()
        self.emergency_clicked = now
        self.tello.log(t("hud.click_again_to_stop_the_motors"))

    def hand_cursor(self, on):
        """The pointing hand while the mouse is over a button."""
        if on == self.showing_hand or ANDROID:
            return
        self.showing_hand = on
        try:
            pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_HAND if on else pygame.SYSTEM_CURSOR_ARROW)
        except pygame.error:
            pass  # no system cursors here
