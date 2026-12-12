"""Receiving, decoding and recording the drone's H.264 video stream."""

import threading
import time
from collections import deque

import av

from tello_revived.config.paths import ANDROID
from tello_revived.i18n import t
from tello_revived.video import android
from tello_revived.video.recording import remux_to_mp4

VIDEO_URL = "udp://0.0.0.0:11111?overrun_nonfatal=1&fifo_size=5000000"
BEHIND = 0.003  # s: a packet waiting less than this after the last one was done was already there
FRAME_TIME = 1 / 30  # s between the drone's frames
# The clock for frame timings. Not time.monotonic: on Windows before Python 3.13 it ticks only every
# 15.6 ms, so frames done together seemed 0 s apart (the frame rate divided by zero, and the stream
# was dropped and reopened, seconds without video) and the catch-up misjudged what was waiting.
clock = time.perf_counter


def frame_rate(times):
    """Frames a second, from when the last few frames were shown; 0 until they span some time."""
    span = times[-1] - times[0] if len(times) > 1 else 0.0
    return (len(times) - 1) / span if span > 0 else 0.0


class CatchUp:
    """Whether to skip converting (and drawing) a frame to catch up with the stream.

    Only when it's needed: when decoding and converting take longer than the drone's frames on average,
    or a backlog has built up. The Wi-Fi often delivers two or three frames at once, and skipping
    every frame that was already waiting dropped far more frames than needed (a Pixel 8 Pro did 21 ms
    a frame, well within 33, yet showed 15-27 fps)."""

    def __init__(self):
        self.work = 0.0  # seconds a packet takes, smoothed
        self.waiting = 0  # packets in a row that were already there

    def behind(self, received, done):
        """received: when this packet came out of the demuxer; done: when the last one was finished."""
        self.waiting = self.waiting + 1 if received - done < BEHIND else 0
        return self.waiting > 0 and (self.work > 0.9 * FRAME_TIME or self.waiting >= 4)

    def took(self, seconds):
        self.work = 0.9 * self.work + 0.1 * seconds


class Video:
    """Receives and decodes the H.264 stream; optionally records the raw stream to disk."""

    def __init__(self, log):
        self.log = log
        self.lock = threading.Lock()
        self.frame = None  # ((width, height), row pitch, rgb bytes), already scaled for the window
        self.raw_frame = None  # the last decoded frame at full size, for photos
        self.native_size = None  # the stream's own size
        self.display_size = None  # set by the HUD: the size the window shows the video at
        self.frame_id = 0
        self.frame_received = 0.0  # when the packet behind the latest frame arrived (for the app delay)
        self.frame_time = 0.0
        self.fps = 0.0
        self.rec_file = None
        self.rec_path = None
        self.rec_start = 0.0
        self.running = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        hardware = None
        if ANDROID:
            android.use_fast_cores()
            hardware = android.hardware_decoder() if android.HARDWARE_DECODING else None
        while self.running:
            try:
                container = av.open(VIDEO_URL, format="h264", timeout=(3.0, 3.0),
                                    options={"fflags": "nobuffer", "flags": "low_delay"})
            except Exception:
                time.sleep(0.2)
                continue  # nothing arriving yet
            try:
                stream = container.streams.video[0]
                # One decoder thread: this small stream decodes in a few ms, while FFmpeg's default
                # (a thread per CPU core) wastes CPU and holds frames back, adding delay.
                stream.codec_context.thread_count = 1
                frame_times = deque(maxlen=30)
                catch_up = CatchUp()
                done = clock()
                stats = {"frames": 0, "skipped": 0, "decode": 0.0, "convert": 0.0, "since": done}
                for packet in container.demux(stream):
                    received = clock()
                    if not self.running:
                        break
                    behind = catch_up.behind(received, done)  # then don't convert (or draw) this one
                    with self.lock:
                        if self.rec_file and packet.size:
                            self.rec_file.write(bytes(packet))
                    try:
                        if hardware:
                            try:
                                frames = hardware.decode(packet)
                            except Exception as e:  # back to software; it picks up at the next keyframe
                                print(f"video: hardware decoder failed ({e}), using software")
                                hardware = None
                                frames = packet.decode()
                        else:
                            frames = packet.decode()
                    except Exception:
                        done = clock()
                        continue  # corrupted packet (Wi-Fi loss) - next keyframe fixes it
                    decoded = clock()
                    stats["decode"] += decoded - received
                    for f in frames:
                        stats["frames"] += 1
                        if behind and decoded - self.frame_time < 0.25:  # still show one now and then
                            stats["skipped"] += 1
                            with self.lock:
                                self.raw_frame = f  # photos get the newest frame anyway
                            continue
                        # convert to RGB and scale to the window in one FFmpeg step, here rather
                        # than in the drawing loop
                        size = self.display_size or (f.width, f.height)
                        plane = f.reformat(width=size[0], height=size[1], format="rgb24").planes[0]
                        rgb = bytes(plane)
                        now = clock()
                        frame_times.append(now)
                        self.fps = frame_rate(frame_times) or self.fps
                        with self.lock:
                            self.frame = (size, plane.line_size, rgb)
                            self.frame_received = received
                            self.raw_frame = f
                            self.native_size = (f.width, f.height)
                            self.frame_id += 1
                            self.frame_time = now
                        stats["convert"] += now - decoded
                        stats["format"] = f"{f.format.name} {f.width}x{f.height} -> {size}"
                    done = clock()
                    catch_up.took(done - received)
                    if ANDROID and done - stats["since"] > 5:  # timings in the phone's log (adb logcat)
                        n = max(1, stats["frames"])
                        print(f"video: {stats['frames']} frames, decode {stats['decode'] / n * 1000:.1f} ms, "
                              f"convert {stats['convert'] / max(1, n - stats['skipped']) * 1000:.1f} ms, "
                              f"skipped {stats['skipped']}, {self.fps:.0f} fps shown, {stats.get('format')}, "
                              f"{'hardware' if hardware else 'software'}")
                        stats.update(frames=0, skipped=0, decode=0.0, convert=0.0, since=done)
            except Exception:
                pass  # stream timed out / dropped; reopen
            finally:
                container.close()

    def frame_age(self):
        """Seconds since the latest frame was shown (a large number before the first)."""
        return clock() - self.frame_time

    def snapshot(self):
        """The latest frame at full size as ((width, height), pitch, rgb bytes), or None."""
        with self.lock:
            f = self.raw_frame
        if f is None:
            return None
        plane = f.reformat(format="rgb24").planes[0]
        return (f.width, f.height), plane.line_size, bytes(plane)

    @property
    def recording(self):
        return self.rec_file is not None

    def start_recording(self, path):
        with self.lock:
            self.rec_path = path
            self.rec_file = open(path, "wb")
            self.rec_start = time.monotonic()

    def stop_recording(self):
        with self.lock:
            f, path = self.rec_file, self.rec_path
            self.rec_file = None
        if f:
            f.close()
            threading.Thread(target=self._finish_recording, args=(path,), daemon=True).start()

    def _finish_recording(self, raw):
        mp4 = raw.with_suffix(".mp4")
        try:
            remux_to_mp4(raw, mp4)
            raw.unlink()
            self.log(t("common.saved_file", file=mp4.name))
        except Exception as e:
            self.log(t("video.kept_raw_file_mp4_failed_error", file=raw.name, error=e))

    def close(self):
        self.stop_recording()
        self.running = False
