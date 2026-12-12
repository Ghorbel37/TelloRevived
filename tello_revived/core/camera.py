"""Camera actions: photos, recordings, the media folder, and the EDU / TT downward camera."""

import datetime
import threading
from pathlib import Path

import pygame

from tello_revived.config.paths import MEDIA_DIR
from tello_revived.i18n import t
from tello_revived.system import folder_picker
from tello_revived.video.frames import rgb_surface


class Camera:
    """Taking photos and videos, and where they are saved."""

    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self.tello = app.tello
        self.video = app.video
        self.down = False  # EDU / RoboMaster TT: streaming the downward camera

    def update(self):
        """Once a frame: a recording ends with the stream, e.g. landed with video set to "only while flying"."""
        if self.video.recording and not self.tello.want_video():
            self.toggle_record()

    def live(self):
        """True while the stream is wanted and frames are actually arriving."""
        return self.tello.want_video() and self.video.frame_age() < 1.5

    def off_reason(self):
        mode = self.settings["power"]["video"]
        if mode == "off":
            return t("app.camera_is_off_settings_video_power")
        if not self.tello.want_video():
            return t("app.camera_starts_at_takeoff")
        return t("app.no_video_from_the_drone")

    def photo(self):
        if not self.live():
            return self.tello.log(t("app.no_photo_reason", reason=self.off_reason()))
        folder = self.media_dir()
        path = folder / f"photo_{stamp()}.png"
        n = 2
        while path.exists():  # several photos in the same second
            path = folder / f"photo_{stamp()}_{n}.png"
            n += 1
        size, pitch, rgb = self.video.snapshot()  # full size, not the window-sized picture
        pygame.image.save(rgb_surface(size, pitch, rgb), str(path))
        self.tello.log(t("common.saved_file", file=path.name))

    def toggle_record(self):
        if self.video.recording:
            self.video.stop_recording()
            self.tello.log(t("app.recording_stopped_saving"))
        elif not self.live():
            self.tello.log(t("app.not_recording_reason", reason=self.off_reason()))
        else:
            self.video.start_recording(self.media_dir() / f"video_{stamp()}.h264")
            self.tello.log(t("app.recording"))

    def switch(self):
        """Tello EDU / RoboMaster TT: switch the video between the front and the downward camera."""
        if self.settings["drone"]["model"] not in ("edu", "tt"):
            return self.tello.log(t("app.only_the_tello_edu_and_robomaster_tt"))
        if not self.tello.connected:
            return self.tello.log(t("common.not_connected"))
        threading.Thread(target=self._switch, args=(not self.down,), daemon=True).start()

    def _switch(self, down):
        # "downvision" isn't in the official SDK guides, but the EDU (recent firmware) and the TT accept it
        reply = self.tello.query(f"downvision {int(down)}", 2.0)
        if reply == "ok":
            self.down = down
            self.tello.log(t("app.camera_down") if down else t("app.camera_front"))
        else:
            self.tello.log(t("app.the_drone_didnt_switch_cameras_reply_its", reply=reply or t("common.no_reply")))

    def media_dir(self):
        """Where photos and recordings go: the folder chosen in settings, or the default one."""
        chosen = self.settings["files"]["media_dir"]
        return Path(chosen) if chosen else MEDIA_DIR

    def choose_media_dir(self):
        """Ask for a new photos and videos folder with the system's folder dialog."""
        if not folder_picker.available():
            return self.tello.log(t("app.no_folder_dialog_on_this_system_set"))
        self.app.leave_fullscreen()  # the dialog would open behind a fullscreen window
        # in a thread, so the drone keeps getting stick commands while the dialog is open
        threading.Thread(target=self._pick_media_dir, daemon=True).start()

    def _pick_media_dir(self):
        chosen = folder_picker.pick_folder(t("app.folder_for_tello_revived_photos_and"), self.media_dir())
        if chosen:
            self.set_media_dir(chosen)

    def set_media_dir(self, folder):
        """Use folder for photos and recordings ("" = the default), if it can be written to."""
        path = Path(folder) if folder else MEDIA_DIR
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".tello_revived_write_test"
            probe.write_bytes(b"")
            probe.unlink()
        except OSError as e:
            return self.tello.log(t("app.cant_save_to_folder_error", folder=path, error=e.strerror or e))
        self.settings["files"]["media_dir"] = str(path) if folder else ""
        self.settings.save()
        self.tello.log(t("app.photos_and_videos_now_go_to_folder", folder=path))


def stamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
