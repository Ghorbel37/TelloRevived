"""Flying actions: take off, land (and watch the landing), flips, emergency stop, auto-land."""

import threading
import time

from tello_revived.drone.protocol import THROW_AND_GO
from tello_revived.i18n import N_, t
from tello_revived.telemetry.battery import FlightTime

LOW_BAT_TAKEOFF = 10  # the Tello refuses to take off at or below about this battery level
HOT_TEMP = 85  # degrees C: shown in red, and a warning before takeoff (Tellos often fly hotter, so no block)
LAND_STALL = 4.0  # seconds without descending before a landing attempt counts as failed
THROW_WINDOW = 5.0  # seconds the drone waits to be thrown

DIRECTIONS = {"forward": N_("common.forward"), "back": N_("common.back"), "left": N_("common.left"), "right": N_("common.right")}  # shown


class Flight:
    """The commands that make the drone take off, land and flip, and what they are waiting for."""

    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self.tello = app.tello
        self.taking_off = False  # takeoff sent, no answer yet
        self.takeoff_until = 0.0
        self.throw_until = 0.0  # waiting to be thrown until then
        self.flip_until = 0.0
        self.landing = False
        self.land_kick = 0.0
        self.land_fails = 0
        self.land_failed = False
        self.auto_landed = False
        self.low_battery_warned = False
        self.time_left = FlightTime()

    def update(self):
        """Once a frame: the battery alerts and the flight time estimate."""
        self.check_battery()
        self.time_left.update(self.tello.flying, self.tello.state.get("bat"), time.monotonic())

    def takeoff(self):
        if not self.tello.connected:
            return self.tello.log(t("common.not_connected"))
        self.tello.log(t("flight.taking_off"))
        self.landing = self.land_failed = False
        self.land_fails = 0
        self.takeoff_until = time.monotonic() + self.settings["flight"]["takeoff_pause"]
        self.taking_off = True  # until the drone answers: its height can read 0 for a few seconds
        threading.Thread(target=self._do_takeoff, daemon=True).start()

    def _do_takeoff(self):
        self.tello.expect_flight()
        self.tello.start_video_now()
        # "ok" comes once it hovers; a refusal comes straight away and is just "error"
        try:
            reply = self.tello.query("takeoff", 12.0)
        finally:
            self.taking_off = False
        if reply == "ok" or self.tello.flying:
            return
        self.tello.flight_expected = 0.0  # not going anywhere: no video
        reason = self.takeoff_problem() or self.heat_warning()
        if not reason:
            reason = (t("flight.no_reply_from_the_drone") if not reply else
                      t("flight.the_drone_said_reply_with_no_reason_put", reply=reply))
        self.tello.log(t("flight.take_off_refused_reason", reason=reason))
        self.app.alerts.play("error")

    def throw_and_go(self):
        """Start the motors and fly once the drone is thrown. The RoboMaster TT has "throwfly" in its SDK;
        other Tellos only have it in the official app's own protocol, which they may ignore in SDK mode."""
        if not self.tello.connected:
            return self.tello.log(t("common.not_connected"))
        if self.tello.flying or self.taking_off:
            return self.tello.log(t("flight.already_flying"))
        if problem := self.takeoff_problem():
            return self.tello.log(t("flight.take_off_refused_reason", reason=problem))
        if time.monotonic() < self.throw_until:
            return  # already waiting for the throw
        self.throw_until = time.monotonic() + THROW_WINDOW + 2
        self.landing = self.land_failed = False
        self.land_fails = 0
        threading.Thread(target=self._do_throw, daemon=True).start()

    def _do_throw(self):
        self.tello.expect_flight(THROW_WINDOW + 5)
        self.tello.start_video_now()
        if self.settings["drone"]["model"] == "tt":
            reply = self.tello.query("throwfly", 2.0)
            if reply != "ok":
                self.throw_until = 0.0
                self.app.alerts.play("error")
                return self.tello.log(t("flight.throw_go_refused_reply", reply=reply or t("common.no_reply")))
        else:
            self.tello.send(THROW_AND_GO)
        self.tello.log(t("flight.throw_the_drone_within_seconds_s_hold_it",
                         seconds=f"{THROW_WINDOW:.0f}"))
        while time.monotonic() < self.throw_until:
            if self.tello.flying:
                self.throw_until = 0.0
                self.takeoff_until = time.monotonic() + self.settings["flight"]["takeoff_pause"]
                return self.tello.log(t("flight.flying"))
            time.sleep(0.1)
        self.throw_until = 0.0
        if self.settings["drone"]["model"] == "tt":
            self.tello.log(t("flight.no_throw_seen_press_throw_go_again_to"))
        else:
            self.tello.log(t("flight.nothing_happened_this_tello_may_not_take"))

    def takeoff_problem(self):
        """Why the drone will refuse to take off, if we can tell: only a low battery is certain."""
        bat = self.tello.state.get("bat", 100)
        if bat <= LOW_BAT_TAKEOFF:
            return t("flight.battery_battery_is_too_low_charge_it", battery=f"{bat:.0f}")
        return None

    def heat_warning(self):
        """A hot drone may refuse to take off, but often flies fine, so this only warns."""
        temp = self.tello.state.get("temph", 0)
        if temp >= HOT_TEMP:
            return t("flight.drone_is_hot_temp_c_it_may_refuse_let_it", temp=f"{temp:.0f}")
        return None

    def land(self):
        self.app.missions.stop(t("flight.reason_landing"))
        self.tello.log(t("flight.landing"))
        self.tello.send("land")
        if not self.tello.flying:
            return
        self.land_kick = time.monotonic()
        if not self.landing:
            self.landing = True
            threading.Thread(target=self._watch_landing, daemon=True).start()

    def _watch_landing(self):
        """Count landings that don't happen; with retry_landing on, resend "land" automatically."""
        fl = self.settings["flight"]
        while True:
            result = self._wait_touchdown()
            if result == "down":
                self.land_fails, self.land_failed = 0, False
                self.tello.log(t("flight.landed"))
                break
            if result == "lost":
                self.tello.log(t("flight.link_lost_while_landing"))
                break
            if result == "cancelled":
                break
            self.land_fails += 1
            if self.land_fails >= fl["land_attempts"]:
                self.land_failed = True
                self.tello.log(t("flight.landing_failed_count_times", count=self.land_fails))
                self.app.alerts.play("alarm")
                break
            if fl["retry_landing"]:
                self.tello.log(t("flight.landing_stalled_retrying_attempt", attempt=self.land_fails + 1,
                                  attempts=fl["land_attempts"]))
                self.tello.send("land")
                self.land_kick = time.monotonic()
            else:
                self.tello.log(t("flight.landing_didnt_work_attempt_attempts", attempt=self.land_fails,
                                  attempts=fl["land_attempts"]))
                break
        self.landing = False

    def _wait_touchdown(self):
        """'down', 'stalled' (stopped descending), 'lost' (no telemetry) or 'cancelled'."""
        best = self.tello.state.get("h", 0)
        progress = time.monotonic()
        down_since = None
        while self.landing:
            now = time.monotonic()
            if not self.tello.connected:
                return "lost"
            if not self.tello.flying:
                down_since = down_since or now
                if now - down_since > 1.0:
                    return "down"
            else:
                down_since = None
                h = self.tello.state.get("h", 0)
                if h < best - 5:
                    best, progress = h, now
                elif now - max(progress, self.land_kick) > LAND_STALL:
                    return "stalled"
            time.sleep(0.1)
        return "cancelled"

    def emergency(self):
        self.app.missions.stop(t("flight.reason_emergency_stop"))
        for _ in range(3):
            self.tello.send("emergency")
        self.landing = self.land_failed = False
        self.tello.log(t("flight.emergency_motors_stopped"))

    def flip(self, d):
        name = DIRECTIONS[{"f": "forward", "b": "back", "l": "left", "r": "right"}[d]]
        bat = self.tello.state.get("bat", 0)
        if not self.tello.flying:
            return self.tello.log(t("flight.flips_only_work_in_the_air"))
        if bat <= 50:
            return self.tello.log(t("flight.no_flip_battery_battery_the_tello_only", battery=f"{bat:.0f}"))
        if time.monotonic() < self.flip_until:
            return  # one at a time
        self.tello.log(t("common.flip_direction", direction=t(name)))
        self.flip_until = time.monotonic() + 4.0  # no hover rc while it flips
        threading.Thread(target=self._do_flip, args=(d, name), daemon=True).start()

    def _do_flip(self, d, name):
        reply = self.tello.query(f"flip {d}", 4.0)
        self.flip_until = time.monotonic() + 0.3  # the drone answers once the flip is done
        if reply != "ok":
            self.tello.log(t("flight.drone_refused_the_flip_direction_reply", direction=t(name),
                             reply=reply or t("common.no_reply"), battery=f"{self.tello.state.get('bat', 0):.0f}"))
            self.app.alerts.play("error")

    def minutes_left(self):
        """Estimated minutes until auto-land (or the drone's own landing at about 10%), or None."""
        reserve = self.settings["power"]["auto_land_battery"] or LOW_BAT_TAKEOFF
        return self.time_left.minutes_left(reserve)

    def check_battery(self):
        """Once per flight: a low-battery alert, and auto-land at the configured level."""
        limit = self.settings["power"]["auto_land_battery"]
        if not self.tello.flying:
            self.auto_landed = self.low_battery_warned = False
            return
        bat = self.tello.state.get("bat", 100)
        if not self.low_battery_warned and bat <= self.settings["power"]["low_battery_warning"]:
            self.low_battery_warned = True
            self.app.alerts.play("warning")
        if limit and not self.auto_landed and bat <= limit:
            self.auto_landed = True
            self.tello.log(t("flight.battery_battery_auto_landing", battery=f"{bat:.0f}"))
            self.app.alerts.play("alarm")
            self.land()
