"""The layers described in docs/development.md: a package only imports from lower layers (or itself)."""

import ast
from pathlib import Path

import tello_revived

PACKAGE = Path(tello_revived.__file__).parent

LAYERS = [  # lowest first
    {"config"},
    {"i18n"},
    {"drone", "video", "telemetry", "system"},
    {"core", "input"},
    {"ui"},
    {"app"},
    {"cli"},
    {"__main__"},
]
LEVEL = {name: level for level, names in enumerate(LAYERS) for name in names}


def top_level_names():
    """Every package and module directly in tello_revived/."""
    return {p.stem for p in PACKAGE.glob("*.py") if p.stem != "__init__"} | {
        p.parent.name for p in PACKAGE.glob("*/__init__.py")}


def imported_parts(path):
    """(line, name) for each package or module of the app that a file imports, inside functions too."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}:{node.lineno}: use the full name, not a relative import"
            modules = [f"{node.module}.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        else:
            continue
        for module in modules:
            parts = module.split(".")
            # tello_revived itself only holds constants (VERSION, REPO_URL), which anything may use
            if parts[0] == "tello_revived" and len(parts) > 1 and parts[1] in LEVEL:
                yield node.lineno, parts[1]


def test_every_package_has_a_layer():
    assert top_level_names() == set(LEVEL)


def test_imports_only_go_down():
    wrong = []
    for path in PACKAGE.rglob("*.py"):
        inside = path.relative_to(PACKAGE)
        name = inside.parts[0].removesuffix(".py")
        if name == "__init__":
            continue
        for line, other in imported_parts(path):
            if other != name and LEVEL[other] >= LEVEL[name]:
                wrong.append(f"{inside.as_posix()}:{line} ({name}) imports {other}")
    assert not wrong, "\n".join(wrong)
