# How the code is laid out

The code is in `tello_revived/`, one folder per job:

```
tello_revived/
  app.py         creates the parts below, connects them, and runs the main loop
  cli.py         the command line: --joytest, --selftest, --version
  config/        settings and where files are kept
  i18n/          translations: t() and the language files in locales/
  drone/         the link to the drone
  video/         receiving, decoding and recording the video
  telemetry/     flight logs, past flights, the battery estimate
  system/        the operating system: Wi-Fi, firewall, folder dialog, sound, GitHub releases
  core/          what the app does: flying, missions, camera, getting connected, updates
  input/         gamepad and keyboard
  ui/            everything on screen: window, hud/ (the flight screen), menu/, touch controls
```

## Layers

A package only imports from itself and from the ones above it in this list:

1. `config`
2. `i18n`
3. `drone`, `video`, `telemetry`, `system` (these don't import each other)
4. `core`, `input`
5. `ui`
6. `app.py`, then `cli.py`

So the code that flies the drone never depends on the code that draws. `tests/test_architecture.py` fails if an import breaks this.

## The parts of the app

`App` (app.py) creates one object per job. Each keeps its own state and reaches the others through the app: the land button calls `app.flight.land()`, and the flight screen reads `app.missions.current`.

| Part | What it does | File |
|---|---|---|
| `app.tello` | Commands, replies, telemetry and keep-alive | `drone/link.py` |
| `app.video` | Receives and decodes the video and measures its frame rate | `video/stream.py`, on Android `video/process.py` (in a child process, so drawing can't hold the video up) |
| `app.pad` | Reads the gamepad | `input/gamepad.py` |
| `app.controls` | What each key and button does, and turning the sticks into `rc` commands | `input/controls.py` |
| `app.flight` | Take off, throw & go, landing and the landing watch, flips, emergency stop, auto-land | `core/flight.py` |
| `app.missions` | Flies the autopilot's routes (missions in the code); `core/mission_files.py` reads them | `core/missions.py` |
| `app.camera` | Photos, recordings, the photos and videos folder, the EDU / TT downward camera | `core/camera.py` |
| `app.connection` | Finds and joins the drone's Wi-Fi (and rejoins it mid-flight), the firewall prompt | `core/connection.py` |
| `app.updates` | Checks GitHub for a newer release, and the first-run question about it | `core/updates.py` |
| `app.alerts` | Alert tones and vibration | `core/alerts.py` |
| `app.flight_log` | Saves each flight's telemetry as a CSV | `telemetry/flight_log.py` |
| `app.window` | The window, fullscreen, fonts, drawing text | `ui/window.py` |
| `app.hud` | The flight screen: `video_view.py`, `instruments.py`, `notices.py` and `button_guide.py` | `ui/hud/hud.py` |
| `app.menu` | Help and settings: the rows are in `pages.py`, the drawing in `view.py` | `ui/menu/menu.py` |
| `app.touch` | On-screen sticks and buttons | `ui/touch.py` |

## Outside the package

| File | What it does |
|---|---|
| `assets/make_logo.py` | Draws the logo, the window icon and the app icons (`.ico`, `.icns`) |
| `tools/make_screenshots.py` | Renders the README screenshots without a drone |
| `tools/check_translations.py` | Compares the language files with the text in the code ([translations.md](translations.md)) |
| `tools/build.py` | Builds the standalone app ([building.md](building.md)) |
| `tools/build_ffmpeg.sh` | Builds the minimal FFmpeg ([ffmpeg.md](ffmpeg.md)) |
| `android/` | Builds the Android app ([android.md](android.md)) |
| `.github/workflows/build.yml` | Builds, tests and releases all versions on GitHub |

## The drone link

The Tello takes text commands over UDP port 8889 and answers on the same port. The app:

- Sends `command` to start a session, then `rc <roll> <pitch> <throttle> <yaw>` 20 times a second while flying.
- Reads telemetry, which the drone sends to port 8890 about 10 times a second: battery, height, speed, attitude and temperature.
- Receives the H.264 video on port 11111 after `streamon`.

Replies can be padded with zero bytes, which the app strips.

Throw & go is the one thing sent outside the SDK: the official app's binary message 0x005d (`app_packet` in `drone/protocol.py`, from the community's reverse-engineered protocol, checksums included), because only the RoboMaster TT has an SDK command for it (`throwfly`).

The heading (HDG) comes from the `yaw` value in the telemetry. The Tello has no compass, so 0° is wherever the nose pointed when the drone was switched on.

## Video

One thread receives and decodes the stream, using a single decoder thread so frames aren't held back. FFmpeg converts each frame to RGB at the window's size, and the drawing loop just shows it. Photos are taken from the full-size frame. Recordings save the received H.264 as it is, then copy it into an mp4 without re-encoding.

## Gamepad

SDL's standard controller mapping is used when SDL recognises the pad; otherwise `RAW_MAP` in `input/gamepad.py` maps raw joystick numbers (`--joytest` shows them). L2 and R2 are analog, so a pull past 60% counts as pressed and below 30% as released.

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
