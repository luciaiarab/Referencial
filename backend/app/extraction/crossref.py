"""Completa metadados via Crossref a partir do DOI."""
from __future__ import annotations

import logging
import re
from urllib.parse import quote

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)


def _strip_jats(s: str | None) -> str | None:
    if not s:
        return None
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(abstract|resumo|resumen)\s*[:.]?\s*", "", s, flags=re.I)
    return s or None


def parse_crossref(msg: dict) -> dict:
    def first(key):
        v = msg.get(key) or []
        return v[0].strip() if v and isinstance(v[0], str) else None

    year = None
    for key in ("published-print", "published-online", "issued", "created"):
        parts = (msg.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0]:
            year = int(parts[0][0])
            break
    authors = []
    for a in msg.get("author") or []:
        name = " ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name")
        if name:
            authors.append(name.strip())
    title = first("title")
    subtitle = first("subtitle")
    if title and subtitle and subtitle.lower() not in title.lower():
        title = f"{title}: {subtitle}"
    return {
        "title": title,
        "authors": authors,
        "year": year,
        "journal": first("container-title"),
        "abstract": _strip_jats(msg.get("abstract")),
        "language": (msg.get("language") or "")[:2].lower() or None,
        "type": msg.get("type"),
    }


def fetch_crossref(doi: str, client: httpx.Client | None = None) -> dict | None:
    settings = get_settings()
    if not settings.crossref_enabled:
        return None
    # Sem dados pessoais no User-Agent; o e-mail só entra se a usuária definir CROSSREF_MAILTO.
    ua = "biblioteca-tese/0.1"
    if settings.crossref_mailto:
        ua += f" (mailto:{settings.crossref_mailto})"
    own = client is None
    client = client or httpx.Client(timeout=10.0, headers={"User-Agent": ua})
    try:
        r = client.get(f"https://api.crossref.org/works/{quote(doi, safe='/')}")
        if r.status_code != 200:
            return None
        return parse_crossref(r.json().get("message") or {})
    except (httpx.HTTPError, ValueError) as e:
        log.warning("Crossref falhou para %s: %s", doi, e)
        return None
    finally:
        if own:
            client.close()
