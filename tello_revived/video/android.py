"""What decoding the video needs on a phone: the fast CPU cores, and the phone's own decoder."""

import os
from pathlib import Path

import av

# Android's hardware decoder through FFmpeg: off for now. On a Pixel 8 Pro the first decode call never
# returned (no frame, no error, no MediaCodec activity in the log), so the video froze.
HARDWARE_DECODING = False


def use_fast_cores():
    """Phones mix slow and fast CPU cores, and the video thread was landing on the slow ones (decoding and
    converting took 40 ms a frame, more than the 33 between the drone's frames). Keep it off them."""
    cores = {}
    for path in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/cpufreq/cpuinfo_max_freq"):
        try:
            cores[int(path.parent.parent.name[3:])] = int(path.read_text())
        except (OSError, ValueError):
            pass
    fast = {core for core, freq in cores.items() if freq > min(cores.values(), default=0)}
    try:
        if fast:
            os.sched_setaffinity(0, fast)  # 0: this thread
        print(f"video thread on cores {sorted(os.sched_getaffinity(0))} of {sorted(cores)}")
    except (AttributeError, OSError) as e:
        print(f"video thread: couldn't choose cores ({e})")


def hardware_decoder():
    """Android: the phone's own H.264 decoder (MediaCodec, through FFmpeg), or None for software.
    FFmpeg needs the app's Java VM for it, which PyAV doesn't hand over, so it's passed here."""
    try:
        import ctypes

        vms, count = (ctypes.c_void_p * 1)(), ctypes.c_int()
        ctypes.CDLL("libnativehelper.so").JNI_GetCreatedJavaVMs(vms, 1, ctypes.byref(count))
        if not count.value:
            raise OSError("no Java VM")
        ctypes.CDLL("libavcodec.so").av_jni_set_java_vm(vms[0], None)
        decoder = av.CodecContext.create("h264_mediacodec", "r")
        print("video: hardware decoder (MediaCodec)")
        return decoder
    except Exception as e:
        print(f"video: software decoder (no hardware one: {e})")
        return None
