"""Missions: a route in a text file that the drone flies by itself, one step after another.

A mission file has one step per line (distances in metres, turns in degrees):

    forward 1.5        back / left / right / up / down too
    turn right 90      or turn left
    speed 0.5          metres a second for the moves after it (0.1 to 1)
    photo
    video start        and video stop: a recording (stopped too if the mission ends early)
    wait 2             seconds, hovering
    land

Blank lines and anything after # are ignored. Each move waits for the drone's "ok" before the next
one; moving a stick, landing or the emergency stop ends the mission at once.
"""

import threading
import time

from tello_revived.i18n import N_, t
from tello_revived.config.paths import data_dir

MISSIONS_DIR = data_dir() / "missions"
# the word in a file -> how a step shows it (translated)
MOVES = {"forward": N_("common.forward"), "back": N_("common.back"), "left": N_("common.left"), "right": N_("common.right"),
         "up": N_("missions.up"), "down": N_("missions.down")}
MIN_MOVE, MAX_MOVE = 20, 500  # cm: what the Tello accepts in one command; longer moves are split
MAX_WAIT = 60  # s: the drone lands by itself after 15 s without commands, so waits keep it awake

# Ready-made missions, short and safe enough for a first try: (name, what it does, steps)
PRESETS = [
    (N_("missions.look_around"), N_("missions.turns_on_the_spot_360_degrees_taking_8"),
     "photo\n" + "turn right 45\nphoto\n" * 7 + "turn right 45\n"),
    (N_("missions.video_360"), N_("missions.records_a_video_while_it_turns_on_the"),
     "video start\nwait 1\nturn right 360\nwait 1\nvideo stop\n"),
    (N_("missions.up_and_down"), N_("missions.climbs_1_m_takes_a_photo_and_comes_back"),
     "speed 0.3\nup 1\nwait 1\nphoto\ndown 1\n"),
    (N_("missions.out_and_back"), N_("missions.flies_2_m_forward_and_back_to_where_it"),
     "speed 0.5\nforward 2\nturn right 180\nforward 2\nturn right 180\n"),
    (N_("missions.small_square"), N_("missions.a_1_m_square_with_a_photo_at_each_corner"),
     "speed 0.5\n" + "photo\nforward 1\nturn right 90\n" * 4),
]


class MissionError(ValueError):
    pass


class Step:
    def __init__(self, kind, label, command=None, seconds=0.0):
        self.kind, self.label, self.command, self.seconds = kind, label, command, seconds


def parse(text):
    """[Step] for a mission's text; MissionError says which line is wrong and why."""
    steps = []
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split("#", 1)[0].lower().split()
        if not words:
            continue
        try:
            steps += _parse_step(words)
        except MissionError as e:
            raise MissionError(t("missions.line_line_problem", line=number, problem=e)) from None
    if not steps:
        raise MissionError(t("missions.no_steps_in_it"))
    return steps


def _number(word, lo, hi, unit):
    try:
        value = float(word.replace(",", "."))
    except ValueError:
        raise MissionError(t("missions.word_isnt_a_number", word=word)) from None
    if not lo <= value <= hi:
        raise MissionError(t("missions.value_is_outside_lo_to_hi_unit", value=word, lo=lo, hi=hi, unit=unit))
    return value


def _parse_step(words):
    what, args = words[0], words[1:]
    if what in MOVES and len(args) == 1:
        cm = round(_number(args[0], MIN_MOVE / 100, 50, "m") * 100)
        # the Tello takes 20-500 cm per command: split, keeping every piece at least 20 cm
        pieces = -(-cm // MAX_MOVE)
        sizes = [cm // pieces + (i < cm % pieces) for i in range(pieces)]
        return [Step("move", t("missions.direction_metres_m", direction=t(MOVES[what]), metres=f"{size / 100:g}"),
                     f"{what} {size}") for size in sizes]
    if what == "turn" and len(args) == 2 and args[0] in ("left", "right"):
        degrees = round(_number(args[1], 1, 3600, "°"))
        command = "ccw" if args[0] == "left" else "cw"
        steps = []
        while degrees > 0:
            part = min(degrees, 360)
            steps.append(Step("move", t("missions.turn_direction_degrees", direction=t(MOVES[args[0]]), degrees=part),
                              f"{command} {part}"))
            degrees -= part
        return steps
    if what == "speed" and len(args) == 1:
        speed = _number(args[0], 0.1, 1, "m/s")
        return [Step("move", t("missions.speed_speed_m_s", speed=f"{speed:g}"), f"speed {round(speed * 100)}")]
    if what == "wait" and len(args) == 1:
        seconds = _number(args[0], 0, MAX_WAIT, "s")
        return [Step("wait", t("missions.wait_seconds_s", seconds=f"{seconds:g}"), seconds=seconds)]
    if what == "photo" and not args:
        return [Step("photo", t("missions.photo"))]
    if what == "video" and args in (["start"], ["stop"]):
        return [Step(f"video {args[0]}", t("missions.start_video") if args[0] == "start" else t("missions.stop_video"))]
    if what == "land" and not args:
        return [Step("land", t("missions.land"))]
    raise MissionError(t("missions.dont_know_step", step=" ".join(words)))


def mission_files():
    """Your own missions: the missions folder's .txt files, sorted."""
    try:
        MISSIONS_DIR.mkdir(parents=True, exist_ok=True)
        return sorted(MISSIONS_DIR.glob("*.txt"))
    except OSError:
        return []


def load(path):
    try:
        return parse(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise MissionError(e.strerror or str(e)) from None


class MissionActions:
    """Part of App: flying a mission, and stopping it when the pilot takes over."""

    mission = None  # (name, [Step]) while one runs
    mission_step = 0
    mission_moving = False  # a move command is out: no rc until it's answered
    mission_recording = False  # the mission started the recording that's running

    def start_mission(self, path):
        """Fly one of your missions (a .txt file in the missions folder)."""
        try:
            steps = load(path)
        except MissionError as e:
            return self.tello.log(t("missions.mission_name_problem", name=path.stem, problem=e))
        self._start_mission(path.stem, steps)

    def start_preset(self, number):
        """Fly one of the ready-made missions (PRESETS)."""
        name, _, text = PRESETS[number]
        self._start_mission(t(name), parse(text))

    def _start_mission(self, name, steps):
        if self.mission:
            return self.tello.log(t("missions.a_mission_is_already_running"))
        if not self.tello.flying or self.landing:
            return self.tello.log(t("missions.take_off_first_then_start_the_mission"))
        self.mission, self.mission_step = (name, steps), 0
        self.mission_stopped = False
        self.tello.log(t("missions.mission_name_count_steps", name=name, count=len(steps)))
        threading.Thread(target=self._fly_mission, daemon=True).start()

    def stop_mission(self, reason):
        if not self.mission or self.mission_stopped:
            return
        self.mission_stopped = True
        if self.mission_moving:
            self.tello.send("stop")  # hover now, instead of finishing the move (SDK 2.0 and later)
        self.tello.log(t("missions.mission_stopped_reason", reason=reason))

    def _fly_mission(self):
        name, steps = self.mission
        try:
            for i, step in enumerate(steps):
                if self.mission_stopped:
                    return
                self.mission_step = i
                if not self.tello.flying:
                    return self.tello.log(t("missions.mission_stopped_the_drone_isnt_flying"))
                if step.kind == "move":
                    self.mission_moving = True
                    try:
                        reply = self.tello.query(step.command, 30.0)
                    finally:
                        self.mission_moving = False
                    if self.mission_stopped:
                        return
                    if reply != "ok":
                        self.tello.log(t("missions.mission_stopped_at_step_step_what_reply", step=i + 1,
                                         what=step.label, reply=reply or t("common.no_reply")))
                        self.alert("error")
                        return
                elif step.kind == "wait":  # hovering; the app's rc keeps the drone awake meanwhile
                    end = time.monotonic() + step.seconds
                    while time.monotonic() < end and not self.mission_stopped:
                        time.sleep(0.05)
                elif step.kind == "photo":
                    self.photo()
                elif step.kind == "video start" and not self.video.recording:
                    self.toggle_record()
                    self.mission_recording = self.video.recording
                elif step.kind == "video stop" and self.video.recording:
                    self.toggle_record()
                    self.mission_recording = False
                elif step.kind == "land":
                    self.mission = None
                    return self.land()
            if not self.mission_stopped:
                self.tello.log(t("missions.mission_name_done", name=name))
        finally:
            if self.mission_recording and self.video.recording:
                self.toggle_record()  # ended early: don't leave the recording running
            self.mission = None
            self.mission_moving = False
            self.mission_recording = False

    def mission_status(self):
        """'name: step 2/9 - forward 1 m', or None."""
        if not self.mission:
            return None
        name, steps = self.mission
        step = min(self.mission_step, len(steps) - 1)
        return t("missions.name_step_step_count_what", name=name, step=step + 1, count=len(steps),
                 what=steps[step].label)

