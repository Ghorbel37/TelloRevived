"""The flight screen: puts together the video, instruments, button guide and notices."""

import time

import pygame

from tello_revived.i18n import t
from tello_revived.ui.hud.button_guide import BAR_H, ButtonGuide
from tello_revived.ui.hud.instruments import Instruments
from tello_revived.ui.hud.notices import Notices
from tello_revived.ui.hud.video_view import VideoView
from tello_revived.ui.theme import RED, YELLOW


class Hud:
    def __init__(self, app):
        self.app = app
        self.window = app.window
        self.settings = app.settings
        self.tello = app.tello
        self.video = VideoView(app)
        self.instruments = Instruments(app)
        self.guide = ButtonGuide(app)
        self.notices = Notices(app)

    def draw(self):
        """One frame of everything, the menu included."""
        app, drone, hud = self.app, self.tello, self.settings["hud"]
        instruments, notices = self.instruments, self.notices
        sw, sh = self.window.screen.get_size()
        area = self.video.draw()
        now = time.monotonic()
        blink = int(now * 2) % 2 == 0

        if hud["top_bar"]:
            instruments.draw_top_bar(blink, now)
        if drone.connected:
            self.draw_connected(area, blink)
        elif drone.blocked:
            notices.draw_firewall_help()
        else:
            notices.draw_connect_help()

        bar = BAR_H if hud["hint_bar"] and not app.menu.is_open else 0
        touch = app.controls.device() == "touch"
        if hud["sticks"] and not touch:  # with touch, the sticks are drawn where the fingers are
            instruments.draw_sticks(bar)
        if bar and drone.connected and not drone.flying and not app.flight.landing:
            notices.draw_takeoff_hint()
        if status := app.missions.status():
            self.window.text(status, (sw // 2, sh // 2 + 110), YELLOW, self.window.font, "center")
        if hud["messages"]:
            notices.draw_messages(bar)
        if app.flight.land_failed and drone.flying:
            notices.draw_land_failed()
        if touch and not app.menu.is_open and not app.updates.question_open():
            app.touch.draw()

        self.guide.rects = []
        if app.menu.is_open:
            app.menu.draw()
        elif bar:
            self.guide.draw()
        self.guide.hand_cursor(not touch and any(r.collidepoint(pygame.mouse.get_pos()) for r, _ in self.guide.rects))

        notices.update_buttons = {}
        if app.updates.question_open():  # on top of everything, until it's answered
            notices.draw_update_question()

    def draw_connected(self, area, blink):
        """The instruments that need the drone's telemetry. area: where the video is."""
        hud, st = self.settings["hud"], self.tello.state
        self.notices.draw_no_video()
        if hud["attitude"]:
            self.instruments.draw_attitude(area.center, st)
        if hud["flight_data"]:
            self.instruments.draw_flight_data(st)
        if hud["heading"]:
            self.instruments.draw_heading(st)
        if st.get("bat", 100) <= self.settings["power"]["low_battery_warning"] and blink:
            self.window.text(t("hud.low_battery_land"), (self.window.screen.get_width() // 2, 80), RED,
                             self.window.font_big, "midtop")
        if hud["video_fps"] and self.app.video.fps:
            self.instruments.draw_video_rate(self.video.delay)

    def click(self, ev):
        """A mouse click on the flight screen (the menu handles its own)."""
        if self.app.updates.question_open():
            self.notices.click_update_question(ev)
        elif ev.button == 1 and self.guide.click(ev.pos):
            pass  # a button in the guide at the bottom
        else:
            self.notices.click(ev)
