"""python-for-android's PyAV recipe, without the extra encoders (x264, libvpx, libshine) it pulls in.

They are only there for the stock FFmpeg recipe's GPL build; android/recipes/ffmpeg doesn't use them.
"""

from os.path import dirname, join

from pythonforandroid.recipes import av as stock

STOCK_DIR = dirname(stock.__file__)


class PyAVRecipe(stock.PyAVRecipe):
    depends = ["python3", "ffmpeg"]
    patches = [join(STOCK_DIR, "libs.patch")]


recipe = PyAVRecipe()
