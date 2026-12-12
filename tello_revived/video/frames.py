"""Decoded frames as pygame pictures."""

import pygame


def rgb_surface(size, pitch, data):
    """A surface for a decoded frame, whose rows FFmpeg may pad to pitch bytes."""
    if pitch == size[0] * 3:
        return pygame.image.frombuffer(data, size, "RGB")
    if getattr(pygame, "IS_CE", False):  # only pygame-ce takes the row length (Android has pygame)
        return pygame.image.frombuffer(data, size, "RGB", pitch)
    row = size[0] * 3
    return pygame.image.frombuffer(b"".join(data[y * pitch:y * pitch + row] for y in range(size[1])), size, "RGB")
