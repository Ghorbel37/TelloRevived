"""Draw the Tello Revived logo (assets/logo.png), window icon (icon.png) and app icons (icon.ico, icon.icns)
Android loading screen (presplash.png) and Android icon layers (android/res).

    uv run python assets/make_logo.py
"""

import math
import os
import struct
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

HERE = Path(__file__).resolve().parent
S = 2048  # drawn large, then scaled down for smooth edges

BG_TOP, BG_BOTTOM = (22, 34, 58), (10, 14, 24)
ACCENT = (120, 190, 255)
WHITE = (240, 244, 250)
GREEN = (120, 255, 160)


def gradient(size):
    """The logo's background: a square with a vertical gradient."""
    grad = pygame.Surface((size, size), pygame.SRCALPHA)
    for y in range(size):
        t = y / size
        grad.fill([int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)] + [255], (0, y, size, 1))
    return grad


def draw(background=True, mono=False):
    """The logo, S x S. Without background: just the drone and horizon, for Android's adaptive icon.
    mono: everything white, with the camera and light cut out (Android's themed icon only keeps
    the shape)."""
    white, accent, green, dark = WHITE, ACCENT, GREEN, BG_TOP
    if mono:
        white = accent = green = (255, 255, 255)
        dark = (0, 0, 0, 0)
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    if background:
        # rounded square with a vertical gradient
        grad = gradient(S)
        mask = pygame.Surface((S, S), pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, S, S), border_radius=S // 5)
        grad.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        surf.blit(grad, (0, 0))

    c = S // 2
    # HUD horizon line behind the drone, tilted a little
    tilt = math.radians(-8)
    dx, dy = math.cos(tilt), math.sin(tilt)
    for side in (-1, 1):
        a = (c + side * dx * S * 0.30, c + 0.17 * S + side * dy * S * 0.30)
        b = (c + side * dx * S * 0.43, c + 0.17 * S + side * dy * S * 0.43)
        pygame.draw.line(surf, green, a, b, S // 64)

    # quadcopter, top view
    arm = S * 0.25
    rotor_r = S * 0.13
    for ang in (45, 135, 225, 315):
        r = math.radians(ang)
        end = (c + math.cos(r) * arm, c + math.sin(r) * arm * 0.82)
        pygame.draw.line(surf, white, (c, c), end, S // 26)
        pygame.draw.circle(surf, accent, end, rotor_r, S // 48)
        pygame.draw.circle(surf, white, end, S // 40)
        # motion blur blades
        for k in range(2):
            b = r + k * math.pi / 2 + 0.4
            p1 = (end[0] + math.cos(b) * rotor_r * 0.75, end[1] + math.sin(b) * rotor_r * 0.75)
            p2 = (end[0] - math.cos(b) * rotor_r * 0.75, end[1] - math.sin(b) * rotor_r * 0.75)
            pygame.draw.line(surf, (*accent, 140), p1, p2, S // 90)
    body = pygame.Rect(0, 0, S * 0.24, S * 0.30)
    body.center = (c, c)
    pygame.draw.rect(surf, white, body, border_radius=int(S * 0.06))
    cam = pygame.Rect(0, 0, S * 0.10, S * 0.05)
    cam.midtop = (c, body.top + S * 0.025)
    pygame.draw.rect(surf, dark, cam, border_radius=int(S * 0.02))
    pygame.draw.circle(surf, dark if mono else accent, cam.center, S * 0.016)
    pygame.draw.circle(surf, dark if mono else green, (c, body.bottom - S * 0.05), S * 0.018)
    return surf


def png_bytes(big, size):
    """The logo scaled to size x size, as PNG file bytes."""
    path = HERE / f".tmp_{size}.png"
    pygame.image.save(pygame.transform.smoothscale(big, (size, size)), str(path))
    data = path.read_bytes()
    path.unlink()
    return data


def write_ico(big, path, sizes=(16, 24, 32, 48, 64, 128, 256)):
    """Windows icon: an ICO directory whose entries are PNG images (supported since Vista)."""
    images = [png_bytes(big, s) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(images))  # reserved, type 1 = icon, image count
    offset = 6 + 16 * len(images)
    for s, data in zip(sizes, images):
        # width, height (0 means 256), colours, reserved, planes, bits per pixel, size, offset
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(out + b"".join(images))


def write_icns(big, path):
    """macOS icon: an ICNS container of PNG images, one per icon type."""
    types = {"icp4": 16, "icp5": 32, "icp6": 64, "ic07": 128, "ic08": 256, "ic09": 512, "ic10": 1024}
    body = b"".join(kind.encode() + struct.pack(">I", 8 + len(data)) + data
                    for kind, data in ((k, png_bytes(big, s)) for k, s in types.items()))
    path.write_bytes(b"icns" + struct.pack(">I", 8 + len(body)) + body)


def write_presplash(big, path, size=1536, logo=512):
    """Android loading screen: the logo in the middle of a square in the screen's background colour.

    Android scales the square to the screen's height, so the logo fills about a third of it, and
    android.presplash_color (buildozer.spec) fills the rest of the screen with the same colour.
    """
    surf = pygame.Surface((size, size))
    surf.fill(BG_BOTTOM)
    surf.blit(pygame.transform.smoothscale(big, (logo, logo)), ((size - logo) // 2, (size - logo) // 2))
    pygame.image.save(surf, str(path))


def write_adaptive_icon(res, size=432):
    """Android 8+ app icon in layers, so it fills whatever shape the launcher cuts (a circle on a
    Pixel) instead of showing the square logo inside a white circle. The layers are 108dp; the
    launcher shows about the middle 72dp and only the middle 66dp circle is safe, so the drone is
    drawn at 70dp, which keeps its farthest point (the horizon's ends) about 31dp from the centre.
    The monochrome layer is the drone's shape, for Android 13+ themed icons."""
    folder = res / "mipmap-xxxhdpi"  # 108dp at 4x; Android scales it for the other densities
    folder.mkdir(parents=True, exist_ok=True)
    inner = round(size * 70 / 108)
    for name, mono in (("icon_foreground", False), ("icon_monochrome", True)):
        layer = pygame.Surface((size, size), pygame.SRCALPHA)
        drone = pygame.transform.smoothscale(draw(background=False, mono=mono), (inner, inner))
        layer.blit(drone, ((size - inner) // 2, (size - inner) // 2))
        pygame.image.save(layer, str(folder / f"{name}.png"))
    pygame.image.save(gradient(size), str(folder / "icon_background.png"))


def main():
    pygame.init()
    big = draw()
    pygame.image.save(pygame.transform.smoothscale(big, (512, 512)), str(HERE / "logo.png"))
    pygame.image.save(pygame.transform.smoothscale(big, (64, 64)), str(HERE / "icon.png"))
    write_ico(big, HERE / "icon.ico")  # used by the Windows build
    write_icns(big, HERE / "icon.icns")  # used by the macOS build
    write_presplash(big, HERE / "presplash.png")  # used by the Android build
    write_adaptive_icon(HERE.parent / "android" / "res")  # and these, with android/res/mipmap-anydpi-v26/icon.xml
    print("wrote logo.png, icon.png, icon.ico, icon.icns, presplash.png and the Android icon layers")


if __name__ == "__main__":
    main()
