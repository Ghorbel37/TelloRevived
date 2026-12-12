"""Tello Revived: fly a Ryze/DJI Tello from a computer with a gamepad or the keyboard."""

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")  # before any module imports pygame
# the window's class on Linux, so the dock matches it to the applications-menu entry (system/desktop_entry.py)
os.environ.setdefault("SDL_VIDEO_X11_WMCLASS", "tello-revived")
os.environ.setdefault("SDL_VIDEO_WAYLAND_WMCLASS", "tello-revived")
# Android: SDL would offer the phone's tilt sensor as a joystick, which would fly the drone
os.environ.setdefault("SDL_ACCELEROMETER_AS_JOYSTICK", "0")

VERSION = "0.12.2"
REPO_URL = "https://github.com/Ghorbel37/TelloRevived"
