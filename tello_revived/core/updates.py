"""Checking for a newer release in the background, and the first-run question about it."""

import threading

from tello_revived import VERSION
from tello_revived.i18n import t
from tello_revived.system import releases


class Updates:
    """Whether there is a newer release, as far as the app knows."""

    def __init__(self, app):
        self.settings = app.settings
        self.tello = app.tello
        self.new_release = None  # (tag, url) of a newer release, once found
        self.state = t("app.not_checked")
        self.checking = False
        self.ask = self.settings["app"]["check_updates"] is None  # first run: ask

    def start(self):
        if self.settings["app"]["check_updates"]:
            self.check()

    def check(self):
        """Ask GitHub for the latest release, in the background (at start, or from About)."""
        if self.checking:
            return
        self.checking = True
        self.state = t("app.checking_for_updates")
        threading.Thread(target=self._check, daemon=True).start()

    def _check(self):
        latest = releases.latest_release()
        self.checking = False
        if not latest:
            self.state = t("app.couldnt_check_for_updates_offline")
        elif releases.is_newer(latest[0]):
            self.new_release = latest
            self.state = t("app.version_is_available", version=latest[0])
            if not self.tello.flying:  # never a message while flying; About shows it anyway
                self.tello.log(t("app.tello_revived_version_is_available_see", version=latest[0]))
        else:
            self.state = t("app.up_to_date_v_version", version=VERSION)

    def question_open(self):
        """The first-run question is on screen. Never while flying, so it can't lock the controls in the air."""
        return self.ask and not self.tello.flying

    def answer(self, yes):
        """The first-run question: check for updates when the app opens?"""
        self.ask = False
        self.settings["app"]["check_updates"] = yes
        self.settings.save()
        if yes:
            self.check()
