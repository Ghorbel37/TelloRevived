# Translations

Tello Revived's text comes from one file per language in [`tello_revived/i18n/locales/`](../tello_revived/i18n/locales). Every text has a short key, like `hud.no_video`, and each language file gives that key's text in its language. `en.json` has them all in English.

## Choosing the language

Settings > HUD > Language. **Auto** (the default) uses the system language when there's a file for it, and English otherwise. The change applies right away.

## The language files

Each file is JSON, named after the language's two-letter code (`en.json`, `fr.json`, `de.json`, ...):

```json
{
  "_name": "Français",
  "flight.taking_off": "Décollage",
  "flight.battery_battery_auto_landing": "Batterie {battery} % - atterrissage auto",
  "common.saved_file": "{file} enregistré"
}
```

- `_name` is the language's name, written in that language, as shown in the Language setting.
- Each other entry is a key and its text. Keep the keys as they are and translate the text.
- A key starts with the part of the app that shows it: `hud.` (the flight screen), `menu.` (the settings), `flight.`, `missions.`, `app.` and so on. `common.` is for text shown in several places, like `common.land`.
- Words in braces, like `{battery}` or `{file}`, are filled in by the app. Keep them as they are, with the same names; you can move them wherever the sentence needs them.
- A key missing from a file is shown in English, so a partial translation still works.
- Keep translations about as short as the English: most text is on the HUD or in a menu row with limited room.

Button and key names (Triangle, L1, Space...) and the drone's own replies aren't translated.

## Adding a language

1. Copy `tello_revived/i18n/locales/en.json` to `tello_revived/i18n/locales/<code>.json` (for example `nl.json`).
2. Change `_name`, then translate every text. Leave the keys as they are.
3. Check it:

   ```bash
   uv run python tools/check_translations.py nl
   ```

   It lists keys missing from the file (with their English text), keys the app no longer uses, and translations whose `{placeholders}` don't match the English.
4. Look through the screens, either in the app (Settings > HUD > Language) or as pictures:

   ```bash
   uv run python tools/make_screenshots.py nl shots-nl
   ```

   This draws the flight screen and every settings page in that language into the `shots-nl` folder, so you can spot text that's too long to fit.
5. Open a pull request with the new file.

## Fixing a translation

Edit the text in the language's file. `uv run python tools/check_translations.py --list` lists every key with its English text.

## For developers

User-facing text in the code goes through `t()` from `tello_revived/i18n/__init__.py`, with its key:

```python
from tello_revived.i18n import N_, t

self.tello.log(t("flight.taking_off"))
self.tello.log(t("flight.battery_battery_auto_landing", battery=f"{bat:.0f}"))
```

- A new text needs its key and English text in `en.json`, and ideally in the other files too. The checker reports what's missing.
- Changing the English wording only changes `en.json` (and the other files' texts if the meaning changes); the key stays.
- Pass changing values as named placeholders, never by building the sentence with an f-string, so translators get one whole sentence.
- Keys defined once at module level (tables, lists) are marked with `N_("...")`, which leaves them as they are, and translated with `t()` where they're drawn. The menu does this for every row label, hint and option.
- Keep internal names apart from shown text: a setting name or a tab the code compares with (`"Help"`) isn't a key; its label (`menu.help`) is.
- `t()` returns anything that isn't a key as it is, so file names and numbers can go through it too.

`tools/check_translations.py` finds every `t("...")` and `N_("...")` in the code. `tests/test_translations.py` fails if `en.json` lacks a key, or a language file has a placeholder mismatch, an empty or unused entry, or no `_name`; keys missing from other languages only show in the checker, since they fall back to English. The other tests run in English.
