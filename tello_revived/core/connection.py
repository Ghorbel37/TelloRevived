"""Getting connected: finding and joining the drone's Wi-Fi, and letting its data through the firewall."""

import threading
import time

from tello_revived.i18n import t
from tello_revived.system import firewall, wifi

REJOIN_WITHIN = 120.0  # seconds after losing the drone during which its Wi-Fi is rejoined automatically
WIFI_SCAN_EVERY = 5.0  # seconds between looks for the drone's network, while it isn't connected


class Connection:
    """The drone's Wi-Fi (scan, join, rejoin mid-flight) and the firewall prompt."""

    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self.tello = app.tello
        self.drone_networks = []  # TELLO-... networks in range, while the drone isn't connected
        self.current_wifi = None  # the network this computer is on
        self.wifi_status = None
        self.wifi_connecting = False
        self.drone_wifi = None  # the network the drone answered on, to rejoin if the computer drops it
        self.drone_seen = 0.0  # when the drone was last connected
        self.lost_while_flying = False  # whether it was in the air the last time it answered
        self.last_rejoin = 0.0
        self.firewall_alerted = False
        self.firewall_status = None  # what happened after asking to allow the app
        self.firewall_asking = False

    def update(self):
        """Once a frame: remember when the drone was last there, and alert when a firewall blocks it."""
        if self.tello.connected:  # for rejoining the Wi-Fi: was it in the air when it went quiet?
            self.drone_seen, self.lost_while_flying = time.monotonic(), self.tello.flying
        if self.tello.blocked != self.firewall_alerted:  # once each time it gets blocked
            self.firewall_alerted = self.tello.blocked
            if self.tello.blocked:
                self.app.alerts.play("error")

    def start(self):
        """Look for the drone's network in the background, where this system can list networks."""
        if wifi.available():
            threading.Thread(target=self._watch_wifi, daemon=True).start()

    def _watch_wifi(self):
        """While the drone isn't connected, look for its network (TELLO-...) every few seconds."""
        while self.tello.running:
            if self.tello.connected or self.tello.blocked:
                self.drone_networks = []
                if self.tello.connected:
                    if not self.drone_wifi and wifi.DRONE_NETWORK.match(current := wifi.current_network() or ""):
                        self.drone_wifi = current
            else:
                self.current_wifi = wifi.current_network()
                seen = wifi.drone_networks()
                self.drone_networks = [n for n in seen if n != self.current_wifi]
                self._rejoin(seen)
            time.sleep(WIFI_SCAN_EVERY)

    def _rejoin(self, seen):
        """The drone was lost mid-flight and the computer moved to another network: go back to the drone's.

        Only if it was flying when it went quiet, and only shortly after: switching networks on the
        ground, or after landing, is left alone.
        """
        now = time.monotonic()
        lost_recently = self.drone_seen and now - self.drone_seen < REJOIN_WITHIN
        if (self.settings["flight"]["rejoin_wifi"] and self.lost_while_flying and lost_recently
                and self.drone_wifi in seen
                and self.current_wifi != self.drone_wifi and now - self.last_rejoin > 10):
            self.last_rejoin = now
            self.tello.log(t("app.wi_fi_moved_away_from_network_rejoining", network=self.drone_wifi))
            self._connect_wifi(self.drone_wifi)

    def connect_wifi(self):
        """Join the first drone network found (the system's tools do it; takes a few seconds)."""
        if not self.drone_networks or self.wifi_connecting:
            return
        ssid = self.drone_networks[0]
        self.wifi_connecting = True
        self.wifi_status = t("app.connecting_to_network", network=ssid)
        threading.Thread(target=self._connect_wifi, args=(ssid,), daemon=True).start()

    def _connect_wifi(self, ssid):
        problem = wifi.connect(ssid)
        self.wifi_connecting = False
        if problem:
            self.wifi_status = t("app.couldnt_connect_to_network_problem", network=ssid, problem=problem)
        else:
            self.wifi_status = None
            self.current_wifi = ssid
            self.drone_networks = []
            self.tello.log(t("app.connected_to_network", network=ssid))

    def allow_firewall(self):
        """Ask the system (with its admin prompt) to let the drone's telemetry and video in."""
        if not firewall.can_allow():
            return self.tello.log(t("app.cant_change_the_firewall_from_here_see"))
        if self.firewall_asking:
            return
        self.app.leave_fullscreen()  # the prompt would open behind a fullscreen window
        self.firewall_asking = True
        self.firewall_status = t("app.waiting_for_your_answer_to_the_admin")
        threading.Thread(target=self._allow_firewall, daemon=True).start()

    def _allow_firewall(self):
        try:
            ok = firewall.allow()
        except OSError:
            ok = False
        self.firewall_asking = False
        self.firewall_status = (t("app.allowed_waiting_for_the_drones_telemetry") if ok
                                else t("app.not_changed_cancelled_or_failed_you_can"))
