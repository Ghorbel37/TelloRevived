# Builds the experimental Android APK with Docker (docs/android.md): .\android\build-apk.ps1
$repo = Split-Path -Parent $PSScriptRoot
docker run --rm --user root --entrypoint sh -v "${repo}:/src" -v tello-buildozer:/root/.buildozer `
    -v tello-android:/work kivy/buildozer /src/android/build.sh
