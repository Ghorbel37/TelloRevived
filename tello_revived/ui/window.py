"""The window: its size, fullscreen, the fonts, and drawing text and panels on it."""

import pygame

from tello_revived.config.paths import ANDROID, ICON_PATH
from tello_revived.ui.theme import MONO, TEXT


class Window:
    def __init__(self):
        pygame.display.set_caption("Tello Revived")
        try:
            pygame.display.set_icon(pygame.image.load(str(ICON_PATH)))
        except (pygame.error, FileNotFoundError):
            pass
        self.windowed_size = (960, 720)
        if ANDROID:
            self.screen = self._phone_screen()
        else:
            self.screen = pygame.display.set_mode(self.windowed_size, pygame.RESIZABLE)
        self.fullscreen = ANDROID
        self.minimized = False  # nothing is drawn while the window is minimised
        self.font = pygame.font.SysFont(MONO, 18, bold=True)
        self.font_big = pygame.font.SysFont(MONO, 30, bold=True)
        self.font_small = pygame.font.SysFont(MONO, 15)
        self.font_tiny = pygame.font.SysFont(MONO, 12)

    # ---- size --------------------------------------------------------------

    @staticmethod
    def _phone_screen(current=None):
        """Android: the whole screen, in landscape, drawn at half its resolution and scaled up, so the
        HUD (laid out for a computer screen) is readable on a phone. Keeps current if it fits."""
        w, h = pygame.display.get_desktop_sizes()[0]
        size = (max(w, h) // 2, min(w, h) // 2)
        if current and current.get_size() == size:
            return current
        return pygame.display.set_mode(size, pygame.FULLSCREEN | pygame.SCALED)

    def phone_turned(self):
        """Android: turned or resized. The old surface points at the old buffer, so drawing on it crashes."""
        self.screen = self._phone_screen(self.screen)

    def toggle_fullscreen(self):
        if ANDROID:
            return  # always the whole screen
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            self.windowed_size = self.screen.get_size()
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            self.screen = pygame.display.set_mode(self.windowed_size, pygame.RESIZABLE)

    # ---- drawing -----------------------------------------------------------

    def text(self, s, pos, color=TEXT, font=None, anchor="topleft"):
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
