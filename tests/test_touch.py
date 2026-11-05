"""The on-screen sticks and buttons used on phones."""

import pygame
from conftest import connect, screen_text, wait_until
from tello_revived.i18n import t


def finger(app, kind, x, y, finger_id=1):
    """A finger event at (x, y) in 0..1 of the screen, as the app's event loop passes it on."""
    app.last_input = "touch"
    app.touch.handle(pygame.event.Event(kind, x=x, y=y, finger_id=finger_id, dx=0, dy=0, pressure=1))


def tap_button(app, name, hold=0.0):
    rect = app.touch.buttons()[name][0]
    sw, sh = app.screen.get_size()
    x, y = rect.centerx / sw, rect.centery / sh
    finger(app, pygame.FINGERDOWN, x, y, finger_id=9)
    wait_until(app, lambda: False, timeout=hold)
    finger(app, pygame.FINGERUP, x, y, finger_id=9)


def test_left_stick_moves_and_right_stick_climbs_and_turns(app):
    connect(app)
    finger(app, pygame.FINGERDOWN, 0.25, 0.6, finger_id=1)
    finger(app, pygame.FINGERMOTION, 0.4, 0.6, finger_id=1)  # dragged right: full stick
    finger(app, pygame.FINGERDOWN, 0.75, 0.6, finger_id=2)
    finger(app, pygame.FINGERMOTION, 0.75, 0.35, finger_id=2)  # dragged up: full stick
    app.read_sticks()
    roll, pitch, throttle, yaw = app.sticks
    assert roll > 0.9 and abs(pitch) < 0.05
    assert throttle > 0.9 and abs(yaw) < 0.05
    finger(app, pygame.FINGERUP, 0.4, 0.6, finger_id=1)
    finger(app, pygame.FINGERUP, 0.75, 0.35, finger_id=2)
    app.read_sticks()
    assert app.sticks == (0.0, 0.0, 0.0, 0.0)  # let go: hovers


def test_take_off_button_takes_off_then_lands(app):
    connect(app)
    assert t(app.touch.buttons()["takeoff"][1]) == "Take off"
    tap_button(app, "takeoff")
    assert wait_until(app, lambda: "takeoff" in app.fake.received)
    app.fake.state.update(h=100, tof=100)
    assert wait_until(app, lambda: app.tello.flying and not app.taking_off)
    assert t(app.touch.buttons()["takeoff"][1]) == "Land"
    tap_button(app, "takeoff")
    assert wait_until(app, lambda: "land" in app.fake.received)


def test_emergency_needs_a_hold(app):
    connect(app)
    tap_button(app, "emergency")  # a brush: nothing
    assert "emergency" not in app.fake.received
    tap_button(app, "emergency", hold=0.8)
    assert wait_until(app, lambda: "emergency" in app.fake.received)


def test_a_click_or_tap_outside_the_settings_window_closes_it(app):
    app.menu.open("HUD")
    app.draw_hud(app.draw_video())  # where the window is drawn
    click = lambda pos: app.menu.handle_mouse(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))
    click(app.menu.box.center)
    assert app.menu.is_open  # inside: stays open
    click((app.menu.box.right + 5, app.menu.box.centery))
    assert not app.menu.is_open
    app.menu.open("HUD")
    app.draw_hud(app.draw_video())
    click(app.menu.close_rect.center)  # the X in the corner
    assert not app.menu.is_open


def test_touch_shows_no_gamepad_or_key_names(app):
    connect(app)
    app.last_input = "touch"
    text = screen_text(app)
    assert "Tap Take off to take off" in text
    assert app.hint_items()[1] == []  # the buttons are on screen instead of in the guide
    app.ask_about_updates = True
    app.draw_hud(app.draw_video())
    labels = screen_text(app)
    assert "(Cross)" not in labels and "(Y)" not in labels
