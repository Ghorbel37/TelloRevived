# How the code is laid out

| File | What it does |
|---|---|
| `tello_revived/app.py` | The app: the window, shared state, settings changes and the main loop |
| `tello_revived/controls.py` | What each key and gamepad button does, and turning the sticks into `rc` commands |
| `tello_revived/camera.py` | Photos, recordings, the photos and videos folder, the EDU / TT downward camera |
| `tello_revived/connection.py` | Finding and joining the drone's Wi-Fi (and rejoining it mid-flight), the firewall prompt |
| `tello_revived/updates.py` | Checking GitHub for a newer release, and the first-run question about it |
| `tello_revived/flight.py` | Take off, throw & go, landing and the landing watch, flips, emergency stop, auto-land |
| `tello_revived/missions.py` | The autopilot's routes (missions in the code): reading the text files, and flying them step by step |
| `tello_revived/hud.py` | Everything drawn during flight: video, flight data, button guide, warnings |
| `tello_revived/menu.py` | Help and settings screen: opening, editing settings, keyboard / gamepad / mouse input |
| `tello_revived/menu_pages.py` | The rows on each of its pages, and the one-line hint for each setting |
| `tello_revived/menu_drawing.py` | Drawing it: tabs, rows, the button guide and flight graphs |
| `tello_revived/drone.py` | The link to the drone: commands, replies, telemetry and keep-alive |
| `tello_revived/video.py` | Receiving, decoding and recording the video |
| `tello_revived/video_process.py` | Android: the same, in a child process, so drawing can't hold the video up |
| `tello_revived/gamepad.py` | Gamepad input |
| `tello_revived/settings.py` | Defaults, `config.json` loading and saving, the help table |
| `tello_revived/labels.py` | Key names (for the keyboard layout in use) and button names |
| `tello_revived/paths.py` | Where settings, media and assets are |
| `tello_revived/i18n.py` | Translations: `t()`, the language files in `locales/` ([translations.md](translations.md)) |
| `tello_revived/cli.py` | Command line: `--joytest`, `--selftest`, `--version` |
| `assets/make_logo.py` | Draws the logo, the window icon and the app icons (`.ico`, `.icns`) |
| `tools/make_screenshots.py` | Renders the README screenshots without a drone |
| `tools/check_translations.py` | Compares the language files with the text in the code |
| `tools/build.py` | Builds the standalone app ([building.md](building.md)) |
| `tools/build_ffmpeg.sh` | Builds the minimal FFmpeg ([ffmpeg.md](ffmpeg.md)) |
| `.github/workflows/build.yml` | Builds, tests and releases all versions on GitHub |

`App` is put together from parts, one file each: `Controls` (controls.py), `FlightActions` (flight.py), `MissionActions` (missions.py), `CameraActions` (camera.py), `ConnectionHelp` (connection.py), `UpdateChecks` (updates.py) and `HudDrawing` (hud.py). They all read and change the app's state directly, which `App.__init__` sets up. `Menu` is built the same way from `MenuPages` (menu_pages.py) and `MenuDrawing` (menu_drawing.py).

## The drone link

The Tello takes text commands over UDP port 8889 and answers on the same port. The app:

- Sends `command` to start a session, then `rc <roll> <pitch> <throttle> <yaw>` 20 times a second while flying.
- Reads telemetry, which the drone sends to port 8890 about 10 times a second: battery, height, speed, attitude and temperature.
- Receives the H.264 video on port 11111 after `streamon`.

Replies can be padded with zero bytes, which the app strips.

Throw & go is the one thing sent outside the SDK: the official app's binary message 0x005d (`drone.app_packet`, from the community's reverse-engineered protocol, checksums included), because only the RoboMaster TT has an SDK command for it (`throwfly`).

The heading (HDG) comes from the `yaw` value in the telemetry. The Tello has no compass, so 0° is wherever the nose pointed when the drone was switched on.

## Video

One thread receives and decodes the stream, using a single decoder thread so frames aren't held back. FFmpeg converts each frame to RGB at the window's size, and the drawing loop just shows it. Photos are taken from the full-size frame. Recordings save the received H.264 as it is, then copy it into an mp4 without re-encoding.

## Gamepad

SDL's standard controller mapping is used when SDL recognises the pad; otherwise `RAW_MAP` in `gamepad.py` maps raw joystick numbers (`--joytest` shows them). L2 and R2 are analog, so a pull past 60% counts as pressed and below 30% as released.

## Keyboard

Keys are stored as scancodes, which mean physical positions, so the default WASD layout is ZQSD on an AZERTY keyboard. Names on screen come from SDL, which knows the keyboard layout in use.

## Screenshots

The screenshots in the README and these docs use a simulated camera image and telemetry, so no drone is needed. Regenerate them after changing anything on screen:

```
uv run python tools/make_screenshots.py
```

## Tests

```
uv run pytest
```

The tests in `tests/` run the real app against a fake drone (`FakeDrone` in `tests/conftest.py`) on localhost. The fake answers commands, sends telemetry and streams a short test clip as video, and each test changes what it does: a hot drone, a height that stays at 0 after takeoff, a firewall that blocks telemetry, a refused flip, a landing that never happens. They take about 40 seconds, and the release workflow runs them on every system before building.

When the real drone does something unexpected, add a test that makes the fake drone do the same.
