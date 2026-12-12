"""The Autopilot page's shortcut, and clicking the buttons in the guide at the bottom."""

import pygame
from conftest import connect, messages, wait_until

from tello_revived.ui.menu.pages import TABS


def fly(app):
    connect(app)
    app.fake.state.update(h=100, tof=100)
    assert wait_until(app, lambda: app.tello.flying and not app.flight.taking_off)


def press(app, scancode):
    app.controls.on_key(pygame.event.Event(pygame.KEYDOWN, key=0, scancode=scancode, mod=0, unicode=""))


def click_on(app, label):
    """Click the button in the guide that says label, where the last frame drew it."""
    app.hud.draw()
    click = next(item[3] for item in app.hud.guide.items()[1] if item[1] == label)
    rect = next(rect for rect, fn in app.hud.guide.rects if fn == click)
    assert app.hud.guide.click(rect.center)


def on_autopilot_page(app):
    return app.menu.is_open and TABS[app.menu.tab] == "Autopilot"


def test_n_opens_the_autopilot_page_and_closes_it(app):
    fly(app)
    press(app, pygame.KSCAN_N)
    assert on_autopilot_page(app)
    press(app, pygame.KSCAN_N)
    assert not app.menu.is_open
    app.menu.open("Help")
    press(app, pygame.KSCAN_N)  # from another page: goes to it
    assert on_autopilot_page(app)


def test_r2_opens_the_autopilot_page(app):
    fly(app)
    app.controls.on_pad_button("r2")
    assert on_autopilot_page(app)
    app.controls.on_pad_button("r2")
    assert not app.menu.is_open


def test_the_guide_offers_autopilot_while_flying_and_a_click_opens_it(app):
    fly(app)
    assert ("N", "Autopilot") in [item[:2] for item in app.hud.guide.items()[1]]
    click_on(app, "Autopilot")
    assert on_autopilot_page(app)


def test_clicking_land_in_the_guide_lands(app):
    fly(app)
    click_on(app, "Land")
    assert wait_until(app, lambda: "land" in app.fake.received)


def test_clicking_help_in_the_guide_opens_help(app):
    connect(app)
    click_on(app, "Help")
    assert app.menu.is_open and TABS[app.menu.tab] == "Help"


def test_emergency_stop_needs_a_second_click(app):
    fly(app)
    app.flight.land_failed = True  # the guide offers the emergency stop then
    click_on(app, "EMERGENCY stop")
    assert "emergency" not in app.fake.received
    assert "Click Emergency stop again to cut the motors" in messages(app)
    click_on(app, "EMERGENCY stop")
    assert wait_until(app, lambda: "emergency" in app.fake.received)


def test_a_click_outside_the_buttons_does_nothing(app):
    fly(app)
    app.hud.draw()
    assert app.hud.guide.rects
    assert not app.hud.guide.click((app.window.screen.get_width() // 2, 100))  # the middle of the video
    assert not app.menu.is_open


def test_taps_on_a_phone_dont_hit_the_guide(app):
    fly(app)
    app.hud.draw()
    rect = app.hud.guide.rects[0][0]
    app.controls.last_input = "touch"  # the phone's own buttons are used instead
    assert not app.hud.guide.click(rect.center)
    assert not app.menu.is_open
