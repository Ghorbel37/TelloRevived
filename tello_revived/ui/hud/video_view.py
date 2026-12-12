"""The drone's video, filling the flight screen."""

import pygame

from tello_revived.ui.theme import BACKGROUND
from tello_revived.video.frames import rgb_surface
from tello_revived.video.stream import clock

STALE_VIDEO = 1.0  # seconds without frames before the last picture is dropped


class VideoView:
    def __init__(self, app):
        self.window = app.window
        self.tello = app.tello
        self.video = app.video
        self.surface = None  # the video frame on screen (already scaled to the window)
        self.shown_id = -1
        self.delay = None  # seconds from a video packet arriving to its frame on screen

    def draw(self):
        """Draws the latest frame. Returns where it is: the whole window when there is no video."""
        with self.video.lock:
            frame, fid, native = self.video.frame, self.video.frame_id, self.video.native_size
        sw, sh = self.window.screen.get_size()
        if native:  # the video thread scales the next frames to fit the window
            k = min(sw / native[0], sh / native[1])
            self.video.display_size = (max(2, int(native[0] * k)), max(2, int(native[1] * k)))
        if frame and fid != self.shown_id:
            self.surface = rgb_surface(*frame)
            self.shown_id = fid
            # the app's part of the video delay: packet received -> on screen (smoothed)
            delay = clock() - self.video.frame_received
            self.delay = delay if self.delay is None else 0.9 * self.delay + 0.1 * delay
        self.window.screen.fill(BACKGROUND)
        if self.surface and (not self.tello.want_video()
                             or self.video.frame_age() > STALE_VIDEO):
            # stream stopped or link dropped: forget the old picture, so it doesn't flash up at the
            # next takeoff (a new frame replaces it as soon as one arrives)
            self.surface = None
        if not self.surface:
            return pygame.Rect(0, 0, sw, sh)
        picture = self.surface
        if self.video.display_size and picture.get_size() != self.video.display_size:
            # the window was just resized: stretch this frame until a correctly sized one arrives
            picture = pygame.transform.scale(picture, self.video.display_size)
        rect = picture.get_rect(center=(sw // 2, sh // 2))
        self.window.screen.blit(picture, rect)
        return rect
