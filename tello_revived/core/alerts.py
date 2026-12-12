"""Alerts for the pilot: a tone and a vibration, for whichever is switched on."""

from tello_revived.system.sounds import Sounds


class Alerts:
    def __init__(self, settings, pad):
        self.settings = settings
        self.pad = pad
        self.sounds = Sounds()
        self.apply_settings()

    def apply_settings(self):
        self.sounds.enable(self.settings["hud"]["sound_alerts"])

    def play(self, name):
        """warning / alarm / error."""
        self.sounds.play(name)
        if self.settings["hud"]["vibration_alerts"]:
            self.pad.rumble(name)
