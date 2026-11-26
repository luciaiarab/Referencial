"""Normalização de texto compartilhada pela extração de anotações e (M3) pela validação literal.

Regra: só normalizações explícitas e testadas. Nada de correspondência aproximada.
"""
import re
import unicodedata

LIGATURES = {
    "ﬀ": "ff",
    "ﬁ": "fi",
    "ﬂ": "fl",
    "ﬃ": "ffi",
    "ﬄ": "ffl",
    "ﬅ": "st",
    "ﬆ": "st",
}
QUOTES = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"', "«": '"', "»": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
    " ": " ", " ": " ", " ": " ",
}
_SOFT_HYPHEN = "­"
_WS = re.compile(r"\s+")


def normalize_for_match(s: str) -> str:
    """Forma canônica usada para comparar trechos (não para exibição)."""
    s = unicodedata.normalize("NFC", s)
    s = s.replace(_SOFT_HYPHEN, "")
    for k, v in {**LIGATURES, **QUOTES}.items():
        s = s.replace(k, v)
    # hifenização de quebra de linha: "comuni-\ncação" -> "comunicação"
    s = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", s)
    s = _WS.sub(" ", s)
    return s.strip()


def join_words(words: list[str]) -> str:
    """Une palavras extraídas em ordem de leitura, desfazendo hifenização de fim de linha.

    `words` contém tuplas (texto, fim_de_linha: bool).
    """
    out: list[str] = []
    for i, (w, eol) in enumerate(words):
        if eol and w.endswith("-") and i + 1 < len(words) and len(w) > 1 and w[-2].isalpha():
            out.append(w[:-1])  # cola com a próxima palavra
            out.append("\x00")
        else:
            out.append(w)
            out.append(" ")
    s = "".join(out).replace("\x00", "")
    for k, v in LIGATURES.items():
        s = s.replace(k, v)
    return _WS.sub(" ", unicodedata.normalize("NFC", s)).strip()
