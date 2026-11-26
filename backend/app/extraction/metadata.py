"""Metadados: DOI, título, autores e ano a partir do PDF (Crossref completa depois)."""
from __future__ import annotations

import re
import unicodedata

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
_BAD_TITLES = re.compile(r"(^microsoft word|\.docx?$|\.pdf$|^untitled|^sem t[ií]tulo|^document\d*$)", re.I)


def clean_doi(raw: str) -> str:
    doi = raw.strip()
    while doi and (doi[-1] in ".,;:]}>'\"" or (doi[-1] == ")" and doi.count("(") < doi.count(")"))):
        doi = doi[:-1]
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.I)
    return doi.lower()


def find_doi(texts: list[str], metadata: dict) -> str | None:
    for field in ("subject", "keywords", "title"):
        m = DOI_RE.search(metadata.get(field) or "")
        if m:
            return clean_doi(m.group(1))
    for t in texts:
        m = DOI_RE.search(t)
        if m:
            return clean_doi(m.group(1))
    return None


def name_key(name: str) -> str:
    """Chave de autor: minúsculas, sem acentos, espaços normalizados."""
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def split_authors(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts = re.split(r";|\s+and\s+|\s+e\s+|\s+y\s+|&", raw)
    if len(parts) == 1 and raw.count(",") >= 2:
        parts = raw.split(",")
    return [p.strip() for p in parts if len(p.strip()) > 2]


def title_from_layout(page_dict: dict | None) -> str | None:
    """Maior fonte da primeira página, como heurística de título."""
    if not page_dict:
        return None
    spans = []
    for block in page_dict.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                txt = span.get("text", "").strip()
                if len(txt) >= 2:
                    spans.append((round(span.get("size", 0), 1), txt, span.get("bbox", [0, 0, 0, 0])[1]))
    if not spans:
        return None
    sizes = sorted({s[0] for s in spans}, reverse=True)
    if len(sizes) < 2:
        return None  # sem hierarquia tipográfica: não arriscar
    biggest = sizes[0]
    parts = [s[1] for s in sorted((s for s in spans if s[0] == biggest), key=lambda s: s[2])]
    title = re.sub(r"\s+", " ", " ".join(parts)).strip()
    return title if 8 <= len(title) <= 400 else None


def guess_metadata(metadata: dict, page_texts: list[str], first_page_dict: dict | None) -> dict:
    title = (metadata.get("title") or "").strip()
    if not title or _BAD_TITLES.search(title) or len(title) < 8:
        title = title_from_layout(first_page_dict) or None
    year = None
    head = "\n".join(page_texts[:2])
    m = YEAR_RE.search(head)
    if m:
        year = int(m.group(1))
    else:
        m = YEAR_RE.search(metadata.get("creationDate") or "")
        year = int(m.group(1)) if m else None
    return {
        "title": title,
        "authors": split_authors(metadata.get("author")),
        "year": year,
        "doi": find_doi(page_texts[:3], metadata),
        "journal": None,
    }
