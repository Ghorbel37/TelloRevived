#!/bin/sh
# Builds the experimental Android APK inside Kivy's Buildozer image (docs/android.md):
#
#   docker run --rm --user root --entrypoint sh -v "<repo>:/src" -v tello-buildozer:/root/.buildozer \
#       -v tello-android:/work kivy/buildozer /src/android/build.sh
#
# The two volumes keep the Android SDK/NDK and the compiled libraries between builds, so only the
# first build takes long. The APK lands in dist/.
set -e
APP=/work/app
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' /src/tello_revived/__init__.py)

# a staging copy with just what the app needs (buildozer packs its whole source folder)
mkdir -p "$APP/assets"
rm -rf "$APP/tello_revived" "$APP/recipes"
cp -r /src/tello_revived "$APP/"
find "$APP/tello_revived" -name __pycache__ -prune -exec rm -rf {} +
cp /src/assets/icon.png /src/assets/logo.png "$APP/assets/"
cp -r /src/android/recipes /src/android/main.py "$APP/"
sed "s/^version = .*/version = $version/" /src/android/buildozer.spec > "$APP/buildozer.spec"

cd "$APP"
buildozer android debug
mkdir -p /src/dist
cp "$(ls -t bin/*.apk | head -1)" "/src/dist/TelloRevived-v$version-android-arm64-debug.apk"
echo "APK: dist/TelloRevived-v$version-android-arm64-debug.apk"
