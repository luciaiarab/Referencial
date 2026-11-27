"""Palavras-chave do artigo (PT/EN/ES/FR) para virar tags."""
from __future__ import annotations

import re
import unicodedata

from .text import LIGATURES

# Rótulos comuns de palavras-chave nos três idiomas do acervo (e francês)
_LABEL = r"(?:palavras[\s-]*chaves?|key[\s-]*words?|palabras[\s-]*claves?|descriptores|descritores|mots[\s-]*cl[ée]s)"
# Onde a lista termina: linha em branco, outro rótulo ou início de seção
_STOP = (
    r"(?:\n\s*\n|\n\s*(?:abstract|resumo|resumen|résumé|introdu[cç][aã]o|introducci[oó]n|introduction|"
    r"1\.?\s+[A-ZÁÉÍÓÚ]|recebido|received|recibido|aceito|accepted|aceptado|doi|como citar|how to cite)\b|"
    + _LABEL + r"|$)"
)
KEYWORDS_RE = re.compile(_LABEL + r"\s*[:.\-–—]?\s*(.+?)(?=" + _STOP + r")", re.IGNORECASE | re.DOTALL)
MAX_PER_BLOCK = 10


def _clean(item: str) -> str | None:
    for k, v in LIGATURES.items():
        item = item.replace(k, v)
    s = unicodedata.normalize("NFC", re.sub(r"\s+", " ", item)).strip(" .;:,·•–—- \t\"'“”")
    if not (2 <= len(s) <= 90):
        return None
    if len(s.split()) > 10 or any(ch.isdigit() for ch in s[:1]):
        return None
    if re.search(r"https?://|@|\bdoi\b", s, re.I):
        return None
    return s  # grafia original do autor; a comparação entre tags ignora acento e caixa


def split_keywords(raw: str) -> list[str]:
    raw = raw.replace("\n", " ")
    sep = r"[;·•|]" if re.search(r"[;·•|]", raw) else (r"," if "," in raw else r"\.\s+")
    out: list[str] = []
    for part in re.split(sep, raw):
        k = _clean(part)
        if k and k.lower() not in {o.lower() for o in out}:
            out.append(k)
    return out[:MAX_PER_BLOCK]


def find_keywords(page_texts: list[str], metadata: dict | None = None) -> list[str]:
    """Procura listas de palavras-chave nas primeiras páginas e nos metadados do PDF."""
    found: list[str] = []
    head = "\n".join(page_texts[:3])
    for m in KEYWORDS_RE.finditer(head):
        found.extend(split_keywords(m.group(1)[:400]))
    meta_kw = (metadata or {}).get("keywords") or ""
    if meta_kw and not re.search(r"10\.\d{4,9}/", meta_kw):
        found.extend(split_keywords(meta_kw))
    seen: set[str] = set()
    out = []
    for k in found:
        key = tag_key(k)
        if key not in seen:
            seen.add(key)
            out.append(k)
    return out


def tag_key(name: str) -> str:
    """Comparação de tags sem acento e sem caixa: "Comunicação" == "comunicacao"."""
    s = unicodedata.normalize("NFKD", name)
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()
