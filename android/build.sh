#!/bin/sh
# Builds the experimental Android APK inside Kivy's Buildozer image (docs/android.md):
#
#   docker run --rm --user root --entrypoint sh -v "<repo>:/src" -v tello-buildozer:/root/.buildozer \
#       -v tello-android:/work kivy/buildozer /src/android/build.sh
#
# The two volumes keep the Android SDK/NDK and the compiled libraries between builds, so only the
# first build takes long. The APK lands in dist/. Recipe names after build.sh (e.g. "pygame")
# are built again from scratch, for after changing android/recipes.
set -e
APP=/work/app
BUILD="$APP/.buildozer/android/platform/build-arm64-v8a"
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' /src/tello_revived/__init__.py)

# keep the debug signing key in the cached volume: with a new key each build, Android refuses
# to install the APK over the previous one
mkdir -p /root/.buildozer/dot-android
ln -sfn /root/.buildozer/dot-android /root/.android
# and Gradle's download and cache, which it would otherwise fetch again in every new container
mkdir -p /root/.buildozer/dot-gradle
ln -sfn /root/.buildozer/dot-gradle /root/.gradle

for recipe in "$@"; do
    rm -rf "$BUILD/build/other_builds/$recipe" "$BUILD/build/python-installs/tellorevived/arm64-v8a/$recipe"
    rm -rf "$BUILD/dists/tellorevived"  # otherwise the finished build is reused as it is
done

# a staging copy with just what the app needs (buildozer packs its whole source folder)
mkdir -p "$APP/assets"
rm -rf "$APP/tello_revived" "$APP/recipes" "$APP/res"
cp -r /src/tello_revived "$APP/"
find "$APP/tello_revived" -name __pycache__ -prune -exec rm -rf {} +
cp /src/assets/icon.png /src/assets/logo.png /src/assets/presplash.png "$APP/assets/"
cp -r /src/android/recipes /src/android/res /src/android/main.py "$APP/"
sed "s/^version = .*/version = $version/" /src/android/buildozer.spec > "$APP/buildozer.spec"

cd "$APP"
buildozer android debug
mkdir -p /src/dist
cp "$(ls -t bin/*.apk | head -1)" "/src/dist/TelloRevived-v$version-android-arm64-debug.apk"
echo "APK: dist/TelloRevived-v$version-android-arm64-debug.apk"
