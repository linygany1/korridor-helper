"""Interface language. English by default; Russian on request (Settings tab, saved in config/overlay.json as "lang").

T(text) takes the Russian text written in the code and returns it in the chosen language. The language is read once
at start (module constants are translated at import), so a change applies after a restart.
Item, rune and bonus names come from the game's own text table in the same language (builder.Catalog).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import ROOT  # noqa: E402

LANGS = {'en': 'English', 'ru': 'Русский'}
TEXT_COLUMN = {'en': 1, 'ru': 8}          # columns of the game's KORRIDOR Textual Content table


def _read_lang():
    if os.environ.get('KORRIDOR_LANG') in LANGS:          # for tests
        return os.environ['KORRIDOR_LANG']
    try:
        v = json.load(open(os.path.join(ROOT, 'config', 'overlay.json'), encoding='utf-8')).get('lang')
        return v if v in LANGS else 'en'
    except (OSError, ValueError):
        return 'en'


LANG = _read_lang()
_EN = None


def T(text):
    global _EN
    if LANG == 'ru' or not isinstance(text, str):
        return text
    if _EN is None:
        from lang_en import EN
        _EN = EN
    return _EN.get(text, text)
