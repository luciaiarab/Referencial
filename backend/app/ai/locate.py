"""Localização LITERAL de trechos no texto extraído do PDF (princípio da fidelidade).

Só normalizações explícitas (ver `normalize_for_match`) e desfazer hifenização de fim de linha.
Nada de correspondência aproximada: se não encontrar, o trecho é descartado.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..extraction.text import normalize_for_match

MIN_QUOTE_CHARS = 12


@dataclass
class PageIndex:
    page_no: int
    text: str  # texto normalizado da página, palavra a palavra
    owner: list[int]  # para cada caractere de `text`, o índice da palavra de origem (-1 = espaço)
    words: list[list]


@dataclass
class Located:
    page: int
    quoted_text: str  # o trecho como está no PDF (forma normalizada)
    rects: list[list[float]]


def build_index(page_no: int, words: list[list]) -> PageIndex:
    parts: list[str] = []
    owner: list[int] = []
    glue = False  # palavra anterior terminou em hífen de quebra de linha
    for i, w in enumerate(words):
        token = normalize_for_match(str(w[4]))
        if not token:
            continue
        nxt = words[i + 1] if i + 1 < len(words) else None
        hyphen_break = (
            token.endswith("-") and len(token) > 1 and token[-2].isalpha()
            and nxt is not None and (nxt[5], nxt[6]) != (w[5], w[6])
        )
        if parts and not glue:
            parts.append(" ")
            owner.append(-1)
        if hyphen_break:
            token = token[:-1]
        parts.append(token)
        owner.extend([i] * len(token))
        glue = hyphen_break
    return PageIndex(page_no, "".join(parts), owner, words)


def prompt_text(idx: PageIndex) -> str:
    """Texto que a IA recebe: exatamente o mesmo usado na validação."""
    return idx.text


def _rects_for(idx: PageIndex, start: int, end: int) -> list[list[float]]:
    word_ids = sorted({o for o in idx.owner[start:end] if o >= 0})
    lines: dict[tuple, list[float]] = {}
    for wi in word_ids:
        w = idx.words[wi]
        key = (w[5], w[6])
        r = lines.get(key)
        if r is None:
            lines[key] = [w[0], w[1], w[2], w[3]]
        else:
            r[0], r[1], r[2], r[3] = min(r[0], w[0]), min(r[1], w[1]), max(r[2], w[2]), max(r[3], w[3])
    return [[round(v, 2) for v in r] for r in lines.values()]


def clean_quote(q: str) -> str:
    q = normalize_for_match(q)
    # Aspas externas que a IA às vezes acrescenta não fazem parte do trecho
    while len(q) > 2 and q[0] in "\"'" and q[-1] in "\"'":
        q = q[1:-1].strip()
    return q


def locate(quote: str, indexes: dict[int, PageIndex], hint_page: int | None) -> Located | None:
    q = clean_quote(quote)
    if len(q) < MIN_QUOTE_CHARS or "..." in q or "…" in q:
        return None  # reticências indicam trecho editado, não literal
    order = ([hint_page] if hint_page in indexes else []) + [p for p in sorted(indexes) if p != hint_page]
    for p in order:
        idx = indexes[p]
        pos = idx.text.find(q)
        if pos >= 0:
            end = pos + len(q)
            return Located(page=p, quoted_text=idx.text[pos:end], rects=_rects_for(idx, pos, end))
    return None
