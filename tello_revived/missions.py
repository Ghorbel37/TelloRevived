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
from tello_revived.paths import data_dir

MISSIONS_DIR = data_dir() / "missions"
# the word in a file -> how a step shows it (translated)
MOVES = {"forward": N_("forward"), "back": N_("back"), "left": N_("left"), "right": N_("right"),
         "up": N_("up"), "down": N_("down")}
MIN_MOVE, MAX_MOVE = 20, 500  # cm: what the Tello accepts in one command; longer moves are split
MAX_WAIT = 60  # s: the drone lands by itself after 15 s without commands, so waits keep it awake

# Ready-made missions, short and safe enough for a first try: (name, what it does, steps)
PRESETS = [
    (N_("Look around"), N_("Turns on the spot, 360 degrees, taking 8 photos. It doesn't move away"),
     "photo\n" + "turn right 45\nphoto\n" * 7 + "turn right 45\n"),
    (N_("360° video"), N_("Records a video while it turns on the spot, 360 degrees"),
     "video start\nwait 1\nturn right 360\nwait 1\nvideo stop\n"),
    (N_("Up and down"), N_("Climbs 1 m, takes a photo, and comes back down"),
     "speed 0.3\nup 1\nwait 1\nphoto\ndown 1\n"),
    (N_("Out and back"), N_("Flies 2 m forward and back to where it started. Needs 2.5 m of space ahead"),
     "speed 0.5\nforward 2\nturn right 180\nforward 2\nturn right 180\n"),
    (N_("Small square"), N_("A 1 m square with a photo at each corner. Needs 1.5 m ahead and to the right"),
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
            raise MissionError(t("Line {line}: {problem}", line=number, problem=e)) from None
    if not steps:
        raise MissionError(t("No steps in it"))
    return steps


def _number(word, lo, hi, unit):
    try:
        value = float(word.replace(",", "."))
    except ValueError:
        raise MissionError(t("'{word}' isn't a number", word=word)) from None
    if not lo <= value <= hi:
        raise MissionError(t("{value} is outside {lo} to {hi} {unit}", value=word, lo=lo, hi=hi, unit=unit))
    return value


def _parse_step(words):
    what, args = words[0], words[1:]
    if what in MOVES and len(args) == 1:
        cm = round(_number(args[0], MIN_MOVE / 100, 50, "m") * 100)
        # the Tello takes 20-500 cm per command: split, keeping every piece at least 20 cm
        pieces = -(-cm // MAX_MOVE)
        sizes = [cm // pieces + (i < cm % pieces) for i in range(pieces)]
        return [Step("move", t("{direction} {metres} m", direction=t(MOVES[what]), metres=f"{size / 100:g}"),
                     f"{what} {size}") for size in sizes]
    if what == "turn" and len(args) == 2 and args[0] in ("left", "right"):
        degrees = round(_number(args[1], 1, 3600, "°"))
        command = "ccw" if args[0] == "left" else "cw"
        steps = []
        while degrees > 0:
            part = min(degrees, 360)
            steps.append(Step("move", t("turn {direction} {degrees}°", direction=t(MOVES[args[0]]), degrees=part),
                              f"{command} {part}"))
            degrees -= part
        return steps
    if what == "speed" and len(args) == 1:
        speed = _number(args[0], 0.1, 1, "m/s")
        return [Step("move", t("speed {speed} m/s", speed=f"{speed:g}"), f"speed {round(speed * 100)}")]
    if what == "wait" and len(args) == 1:
        seconds = _number(args[0], 0, MAX_WAIT, "s")
        return [Step("wait", t("wait {seconds} s", seconds=f"{seconds:g}"), seconds=seconds)]
    if what == "photo" and not args:
        return [Step("photo", t("photo"))]
    if what == "video" and args in (["start"], ["stop"]):
        return [Step(f"video {args[0]}", t("start video") if args[0] == "start" else t("stop video"))]
    if what == "land" and not args:
        return [Step("land", t("land"))]
    raise MissionError(t("don't know '{step}'", step=" ".join(words)))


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
            return self.tello.log(t("Mission {name}: {problem}", name=path.stem, problem=e))
        self._start_mission(path.stem, steps)

    def start_preset(self, number):
        """Fly one of the ready-made missions (PRESETS)."""
        name, _, text = PRESETS[number]
        self._start_mission(t(name), parse(text))

    def _start_mission(self, name, steps):
        if self.mission:
            return self.tello.log(t("A mission is already running"))
        if not self.tello.flying or self.landing:
            return self.tello.log(t("Take off first, then start the mission"))
        self.mission, self.mission_step = (name, steps), 0
        self.mission_stopped = False
        self.tello.log(t("Mission {name}: {count} steps", name=name, count=len(steps)))
        threading.Thread(target=self._fly_mission, daemon=True).start()

    def stop_mission(self, reason):
        if not self.mission or self.mission_stopped:
            return
        self.mission_stopped = True
        if self.mission_moving:
            self.tello.send("stop")  # hover now, instead of finishing the move (SDK 2.0 and later)
        self.tello.log(t("Mission stopped: {reason}", reason=reason))

    def _fly_mission(self):
        name, steps = self.mission
        try:
            for i, step in enumerate(steps):
                if self.mission_stopped:
                    return
                self.mission_step = i
                if not self.tello.flying:
                    return self.tello.log(t("Mission stopped: the drone isn't flying"))
                if step.kind == "move":
                    self.mission_moving = True
                    try:
                        reply = self.tello.query(step.command, 30.0)
                    finally:
                        self.mission_moving = False
                    if self.mission_stopped:
                        return
                    if reply != "ok":
                        self.tello.log(t("Mission stopped at step {step} ({what}): {reply}", step=i + 1,
                                         what=step.label, reply=reply or t("no reply")))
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
                self.tello.log(t("Mission {name} done", name=name))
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
        return t("{name}: step {step}/{count} - {what}", name=name, step=step + 1, count=len(steps),
                 what=steps[step].label)

