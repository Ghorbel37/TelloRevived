# Android (experimental)

The Android version is the same Python app, packaged with [python-for-android](https://github.com/kivy/python-for-android) (the tool behind Kivy's Buildozer). It has recipes for everything the app uses: Python, pygame, PyAV and FFmpeg (with Android's hardware video decoder). Three of them are changed in [`android/recipes`](../android/recipes) (see below). The APK is in each [release](https://github.com/Ghorbel37/TelloRevived/releases/latest) since v0.12. This page is about building and testing it.

## Building the APK

You need Docker. From the repository folder, on Windows:

```powershell
.\android\build-apk.ps1
```

On Linux or macOS, run the `docker run` line from the top of [`android/build.sh`](../android/build.sh).

It runs Kivy's Buildozer image, which downloads the Android SDK and NDK and compiles everything for ARM. The first build takes about an hour and a few GB. Later builds reuse the two Docker volumes (`tello-buildozer`, `tello-android`) and take a few minutes. The APK lands in `dist/` as `TelloRevived-v<version>-android-arm64-debug.apk`: a debug build, signed with the debug key in the `tello-buildozer` volume.

GitHub builds it too, with the desktop apps (a release tag, or "Run workflow" on the Actions page): the APK is a download on that run's page, and for a tag it is attached to the release. GitHub makes a **release build**, `TelloRevived-v<version>-android-arm64.apk`, signed with the release key from these repository secrets:

| Secret | What |
|---|---|
| `ANDROID_RELEASE_KEYSTORE` | The keystore file, base64 |
| `ANDROID_RELEASE_KEYSTORE_PASSWORD` | The keystore's password |
| `ANDROID_RELEASE_KEY_ALIAS` | The key's name in the keystore |
| `ANDROID_RELEASE_KEY_PASSWORD` | The key's password (often the same) |

Without them (in a fork, say) it makes a debug build, with the `ANDROID_DEBUG_KEYSTORE` secret if there is one. Keep a backup of the release keystore and its passwords somewhere safe: Android only installs an update signed with the same key, so if it's lost, people have to uninstall the app to get a new version.

To make a release build on a computer, pass the same four values to `build.sh` as `P4A_RELEASE_KEYSTORE` (the keystore's path inside the container), `P4A_RELEASE_KEYSTORE_PASSWD`, `P4A_RELEASE_KEYALIAS` and `P4A_RELEASE_KEYALIAS_PASSWD`.

**Version number.** Android only installs an update with a higher version code. `build.sh` makes it from the version: major × 1000000 + minor × 1000 + patch, so 0.12.2 is 12002.

To install it, copy it to the phone and open it (allow installing from that app), or with a USB cable and `adb install`.

## What's different on Android

- **A minimal FFmpeg**: [`android/recipes/ffmpeg`](../android/recipes/ffmpeg/__init__.py) builds only what the app uses, like the [desktop one](ffmpeg.md), plus the phone's MediaCodec decoder. python-for-android's own recipe turns on OpenSSL with `--enable-nonfree` and, for PyAV, the GPL encoders x264, libvpx and libshine. That FFmpeg calls itself "nonfree and unredistributable", so APKs built with it can't be shared. [`android/recipes/av`](../android/recipes/av/__init__.py) stops PyAV from pulling in those encoders.
- **pygame instead of pygame-ce**: python-for-android packages the original pygame. The app runs on both: the whole test suite also passes on pygame 2.6.1 with PyAV 18.1. [`android/recipes/pygame`](../android/recipes/pygame/__init__.py) raises the stock recipe from pygame 2.1.0 to 2.6.1.
- **Files** (settings, photos, recordings, autopilot routes) go to the app's private folder.
- **Desktop-only parts** switch themselves off: joining the drone's Wi-Fi from the app, the firewall button and the applications-menu entry.

## What still needs work

1. **Touch controls**: on-screen sticks and buttons, for flying without a gamepad. Bluetooth PS4 and Xbox gamepads should work as they are; PS3 pads are awkward to pair on Android.
2. **Wi-Fi routing**: when a Wi-Fi network has no internet (the Tello's doesn't), Android may send traffic over mobile data instead. The app needs to bind itself to the Tello network through Android's network API. Until then, turning mobile data off is the workaround.
3. **Sizes**: the HUD and the settings screen are drawn for a computer screen, so text is small on a phone.
4. **Photos in the gallery**: saving to the shared Pictures folder instead of the private one.
