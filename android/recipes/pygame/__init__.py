"""python-for-android's pygame recipe, with a pygame recent enough for the Python it builds."""

from os.path import join

from pythonforandroid.recipes.pygame import Pygame2Recipe

# pygame 2.6.1's Cython code predates Cython 3.1 (needed for Python 3.14): (file, old, new)
CYTHON_FIXES = [
    # a cdef class with "cdef dict __dict__" gets its dict from Cython now; assigning one is an error
    ("src_c/cython/pygame/_sprite.pyx", "        self.__dict__ = {}\n", "        pass\n"),
]


class PygameRecipe(Pygame2Recipe):
    version = "2.6.1"

    def prebuild_arch(self, arch):
        super().prebuild_arch(arch)
        for name, old, new in CYTHON_FIXES:
            path = join(self.get_build_dir(arch.arch), name)
            with open(path, encoding="utf-8") as f:
                source = f.read()
            with open(path, "w", encoding="utf-8") as f:
                f.write(source.replace(old, new))


recipe = PygameRecipe()
