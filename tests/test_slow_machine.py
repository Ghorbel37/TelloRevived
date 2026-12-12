"""The video on slow or coarse-clocked computers: it keeps showing, live, and never drops the stream."""

import time

import pytest

from conftest import connect, wait_until
from tello_revived.video import stream

SLOW = 0.05  # s to decode each packet: more than the 33 ms between the drone's frames


class SlowPacket:
    def __init__(self, packet):
        self.packet = packet
        self.size = packet.size

    def __bytes__(self):
        return bytes(self.packet)

    def decode(self):
        time.sleep(SLOW)
        return self.packet.decode()


class SlowContainer:
    def __init__(self, container):
        self.container = container
        self.streams = container.streams

    def demux(self, video):
        for packet in self.container.demux(video):
            yield SlowPacket(packet)

    def close(self):
        self.container.close()


@pytest.fixture
def stream_opens(monkeypatch):
    """Times the video stream was opened. Opening it before the drone sends any video can time out and
    be tried again; once there's a picture, opening it again means that something went wrong."""
    opens = []
    real_open = stream.av.open
    monkeypatch.setattr(stream.av, "open", lambda *a, **k: (opens.append(1), real_open(*a, **k))[1])
    return opens


def flying(app):
    connect(app)
    app.fake.state.update(h=100, tof=100)
    assert wait_until(app, app.camera.live, timeout=15), "no frame ever shown"


def test_frame_rate_of_frames_shown_at_the_same_moment():
    assert stream.frame_rate([]) == 0.0
    assert stream.frame_rate([5.0]) == 0.0
    assert stream.frame_rate([5.0, 5.0, 5.0]) == 0.0  # no division by zero
    assert stream.frame_rate([5.0, 5.5, 6.0]) == 2.0


def test_coarse_clock_does_not_drop_the_stream(stream_opens, app, monkeypatch):
    # time.monotonic on Windows before Python 3.13: ticks every 15.6 ms, so frames done together
    # read as 0 s apart. That once divided by zero, and the stream was dropped and reopened.
    real = stream.clock
    monkeypatch.setattr(stream, "clock", lambda: real() // 0.015625 * 0.015625)
    flying(app)
    opens = len(stream_opens)
    assert wait_until(app, lambda: app.video.fps, timeout=10)
    wait_until(app, lambda: False, timeout=2)
    assert len(stream_opens) == opens
    assert app.camera.live()


def test_video_still_shows_when_decoding_cant_keep_up(app, monkeypatch):
    real_open = stream.av.open
    monkeypatch.setattr(stream.av, "open", lambda *a, **k: SlowContainer(real_open(*a, **k)))
    flying(app)
    assert wait_until(app, lambda: app.hud.video.delay is not None and app.video.fps, timeout=10)
    shown = app.video.frame_id
    wait_until(app, lambda: False, timeout=2)
    assert app.video.frame_id - shown >= 4  # keeps coming: at least one every 0.25 s
    assert app.camera.live()
