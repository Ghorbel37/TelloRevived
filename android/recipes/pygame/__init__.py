"""python-for-android's pygame recipe, with a pygame recent enough for the Python it builds."""

from os.path import join

from pythonforandroid.recipes.pygame import Pygame2Recipe

# pygame 2.6.1's Cython code predates Cython 3.1 (needed for Python 3.14): (file, old, new)
CYTHON_FIXES = [
    # a cdef class with "cdef dict __dict__" gets its dict from Cython now; assigning one is an error
    ("src_c/cython/pygame/_sprite.pyx", "        self.__dict__ = {}\n", "        pass\n"),
    # the SSE2 blitters translated to NEON (sse2neon) crash on Android phones (seen on a Pixel 8 Pro):
    # report no NEON, so pygame blends with its plain C code instead
    ("src_c/alphablit.c", "    return SDL_HasNEON();\n", "    return 0; /* Android: no sse2neon blits */\n"),
    ("src_c/alphablit.c", "== 4) && SDL_HasNEON()) {", "== 4) && 0) {"),
]
# pygame's Android template leaves out the SIMD blitters that surface.c calls since pygame 2.6
# (on ARM they compile through sse2neon), so loading pygame.surface fails without them
SURFACE = ("surface src_c/surface.c",
           "surface src_c/simd_blitters_sse2.c src_c/simd_blitters_avx2.c src_c/surface.c")


class PygameRecipe(Pygame2Recipe):
    version = "2.6.1"

    def prebuild_arch(self, arch):
        super().prebuild_arch(arch)  # writes the Setup file from the Android template
        for name, old, new in CYTHON_FIXES + [("Setup", *SURFACE)]:
            path = join(self.get_build_dir(arch.arch), name)
            with open(path, encoding="utf-8") as f:
                source = f.read()
            if old in source:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(source.replace(old, new))
            elif new not in source:
                raise RuntimeError(f"pygame recipe: {name} has changed, update the fix for it")


recipe = PygameRecipe()
