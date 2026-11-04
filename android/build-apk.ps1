# Builds the experimental Android APK with Docker (docs/android.md): .\android\build-apk.ps1
# Add recipe names to build them again from scratch: .\android\build-apk.ps1 pygame
# Builds run in a container that stays up (tello-android-builder), so Gradle stays warm between
# builds; stop it with: docker rm -f tello-android-builder
$repo = Split-Path -Parent $PSScriptRoot
$name = "tello-android-builder"
if (-not (docker ps -q --filter "name=^$name$")) {
    docker rm -f $name 2>$null | Out-Null
    docker run -d --name $name --user root --entrypoint sleep -v "${repo}:/src" `
        -v tello-buildozer:/root/.buildozer -v tello-android:/work kivy/buildozer infinity | Out-Null
}
# the whole log also goes to dist/android-build.log (the terminal only keeps the end)
New-Item -ItemType Directory -Force "$repo\dist" | Out-Null
docker exec $name sh /src/android/build.sh @args 2>&1 | Tee-Object -FilePath "$repo\dist\android-build.log"
