"""Is there a newer release on GitHub?

Uses curl (part of Windows 10+, macOS and most Linux systems), so the app doesn't need to bundle
Python's SSL library just for this one request.
"""

import json
import re
import shutil
import subprocess
import threading

from tello_revived import REPO_URL, VERSION
from tello_revived.i18n import t

LATEST = REPO_URL.replace("https://github.com/", "https://api.github.com/repos/") + "/releases/latest"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def version_tuple(text):
    """'v0.8.2' or '0.8.2' -> (0, 8, 2); None if it isn't a version."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(n) for n in m[1].split(".")) if m else None


def is_newer(tag, current=VERSION):
    new, old = version_tuple(tag), version_tuple(current)
    return bool(new and old and new > old)


def latest_release():
    """(tag, page url) of the latest release, or None if it can't be checked (offline, no curl)."""
    curl = shutil.which("curl")
    if not curl:
        return None
    try:
        out = subprocess.run([curl, "-sSfL", "--max-time", "10", "-H", "Accept: application/vnd.github+json", LATEST],
                             capture_output=True, timeout=20, creationflags=NO_WINDOW).stdout
        release = json.loads(out)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    tag, url = release.get("tag_name"), release.get("html_url")
    return (tag, url) if tag and url else None


class UpdateChecks:
    """Part of App: checking for a newer release in the background, and the first-run question."""

    def check_for_updates(self):
        """Ask GitHub for the latest release, in the background (at start, or from About)."""
        if self.checking_updates:
            return
        self.checking_updates = True
        self.update_state = t("app.checking_for_updates")
        threading.Thread(target=self._check_updates, daemon=True).start()

    def _check_updates(self):
        latest = latest_release()
        self.checking_updates = False
        if not latest:
            self.update_state = t("app.couldnt_check_for_updates_offline")
        elif is_newer(latest[0]):
            self.new_release = latest
            self.update_state = t("app.version_is_available", version=latest[0])
            if not self.tello.flying:  # never a message while flying; About shows it anyway
                self.tello.log(t("app.tello_revived_version_is_available_see", version=latest[0]))
        else:
            self.update_state = t("app.up_to_date_v_version", version=VERSION)

    def update_question_open(self):
        """The first-run question is on screen. Never while flying, so it can't lock the controls in the air."""
        return self.ask_about_updates and not self.tello.flying

    def answer_update_question(self, yes):
        """The first-run question: check for updates when the app opens?"""
        self.ask_about_updates = False
        self.settings["app"]["check_updates"] = yes
        self.settings.save()
        if yes:
            self.check_for_updates()
