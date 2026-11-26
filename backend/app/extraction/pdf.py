"""Extração com PyMuPDF: texto por página (com coordenadas) e anotações nativas."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import pymupdf

from .text import join_words

# Tipos de anotação PDF -> nome interno
ANNOT_TYPES = {
    "Highlight": "highlight",
    "Underline": "underline",
    "StrikeOut": "strikeout",
    "Squiggly": "squiggly",
    "Text": "note",  # nota adesiva
    "FreeText": "freetext",
    "Ink": "ink",
    "Square": "square",
    "Circle": "circle",
    "Line": "line",
    "Polygon": "polygon",
    "PolyLine": "polyline",
    "Caret": "caret",
}
TEXT_MARKUP = {"highlight", "underline", "strikeout", "squiggly"}
IGNORED = {"Popup", "Link", "Widget"}
SCANNED_MIN_CHARS = 25


@dataclass
class PageData:
    page_no: int
    width: float
    height: float
    text: str
    words: list[list]  # [x0, y0, x1, y1, palavra, bloco, linha, n]
    has_images: bool


@dataclass
class AnnotationData:
    pdf_xref: int
    type: str
    page: int
    color: str | None
    rects: list[list[float]]
    quoted_text: str | None
    comment: str | None
    author_name: str | None
    annotated_at: datetime | None
    replies: list[dict] = field(default_factory=list)


@dataclass
class PdfExtraction:
    page_count: int
    pages: list[PageData]
    annotations: list[AnnotationData]
    metadata: dict
    is_scanned: bool
    scanned_pages: list[int]
    first_page_dict: dict | None


def _hex(color) -> str | None:
    if not color:
        return None
    try:
        r, g, b = (max(0, min(255, round(c * 255))) for c in color[:3])
    except (TypeError, ValueError):
        return None
    return f"#{r:02x}{g:02x}{b:02x}"


_PDF_DATE = re.compile(r"D?:?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?([Zz+\-])?(\d{2})?'?(\d{2})?")


def parse_pdf_date(raw: str | None) -> datetime | None:
    """Converte datas PDF ("D:20240315103000-03'00'") em datetime com fuso."""
    if not raw:
        return None
    m = _PDF_DATE.match(raw.strip())
    if not m:
        return None
    y, mo, d, h, mi, s, sign, oh, om = m.groups()
    try:
        tz = timezone.utc
        if sign in ("+", "-") and oh:
            delta = timedelta(hours=int(oh), minutes=int(om or 0))
            tz = timezone(delta if sign == "+" else -delta)
        return datetime(int(y), int(mo or 1), int(d or 1), int(h or 0), int(mi or 0), int(s or 0), tzinfo=tz)
    except ValueError:
        return None


def _quads(annot: pymupdf.Annot) -> list[pymupdf.Rect]:
    verts = annot.vertices or []
    if len(verts) >= 4 and len(verts) % 4 == 0:
        return [pymupdf.Quad(verts[i : i + 4]).rect for i in range(0, len(verts), 4)]
    return [annot.rect]


def page_chars(page: pymupdf.Page) -> list[tuple[int, float, float, float, float, str]]:
    """Caracteres da página em ordem de leitura: (id_linha, x0, y0, x1, y1, caractere)."""
    out = []
    line_id = 0
    for block in page.get_text("rawdict", sort=True).get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                for ch in span.get("chars", []):
                    x0, y0, x1, y1 = ch["bbox"]
                    out.append((line_id, x0, y0, x1, y1, ch["c"]))
            line_id += 1
    return out


def text_in_rects(chars: list[tuple], rects: list[pymupdf.Rect]) -> str | None:
    """Texto marcado: caracteres cujo centro cai dentro de algum retângulo (como fazem os leitores).

    Cada retângulo costuma ser uma linha; as linhas são unidas desfazendo a hifenização de fim de linha.
    """
    seen: set[int] = set()
    lines: list[str] = []
    for r in rects:
        rr = pymupdf.Rect(r.x0 - 0.5, r.y0 - 1, r.x1 + 0.5, r.y1 + 1)
        current: list[str] = []
        last_line = None
        for i, (lid, x0, y0, x1, y1, c) in enumerate(chars):
            if i in seen:
                continue
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if rr.contains(pymupdf.Point(cx, cy)):
                if last_line is not None and lid != last_line and current:
                    lines.append("".join(current))
                    current = []
                current.append(c)
                last_line = lid
                seen.add(i)
        if current:
            lines.append("".join(current))
    lines = [ln.strip() for ln in lines if ln.strip()]
    if not lines:
        return None
    seq = []
    for i, ln in enumerate(lines):
        parts = ln.split()
        for j, w in enumerate(parts):
            seq.append((w, j == len(parts) - 1 and i < len(lines) - 1))
    return join_words(seq)


HIGHLIGHTER_MIN_WIDTH = 5.0  # traço largo ou translúcido = marca-texto à mão (ex.: app do Google Drive)


def is_highlighter_ink(annot: pymupdf.Annot) -> bool:
    width = (annot.border or {}).get("width") or 0
    opacity = annot.opacity if annot.opacity is not None and annot.opacity >= 0 else 1.0
    return width >= HIGHLIGHTER_MIN_WIDTH or opacity < 0.9


def ink_stroke_rects(annot: pymupdf.Annot) -> list[pymupdf.Rect]:
    """Converte cada segmento do traço num retângulo com a espessura da caneta."""
    half = max(((annot.border or {}).get("width") or 1) / 2, 2)
    rects = []
    for stroke in annot.vertices or []:
        pts = [pymupdf.Point(p) for p in stroke]
        for a, b in zip(pts, pts[1:] or pts):
            rects.append(pymupdf.Rect(min(a.x, b.x) - half, min(a.y, b.y) - half, max(a.x, b.x) + half, max(a.y, b.y) + half))
    return rects


def extract_pdf(data: bytes) -> PdfExtraction:
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        pages: list[PageData] = []
        annotations: list[AnnotationData] = []
        scanned_pages: list[int] = []
        first_page_dict = None
        for pno, page in enumerate(doc, start=1):
            words = [list(w) for w in page.get_text("words", sort=True)]
            chars = None
            text = page.get_text("text", sort=True)
            has_images = bool(page.get_images(full=False))
            if len(text.strip()) < SCANNED_MIN_CHARS and has_images:
                scanned_pages.append(pno)
            pages.append(PageData(pno, page.rect.width, page.rect.height, text, words, has_images))
            if pno == 1:
                first_page_dict = page.get_text("dict", sort=True)

            page_annots: dict[int, AnnotationData] = {}
            replies: list[tuple[int, dict]] = []
            for annot in page.annots() or []:
                tname = annot.type[1]
                if tname in IGNORED:
                    continue
                info = annot.info or {}
                content = (info.get("content") or "").strip() or None
                author = (info.get("title") or "").strip() or None
                when = parse_pdf_date(info.get("modDate") or info.get("creationDate"))
                if annot.irt_xref:  # resposta a outra anotação
                    replies.append((annot.irt_xref, {"author": author, "text": content, "date": when.isoformat() if when else None}))
                    continue
                kind = ANNOT_TYPES.get(tname, tname.lower())
                rects = _quads(annot) if kind in TEXT_MARKUP else [annot.rect]
                quoted = None
                if kind in TEXT_MARKUP:
                    chars = chars if chars is not None else page_chars(page)
                    quoted = text_in_rects(chars, rects)
                elif kind == "ink" and is_highlighter_ink(annot):
                    # Marca-texto à mão: o texto é literal do PDF, mas os limites seguem o traço (aproximados).
                    kind = "ink_highlight"
                    chars = chars if chars is not None else page_chars(page)
                    stroke = ink_stroke_rects(annot)
                    quoted = text_in_rects(chars, stroke)
                    if quoted:  # traço à mão costuma invadir a pontuação anterior
                        quoted = quoted.lstrip(".,;:!?)]}»”' ") or None
                colors = annot.colors or {}
                color = _hex(colors.get("stroke")) or _hex(colors.get("fill"))
                page_annots[annot.xref] = AnnotationData(
                    pdf_xref=annot.xref,
                    type=kind,
                    page=pno,
                    color=color,
                    rects=[[round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)] for r in rects],
                    quoted_text=quoted,
                    comment=content,
                    author_name=author,
                    annotated_at=when,
                )
            for parent, reply in replies:
                if parent in page_annots:
                    page_annots[parent].replies.append(reply)
            annotations.extend(page_annots.values())

        n = len(doc)
        text_pages = sum(1 for p in pages if len(p.text.strip()) >= SCANNED_MIN_CHARS)
        is_scanned = n > 0 and (len(scanned_pages) / n > 0.5 or text_pages == 0)
        return PdfExtraction(
            page_count=n,
            pages=pages,
            annotations=annotations,
            metadata=dict(doc.metadata or {}),
            is_scanned=is_scanned,
            scanned_pages=scanned_pages,
            first_page_dict=first_page_dict,
        )
    finally:
        doc.close()
