"""Local, speech-only romanization for Kokoro's English voice."""

import re
import unicodedata
from functools import lru_cache

from pykakasi import kakasi
from pypinyin import Style, lazy_pinyin

# Include supplementary Han and half-width katakana; leave other scripts alone.
_HAN = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af"
_KANA = "\u3041-\u3096\u309d-\u30ff\uff66-\uff9f"
_RUN = re.compile(f"[{_HAN}{_KANA}々〆〇]+")
_HAS_KANA = re.compile(f"[{_KANA}]")
_LANGUAGE = re.compile(r"\b(chinese|mandarin|pinyin|japanese|r[oō]maji)\b", re.IGNORECASE)


@lru_cache(maxsize=1)
def _japanese():
    return kakasi()


@lru_cache(maxsize=512)
def _convert(text, language):
    text = unicodedata.normalize("NFKC", text)
    if language == "ja" or _HAS_KANA.search(text):
        return " ".join(part["hepburn"] for part in _japanese().convert(text))
    return " ".join(lazy_pinyin(text, style=Style.NORMAL, errors=lambda chars: list(chars)))


def romanize(text: str) -> str:
    """Keep English/punctuation unchanged; replace CJK runs only for speech."""
    def replace(match):
        # User selected Japanese as default. An explicit language label in
        # this sentence can select Mandarin for otherwise ambiguous Han names.
        prefix = re.split(r"[.!?。！？\n]", text[:match.start()])[-1]
        labels = list(_LANGUAGE.finditer(prefix))
        language = "ja"
        if labels and labels[-1].group().lower() in {"chinese", "mandarin", "pinyin"}:
            language = "zh"
        spoken = _convert(match.group(), language)
        # Avoid joining a romanized name to adjacent English words.
        before = text[match.start() - 1] if match.start() else ""
        after = text[match.end()] if match.end() < len(text) else ""
        return (" " if before.isalnum() else "") + spoken + (" " if after.isalnum() else "")

    return _RUN.sub(replace, text)
