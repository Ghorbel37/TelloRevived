# Experimental Android build (docs/android.md). Built by android/build.sh inside Kivy's Buildozer
# Docker image; build.sh copies the app here first, so source.dir is a staging copy, not this folder.

[app]
title = Tello Revived
package.name = tellorevived
package.domain = io.github.ghorbel37
source.dir = .
source.include_exts = py,png,json,txt
source.exclude_dirs = bin,.buildozer,recipes,res
# both filled in by build.sh from tello_revived/__init__.py: the version, and Android's version
# number, which must grow with every release (0.12.2 is 12002; see build.sh)
version = 0
android.numeric_version = 0

requirements = python3,pygame,av
orientation = landscape
fullscreen = 1
# the icon for Android 7; Android 8+ uses the layered icon in res/ (mipmap-anydpi-v26/icon.xml)
icon.filename = %(source.dir)s/assets/logo.png
# loading screen: the logo on the app's dark background (assets/make_logo.py draws it), in place of
# python-for-android's default image with its "Loading..." text
presplash.filename = %(source.dir)s/assets/presplash.png
android.presplash_color = #0A0E18
# copied into the APK's Android resources: the layered app icon
android.add_resources = res

# UDP to the drone needs INTERNET; the Wi-Fi ones are for checking which network the phone is on
android.permissions = INTERNET, ACCESS_NETWORK_STATE, ACCESS_WIFI_STATE
android.api = 34
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True
# a release build gives an APK (for GitHub, IzzyOnDroid and F-Droid), not a Play Store bundle
android.release_artifact = apk

p4a.branch = develop
# pinned, so a change in python-for-android can't break the build (also on GitHub, with the
# buildozer image in .github/workflows/build.yml)
p4a.commit = 1c9a4b4f817847bd8505d972d1a0e6f965929a88
p4a.bootstrap = sdl2
# pygame 2.6.1 instead of the stock recipe's 2.1.0, which predates the Python it builds; a minimal
# FFmpeg that can be shared (the stock one is "nonfree"), and PyAV without the encoders it pulled in
p4a.local_recipes = ./recipes

[buildozer]
log_level = 2
warn_on_root = 0
