"""Flying a mission (mission_files.py), and stopping it when the pilot takes over."""

import threading
import time

from tello_revived.core import mission_files
from tello_revived.i18n import t


class Missions:
    """The autopilot: the mission that is running, if any."""

    def __init__(self, app):
        self.app = app
        self.tello = app.tello
        self.current = None  # (name, [Step]) while one runs
        self.step = 0
        self.moving = False  # a move command is out: no rc until it's answered
        self.stopped = False
        self.started_recording = False  # the mission started the recording that's running

    def start(self, path):
        """Fly one of your missions (a .txt file in the missions folder)."""
        try:
            steps = mission_files.load(path)
        except mission_files.MissionError as e:
            return self.tello.log(t("missions.mission_name_problem", name=path.stem, problem=e))
        self._start(path.stem, steps)

    def start_preset(self, number):
        """Fly one of the ready-made missions (mission_files.PRESETS)."""
        name, _, text = mission_files.PRESETS[number]
        self._start(t(name), mission_files.parse(text))

    def _start(self, name, steps):
        if self.current:
            return self.tello.log(t("missions.a_mission_is_already_running"))
        if not self.tello.flying or self.app.flight.landing:
            return self.tello.log(t("missions.take_off_first_then_start_the_mission"))
        self.current, self.step = (name, steps), 0
        self.stopped = False
        self.tello.log(t("missions.mission_name_count_steps", name=name, count=len(steps)))
        threading.Thread(target=self._fly, daemon=True).start()

    def stop(self, reason):
        if not self.current or self.stopped:
            return
        self.stopped = True
        if self.moving:
            self.tello.send("stop")  # hover now, instead of finishing the move (SDK 2.0 and later)
        self.tello.log(t("missions.mission_stopped_reason", reason=reason))

    def _fly(self):
        name, steps = self.current
        try:
            for i, step in enumerate(steps):
                if self.stopped:
                    return
                self.step = i
                if not self.tello.flying:
                    return self.tello.log(t("missions.mission_stopped_the_drone_isnt_flying"))
                if step.kind == "move":
                    self.moving = True
                    try:
                        reply = self.tello.query(step.command, 30.0)
                    finally:
                        self.moving = False
                    if self.stopped:
                        return
                    if reply != "ok":
                        self.tello.log(t("missions.mission_stopped_at_step_step_what_reply", step=i + 1,
                                         what=step.label, reply=reply or t("common.no_reply")))
                        self.app.alerts.play("error")
                        return
                elif step.kind == "wait":  # hovering; the app's rc keeps the drone awake meanwhile
                    end = time.monotonic() + step.seconds
                    while time.monotonic() < end and not self.stopped:
                        time.sleep(0.05)
                elif step.kind == "photo":
                    self.app.camera.photo()
                elif step.kind == "video start" and not self.app.video.recording:
                    self.app.camera.toggle_record()
                    self.started_recording = self.app.video.recording
                elif step.kind == "video stop" and self.app.video.recording:
                    self.app.camera.toggle_record()
                    self.started_recording = False
                elif step.kind == "land":
                    self.current = None
                    return self.app.flight.land()
            if not self.stopped:
                self.tello.log(t("missions.mission_name_done", name=name))
        finally:
            if self.started_recording and self.app.video.recording:
                self.app.camera.toggle_record()  # ended early: don't leave the recording running
            self.current = None
            self.moving = False
            self.started_recording = False

    def status(self):
        """'name: step 2/9 - forward 1 m', or None."""
        if not self.current:
            return None
        name, steps = self.current
        step = min(self.step, len(steps) - 1)
        return t("missions.name_step_step_count_what", name=name, step=step + 1, count=len(steps),
                 what=steps[step].label)
