"""Missions from text files, and throw & go."""

import pytest
from conftest import connect, messages, wait_until

from tello_revived.core import mission_files
from tello_revived.drone.protocol import THROW_AND_GO
from tello_revived.i18n import t


def commands(text):
    return [step.command for step in mission_files.parse(text) if step.command]


def preset(name):
    return [t(n) for n, _, _ in mission_files.PRESETS].index(name)


def fly(app):
    connect(app)
    app.fake.state.update(h=100, tof=100)
    assert wait_until(app, lambda: app.tello.flying)


def write_mission(name, text):
    mission_files.MISSIONS_DIR.mkdir(parents=True, exist_ok=True)
    path = mission_files.MISSIONS_DIR / f"{name}.txt"
    path.write_text(text, encoding="utf-8")
    return path


def test_steps_become_tello_commands_split_to_what_it_accepts():
    text = """# comments and blank lines are fine

    forward 12        # more than 5 m: split into equal pieces
    turn left 450
    up 0,5
    speed 0.3
    """
    assert commands(text) == ["forward 400", "forward 400", "forward 400", "ccw 360", "ccw 90", "up 50", "speed 30"]
    kinds = [step.kind for step in mission_files.parse("photo\nwait 2\nland")]
    assert kinds == ["photo", "wait", "land"]


@pytest.mark.parametrize("text, problem", [
    ("forward 0.1", "Line 1: 0.1 is outside 0.2 to 50 m"),
    ("\njump 3", "Line 2: don't know 'jump 3'"),
    ("turn right lots", "Line 1: 'lots' isn't a number"),
    ("# nothing", "No steps in it"),
])
def test_mistakes_say_which_line(text, problem):
    with pytest.raises(mission_files.MissionError, match=problem):
        mission_files.parse(text)


def test_mission_flies_each_step_after_the_last_is_done(app):
    fly(app)
    app.missions.start(write_mission("route", "forward 1\nturn right 90\nwait 0.3\nback 1"))
    assert wait_until(app, lambda: "Route route done" in messages(app), timeout=10)
    sent = [c for c in app.fake.received if c.split()[0] in ("forward", "cw", "back")]
    assert sent == ["forward 100", "cw 90", "back 100"]
    assert not app.missions.current


def test_mission_needs_the_drone_in_the_air(app):
    connect(app)
    app.missions.start(write_mission("route", "forward 1"))
    assert messages(app)[-1] == "Take off first, then start the route"
    assert not app.missions.current


def test_moving_a_stick_stops_the_mission_and_the_drone(app):
    app.fake.handlers["forward"] = lambda fake, addr: fake.reply_later(addr, "ok", 3.0)  # a long move
    fly(app)
    app.missions.start(write_mission("route", "forward 3\nturn right 90"))
    assert wait_until(app, lambda: app.missions.moving)
    rc_before = len(app.fake.rc)
    wait_until(app, lambda: False, timeout=0.5)
    assert len(app.fake.rc) == rc_before  # no rc while it moves: it would cut the move short
    app.controls.held_scans.add(app.settings["keys"]["forward"])
    assert wait_until(app, lambda: "Autopilot stopped: stick moved" in messages(app))
    app.controls.held_scans.clear()
    assert wait_until(app, lambda: "stop" in app.fake.received)  # hover now
    assert wait_until(app, lambda: not app.missions.current, timeout=5)
    assert "cw 90" not in app.fake.received


def test_a_refused_step_ends_the_mission_with_the_reason(app):
    app.fake.handlers["up"] = lambda fake, addr: "error Out of range"
    fly(app)
    app.missions.start(write_mission("route", "forward 1\nup 2\nforward 1"))
    assert wait_until(app, lambda: any("Autopilot stopped at step 2 (up 2 m): error Out of range" in m
                                       for m in messages(app)), timeout=10)
    assert app.fake.received.count("forward 100") == 1


def test_missions_page_shows_the_ready_made_ones_then_yours(app):
    app.menu.open("Autopilot")
    labels = [t(row.label) for row in app.menu.rows()]
    assert labels[labels.index("Ready-made") + 1:][:5] == ["Look around", "360° video", "Up and down", "Out and back",
                                                          "Small square"]
    assert "None yet: write one as a .txt file in the routes folder" in labels  # nothing written for you
    write_mission("garden", "forward 1\nturn left 90")
    write_mission("broken", "forward lots")
    app.menu.pages._missions = (0.0, [])  # read the folder again now
    labels = [t(row.label) for row in app.menu.rows()]
    assert "garden  (2 steps)" in labels
    assert "broken  (can't fly: see hint)" in labels


def test_ready_made_missions_are_short_and_end_where_they_started():
    for name, what, text in mission_files.PRESETS:
        steps = mission_files.parse(text)
        turns = sum(int(s.command.split()[1]) for s in steps if s.command and s.command.split()[0] in ("cw", "ccw"))
        assert turns % 360 == 0, name  # facing the way it started
        assert not any(s.kind == "land" for s in steps), name  # you land it yourself
        moves = [s.command.split() for s in steps if s.command and s.command.split()[0] in mission_files.MOVES]
        assert all(int(cm) <= 200 for _, cm in moves), name  # never far from you


def test_a_ready_made_mission_flies(app):
    fly(app)
    app.missions.start_preset(preset("Up and down"))
    assert wait_until(app, lambda: "Route Up and down done" in messages(app), timeout=10)
    sent = [c for c in app.fake.received if c.split()[0] in ("speed", "up", "down")]
    assert sent == ["speed 30", "up 100", "down 100"]


def test_throw_and_go_sends_the_app_packet_and_notices_the_flight(app):
    connect(app)
    app.flight.throw_and_go()
    assert wait_until(app, lambda: THROW_AND_GO in app.fake.binary)
    assert wait_until(app, lambda: any(m.startswith("Throw the drone within 5 s") for m in messages(app)))
    app.fake.state.update(h=100, tof=100)  # thrown: it flies
    assert wait_until(app, lambda: messages(app)[-1] == "Flying")


def test_robomaster_tt_uses_throwfly(app):
    app.settings["drone"]["model"] = "tt"
    connect(app)
    app.flight.throw_and_go()
    assert wait_until(app, lambda: "throwfly" in app.fake.received)
    assert not app.fake.binary


def test_360_video_records_while_it_turns(app):
    fly(app)
    assert wait_until(app, app.camera.live, timeout=10), "no video from the fake drone"
    app.missions.start_preset(preset("360° video"))
    assert wait_until(app, lambda: app.video.recording)
    assert wait_until(app, lambda: "Route 360° video done" in messages(app), timeout=10)
    assert "cw 360" in app.fake.received
    assert not app.video.recording


def test_a_recording_the_mission_started_stops_if_you_stop_the_mission(app):
    app.fake.handlers["cw"] = lambda fake, addr: fake.reply_later(addr, "ok", 5.0)  # a slow turn
    fly(app)
    assert wait_until(app, app.camera.live, timeout=10)
    app.missions.start_preset(preset("360° video"))
    assert wait_until(app, lambda: app.missions.moving)
    assert app.video.recording
    app.controls.held_scans.add(app.settings["keys"]["forward"])  # the pilot takes over
    assert wait_until(app, lambda: not app.missions.current, timeout=8)
    app.controls.held_scans.clear()
    assert not app.video.recording
