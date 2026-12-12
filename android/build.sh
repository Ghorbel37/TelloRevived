#!/bin/sh
# Builds the experimental Android APK inside Kivy's Buildozer image (docs/android.md):
#
#   docker run --rm --user root --entrypoint sh -v "<repo>:/src" -v tello-buildozer:/root/.buildozer \
#       -v tello-android:/work kivy/buildozer /src/android/build.sh
#
# The two volumes keep the Android SDK/NDK and the compiled libraries between builds, so only the
# first build takes long. The APK lands in dist/. Recipe names after build.sh (e.g. "pygame")
# are built again from scratch, for after changing android/recipes.
#
# With P4A_RELEASE_KEYSTORE (the keystore's path in the container), P4A_RELEASE_KEYSTORE_PASSWD,
# P4A_RELEASE_KEYALIAS and P4A_RELEASE_KEYALIAS_PASSWD set, it makes a release APK signed with that
# key (what the releases ship). Without them, a debug APK signed with the debug key, for testing.
set -e
APP=/work/app
BUILD="$APP/.buildozer/android/platform/build-arm64-v8a"
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' /src/tello_revived/__init__.py)
# Android's version number must grow with every release: major * 1000000 + minor * 1000 + patch,
# so 0.12.2 is 12002 and 1.0 is 1000000. (python-for-android's own made 0.13 lower than 0.12.1.)
numeric=$(echo "$version" | awk -F. '{print $1 * 1000000 + $2 * 1000 + $3}')
if [ -n "$P4A_RELEASE_KEYSTORE" ]; then mode=release; suffix=""; else mode=debug; suffix="-debug"; fi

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
sed -e "s/^version = .*/version = $version/" -e "s/^android.numeric_version = .*/android.numeric_version = $numeric/" \
    /src/android/buildozer.spec > "$APP/buildozer.spec"

cd "$APP"
rm -f bin/*.apk
buildozer android $mode
apk="TelloRevived-v$version-android-arm64$suffix.apk"
mkdir -p /src/dist
cp "$(ls -t bin/*.apk | head -1)" "/src/dist/$apk"
echo "APK ($mode, version code $numeric): dist/$apk"
