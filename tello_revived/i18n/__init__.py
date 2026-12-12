"""Translations, read from one text file per language in tello_revived/i18n/locales/.

Each file is JSON: {"_name": "Français", "hud.no_video": "PAS DE VIDÉO", ...}. The code shows text
by its key, t("hud.no_video"); en.json has every key's English text, and another language's file
only lists what it translates: anything missing is shown in English. Placeholders like {reason} are
filled in after translating, so a translation can put them where its grammar needs them.

To add a language, copy locales/fr.json to locales/<code>.json and translate the values;
tools/check_translations.py lists what's missing.
"""

import json
import locale
import os
import subprocess
import sys
from pathlib import Path

from tello_revived.config.paths import ANDROID

LOCALES = Path(__file__).resolve().parent / "locales"

_strings = {}  # key -> text, for the language in use
_english = {}  # key -> English text (en.json), for anything the language doesn't have


def languages():
    """[(code, name)] of the languages there are files for, English first."""
    found = [("en", "English")]
    for path in sorted(LOCALES.glob("*.json")):
        if path.stem == "en":
            continue
        try:
            name = json.loads(path.read_text(encoding="utf-8")).get("_name", path.stem)
        except (OSError, ValueError):
            continue
        found.append((path.stem, name))
    return found


def system_language():
    """The computer's language as a two-letter code ("fr"), or "en"."""
    code = None
    if sys.platform == "win32":
        import ctypes

        buffer = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, len(buffer)):
            code = buffer.value  # e.g. "fr-FR"
    elif ANDROID:  # apps get no LANG there; the phone's language is a system property
        for prop in ("persist.sys.locale", "ro.product.locale"):
            try:
                code = subprocess.run(["getprop", prop], capture_output=True, text=True, timeout=2).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                code = None
            if code:
                break
    if not code:
        code = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG")
    if not code:
        code = (locale.getlocale()[0] or "")
    return (code or "en").replace("-", "_").split("_")[0].lower() or "en"


def _load(code):
    try:
        data = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}  # a language without a file
    return {k: v for k, v in data.items() if not k.startswith("_")}


def set_language(code):
    """Use a language ("auto" = the computer's). Unknown languages show English."""
    global _strings, _english
    if code == "auto":
        code = system_language()
    _english = _load("en")
    _strings = _english if code == "en" else _load(code)


def t(key, /, **values):  # /: a text may have its own {key} placeholder
    """The text for a key in the language in use (or English), with {placeholders} filled in.
    Anything that isn't a key, like a file name, comes back as it is."""
    text = _strings.get(key) or _english.get(key, key)
    return text.format(**values) if values else text


def N_(key):
    """Marks a key kept in a list or table, for translation where it's shown with t(); returns it as is."""
    return key


set_language("en")  # until the app picks one
