"""Detecção de idioma (ISO 639-1) com lingua, restrita aos idiomas plausíveis do acervo."""
from functools import lru_cache

from lingua import Language, LanguageDetectorBuilder

_LANGS = [Language.PORTUGUESE, Language.ENGLISH, Language.SPANISH, Language.FRENCH, Language.ITALIAN, Language.GERMAN]
MIN_CHARS = 120


@lru_cache
def _detector():
    return LanguageDetectorBuilder.from_languages(*_LANGS).with_minimum_relative_distance(0.1).build()


def detect_language(text: str) -> str | None:
    sample = " ".join(text.split())[:6000]
    if len(sample) < MIN_CHARS:
        return None
    lang = _detector().detect_language_of(sample)
    return lang.iso_code_639_1.name.lower() if lang else None


LANGUAGE_NAMES = {"pt": "Português", "en": "Inglês", "es": "Espanhol", "fr": "Francês", "it": "Italiano", "de": "Alemão"}
