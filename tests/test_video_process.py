"""The decoder process used on Android (video_process.py). It needs fork: Linux only (also on CI)."""

import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from tello_revived.video import stream as video
from tello_revived.video.process import ProcessVideo

pytestmark = pytest.mark.skipif(not hasattr(os, "fork") or sys.platform == "darwin",
                                reason="needs os.fork (macOS: fork and its GUI libraries don't mix)")
CLIP = Path(__file__).resolve().parent.parent / "assets" / "selftest.h264"

# The tests below run in a Python of their own (test_in_a_fresh_process). Forked from the test run,
# the decoder process inherits the other tests' leftover threads' video objects; its fork clears them,
# and freeing a picture converter whose worker threads only existed in the parent hangs for good
# (seen on Linux: no frames). On a phone the decoder process is forked before any other video.
ALONE = "TELLO_VIDEO_PROCESS_ALONE"
alone = pytest.mark.skipif(not os.environ.get(ALONE), reason="runs in test_in_a_fresh_process")


@pytest.mark.skipif(bool(os.environ.get(ALONE)), reason="this is the fresh process")
def test_in_a_fresh_process():
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", __file__],
                         env={**os.environ, ALONE: "1"}, capture_output=True, text=True, timeout=180)
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.fixture
def streaming(monkeypatch, tmp_path):
    """A ProcessVideo receiving the selftest clip over UDP, like the drone's stream."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    monkeypatch.setattr(video, "VIDEO_URL", f"udp://127.0.0.1:{port}?overrun_nonfatal=1&fifo_size=5000000")
    sending = [True]

    def send():
        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        clip = CLIP.read_bytes()
        while sending[0]:
            for i in range(0, len(clip), 1400):
                out.sendto(clip[i:i + 1400], ("127.0.0.1", port))
            time.sleep(5 / 30)
        out.close()

    threading.Thread(target=send, daemon=True).start()
    v = ProcessVideo(lambda text: None)
    yield v
    sending[0] = False
    v.close()


def wait_for(condition, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


@alone
def test_frames_come_from_the_child_process(streaming):
    assert wait_for(lambda: streaming.frame_id >= 5), "no frames from the decoder process"
    assert streaming.child and streaming.child != os.getpid()
    (w, h), pitch, data = streaming.frame
    assert (w, h) == streaming.native_size and len(data) >= pitch * (h - 1)
    streaming.display_size = (80, 60)  # the window's size: the child scales to it
    assert wait_for(lambda: streaming.frame[0] == (80, 60))


@alone
def test_photo_and_recording_through_the_child(streaming, tmp_path):
    assert wait_for(lambda: streaming.frame_id >= 1)
    size, pitch, data = streaming.snapshot()
    assert size == streaming.native_size and len(data) >= pitch * (size[1] - 1)
    raw = tmp_path / "video_test.h264"
    streaming.start_recording(raw)
    assert streaming.recording
    time.sleep(1.5)
    streaming.stop_recording()
    assert wait_for(lambda: (tmp_path / "video_test.mp4").exists() and not raw.exists())
