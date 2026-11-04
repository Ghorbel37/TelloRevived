"""Android: receiving and decoding the video in a child process.

On a phone, drawing the HUD keeps Python's interpreter lock for several milliseconds at a time
(pygame draws in plain C there), and the video thread had to wait for it after every decode and
convert: 40 ms a frame instead of about 20, against 33 ms between the drone's frames. A child
process has an interpreter of its own, so the two no longer wait on each other.

It's built from plain os.fork, pipes and shared memory: Android has no POSIX named semaphores, which
multiprocessing's locks and queues need. Frames go through shared memory, two slots in turn; short
text lines go both ways through pipes:

    app -> child   size W H | rec PATH | stop | photo | quit
    child -> app   f SLOT W H PITCH RECEIVED FPS NATIVE_W NATIVE_H | p W H PITCH | s (recording closed)

If the child can't start, or stops, the app decodes in its own process instead (video.Video).
"""

import mmap
import os
import select
import threading
import time
import warnings
from collections import deque

import av

from tello_revived import video
from tello_revived.video import CatchUp, Video

SLOT = 1280 * 960 * 3  # bytes: room for one RGB frame (the Tello sends 960x720)
CONVERT_THREADS = 4  # FFmpeg threads converting each frame to RGB


class ProcessVideo(Video):
    """Video, decoded in a child process (same interface)."""

    def __init__(self, log):
        self.child = None  # its pid, while it runs
        self.memory = mmap.mmap(-1, 3 * SLOT)  # anonymous and shared with the child: two frames and a photo
        self.photo = None  # (size, pitch) of the last photo the child wrote
        self.photo_ready = threading.Event()
        self.rec_closed = threading.Event()
        self.sent_size = None
        super().__init__(log)  # starts _loop in a thread

    # ---- app side ----------------------------------------------------------

    def _loop(self):
        try:
            self._start_child()
        except OSError as e:
            print(f"video: no decoder process ({e}), decoding in the app")
            return super()._loop()
        self._read_child()
        if self.running:  # it stopped by itself
            print("video: the decoder process stopped, decoding in the app")
            self.child = None
            super()._loop()

    def _start_child(self):
        cmd_read, self.cmd_write = os.pipe()
        self.msg_read, msg_write = os.pipe()
        with warnings.catch_warnings():
            # Python warns that forking a multi-threaded process can deadlock the child. The child only
            # runs this thread's code and touches none of the app's locks, pygame or SDL.
            warnings.simplefilter("ignore", DeprecationWarning)
            pid = os.fork()
        if pid == 0:  # the child: only this thread exists in it
            os.close(self.cmd_write)
            os.close(self.msg_read)
            try:
                _child(self.memory, cmd_read, msg_write)
            finally:
                os._exit(0)  # never run the app's clean-up (pygame, SDL) in the child
        os.close(cmd_read)
        os.close(msg_write)
        self.child = pid
        print(f"video: decoding in process {pid}")

    def _send(self, line):
        try:
            os.write(self.cmd_write, (line + "\n").encode())
        except OSError:
            pass  # the child is gone; _read_child notices

    def _read_child(self):
        pending = b""
        while self.running:
            if self.display_size != self.sent_size:
                self.sent_size = self.display_size
                self._send(f"size {self.sent_size[0]} {self.sent_size[1]}")
            if not select.select([self.msg_read], [], [], 0.05)[0]:
                continue
            data = os.read(self.msg_read, 65536)
            if not data:
                break  # the child exited
            pending += data
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                self._handle(line.decode().split())
        try:
            os.waitpid(self.child, os.WNOHANG)
        except ChildProcessError:
            pass

    def _handle(self, words):
        if words[0] == "f":
            slot, w, h, pitch = map(int, words[1:5])
            received, fps = float(words[5]), float(words[6])
            native = (int(words[7]), int(words[8]))
            start = slot * SLOT
            data = bytes(self.memory[start:start + pitch * h])
            now = time.monotonic()
            with self.lock:
                self.frame = ((w, h), pitch, data)
                self.frame_received = received
                self.native_size = native
                self.frame_id += 1
                self.frame_time = now
                self.fps = fps
        elif words[0] == "p":
            w, h, pitch = map(int, words[1:4])
            self.photo = ((w, h), pitch)
            self.photo_ready.set()
        elif words[0] == "s":
            self.rec_closed.set()

    def snapshot(self):
        if not self.child:
            return super().snapshot()
        self.photo_ready.clear()
        self._send("photo")
        if not self.photo_ready.wait(1.5):
            return None
        (w, h), pitch = self.photo
        return (w, h), pitch, bytes(self.memory[2 * SLOT:2 * SLOT + pitch * h])

    def start_recording(self, path):
        if not self.child:
            return super().start_recording(path)
        with self.lock:
            self.rec_path = path
            self.rec_file = path  # truthy while recording (the child has the file)
            self.rec_start = time.monotonic()
        self._send(f"rec {path}")

    def stop_recording(self):
        if not self.child:
            return super().stop_recording()
        with self.lock:
            recording, path = self.rec_file, self.rec_path
            self.rec_file = None
        if recording:
            self.rec_closed.clear()
            self._send("stop")
            threading.Thread(target=self._finish_after_close, args=(path,), daemon=True).start()

    def _finish_after_close(self, path):
        self.rec_closed.wait(3.0)  # the child has closed the file
        self._finish_recording(path)

    def close(self):
        self.stop_recording()
        self.running = False
        if self.child:
            self._send("quit")


# ---- child side ------------------------------------------------------------

def _child(memory, cmds, msgs):
    """The decoder process: receive, decode, convert, and put frames in shared memory."""
    Video._use_fast_cores()
    state ={"size": None, "rec": None, "last": None, "quit": False}
    send = lambda line: os.write(msgs, (line + "\n").encode())
    pending = [b""]

    def commands():
        """Act on what the app sent; False once the app is gone or said quit."""
        while select.select([cmds], [], [], 0)[0]:
            data = os.read(cmds, 4096)
            if not data:
                return False  # the app exited
            pending[0] += data
        while b"\n" in pending[0]:
            line, pending[0] = pending[0].split(b"\n", 1)
            word, _, rest = line.decode().partition(" ")
            if word == "size":
                w, h = map(int, rest.split())
                state["size"] = (w, h)
            elif word == "rec":
                state["rec"] = open(rest, "wb")
            elif word == "stop":
                if state["rec"]:
                    state["rec"].close()
                    state["rec"] = None
                send("s")
            elif word == "photo" and state["last"] is not None:
                plane = state["last"].reformat(format="rgb24").planes[0]
                data = bytes(plane)
                if len(data) <= SLOT:
                    memory[2 * SLOT:2 * SLOT + len(data)] = data
                    send(f"p {state['last'].width} {state['last'].height} {plane.line_size}")
            elif word == "quit":
                return False
        return True

    slot = 0
    while True:
        if not commands():
            return
        try:
            container = av.open(video.VIDEO_URL, format="h264", timeout=(3.0, 3.0),
                                options={"fflags": "nobuffer", "flags": "low_delay"})
        except Exception:
            time.sleep(0.2)
            continue  # nothing arriving yet
        try:
            stream = container.streams.video[0]
            stream.codec_context.thread_count = 1
            frame_times = deque(maxlen=30)
            fps = 0.0
            catch_up = CatchUp()
            done = shown = time.monotonic()
            stats = {"frames": 0, "skipped": 0, "decode": 0.0, "convert": 0.0, "since": done}
            for packet in container.demux(stream):
                received = time.monotonic()
                if not commands():
                    return
                behind = catch_up.behind(received, done)
                if state["rec"] and packet.size:
                    state["rec"].write(bytes(packet))
                try:
                    frames = packet.decode()
                except Exception:
                    done = time.monotonic()
                    continue
                decoded = time.monotonic()
                stats["decode"] += decoded - received
                for f in frames:
                    stats["frames"] += 1
                    state["last"] = f
                    if behind and decoded - shown < 0.25:
                        stats["skipped"] += 1
                        continue
                    size = state["size"] or (f.width, f.height)
                    # this process has the CPU to itself: spread the conversion over several (fast)
                    # cores, which took it from 21 ms a frame on one core
                    plane = f.reformat(width=size[0], height=size[1], format="rgb24",
                                       threads=CONVERT_THREADS).planes[0]
                    data = bytes(plane)
                    if len(data) > SLOT:
                        continue
                    memory[slot * SLOT:slot * SLOT + len(data)] = data
                    shown = time.monotonic()
                    frame_times.append(shown)
                    if len(frame_times) > 1:
                        fps = (len(frame_times) - 1) / (frame_times[-1] - frame_times[0])
                    send(f"f {slot} {size[0]} {size[1]} {plane.line_size} {received} {fps} {f.width} {f.height}")
                    slot = 1 - slot
                    stats["convert"] += shown - decoded
                done = time.monotonic()
                catch_up.took(done - received)
                if done - stats["since"] > 5:  # in the phone's log, like Video._loop
                    n = max(1, stats["frames"])
                    print(f"video process: {stats['frames']} frames, decode {stats['decode'] / n * 1000:.1f} ms, "
                          f"convert {stats['convert'] / max(1, n - stats['skipped']) * 1000:.1f} ms, "
                          f"skipped {stats['skipped']}, {fps:.0f} fps shown")
                    stats.update(frames=0, skipped=0, decode=0.0, convert=0.0, since=done)
        except Exception:
            pass  # stream timed out / dropped; reopen
        finally:
            container.close()
