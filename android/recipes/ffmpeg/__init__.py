"""python-for-android's FFmpeg recipe, cut down to what the app needs, like tools/build_ffmpeg.sh.

The stock recipe turns on OpenSSL with --enable-nonfree (because Python brings OpenSSL along) and,
for PyAV, the GPL encoders x264, libvpx and libshine. That FFmpeg says "nonfree and unredistributable"
about itself, so the APK couldn't be shared. This one has the H.264 decoder (software and the phone's
MediaCodec), the raw H.264 input, mp4 output and nothing else: plain LGPL, and much smaller.
"""

from multiprocessing import cpu_count
from os.path import dirname, join, realpath

import sh
from pythonforandroid.recipes import ffmpeg as stock
from pythonforandroid.toolchain import current_directory, shprint

STOCK_DIR = dirname(stock.__file__)


class FFmpegRecipe(stock.FFMpegRecipe):
    opts_depends = []
    # the stock recipe's patches (its configure fix and the Android 15 MediaCodec fix), from its folder
    patches = [join(STOCK_DIR, "patches", name) for name in
               ("configure.patch", "backport-Android15-MediaCodec-fix.patch")]
    # no ffmpeg program: the app only uses the libraries
    built_libraries = {name: "./lib" for name in stock.FFMpegRecipe._libs if name != "libffmpegbin.so"}

    def build_arch(self, arch):
        with current_directory(self.get_build_dir(arch.arch)):
            env = arch.get_env()
            flags = [
                "--enable-shared", "--disable-static", "--disable-programs", "--disable-doc",
                "--disable-debug", "--disable-symver", "--enable-pic", "--enable-small",
                # nothing from the build machine or the other recipes (OpenSSL), only what's listed
                "--disable-autodetect", "--disable-everything",
                "--enable-jni", "--enable-mediacodec",
                "--enable-decoder=h264,h264_mediacodec", "--enable-parser=h264",
                "--enable-demuxer=h264", "--enable-muxer=mp4", "--enable-protocol=udp,file",
                "--enable-bsf=extract_extradata,h264_mp4toannexb",
                # android
                "--target-os=android", "--enable-cross-compile",
                f"--cross-prefix={arch.target}-", "--arch=aarch64", "--enable-neon",
                f"--strip={self.ctx.ndk.llvm_strip}", f"--nm={self.ctx.ndk.llvm_nm}",
                f"--sysroot={self.ctx.ndk.sysroot}", f"--prefix={realpath('.')}",
            ]
            if "arm64" not in arch.arch:
                raise RuntimeError("ffmpeg recipe: only arm64-v8a is set up (android.archs)")
            shprint(sh.Command("./configure"), *flags, _env=env)
            shprint(sh.make, "-j", str(cpu_count()), _env=env)
            shprint(sh.make, "install", _env=env)


recipe = FFmpegRecipe()
