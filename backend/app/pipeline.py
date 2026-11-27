"""Processamento de um documento: extração de texto, anotações, metadados, idioma, Crossref."""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .extraction.crossref import fetch_crossref
from .extraction.keywords import find_keywords, tag_key
from .extraction.language import detect_language
from .extraction.metadata import guess_metadata, name_key
from .extraction.pdf import extract_pdf
from .models import AiAnalysis, Annotation, Author, Document, Page, ProcessingJob, Tag
from .storage import get_storage

log = logging.getLogger(__name__)


def get_or_create_authors(db: Session, names: list[str]) -> list[Author]:
    out: list[Author] = []
    seen: set[str] = set()
    for n in names:
        key = name_key(n)
        if not key or key in seen:
            continue
        seen.add(key)
        a = db.scalar(select(Author).where(Author.name_key == key))
        if not a:
            a = Author(name=n.strip(), name_key=key)
            db.add(a)
            db.flush()
        out.append(a)
    return out


def set_authors(db: Session, doc: Document, names: list[str]) -> None:
    doc.authors = get_or_create_authors(db, names)
    doc.authors_text = "; ".join(a.name for a in doc.authors) or None


def add_keyword_tags(db: Session, doc: Document, keywords: list[str]) -> None:
    """Palavras-chave viram tags (somadas às tags que a autora já pôs; nunca remove nenhuma)."""
    current = {tag_key(t.name) for t in doc.tags}
    all_tags = db.scalars(select(Tag)).all()
    by_key = {tag_key(t.name): t for t in all_tags}
    for kw in keywords:
        k = tag_key(kw)
        if not k or k in current:
            continue
        tag = by_key.get(k)
        if tag is None:
            tag = Tag(name=kw[:120])
            db.add(tag)
            db.flush()
            by_key[k] = tag
        doc.tags.append(tag)
        current.add(k)


def apply_crossref(db: Session, doc: Document, data: dict) -> None:
    for field in ("title", "year", "journal", "abstract"):
        if data.get(field):
            setattr(doc, field, data[field])
    if data.get("authors"):
        set_authors(db, doc, data["authors"])
    doc.metadata_source = "crossref"


def process_document(db: Session, doc_id: uuid.UUID) -> None:
    doc = db.get(Document, doc_id)
    if doc is None:
        return
    doc.status = "processando"
    doc.status_detail = None
    db.commit()

    data = get_storage().read(doc.storage_key)
    ex = extract_pdf(data)

    # Páginas (substitui extração anterior)
    db.execute(delete(Page).where(Page.document_id == doc.id))
    for p in ex.pages:
        db.add(
            Page(
                document_id=doc.id,
                page_no=p.page_no,
                width=p.width,
                height=p.height,
                text=p.text,
                words=p.words,
                language=detect_language(p.text),
            )
        )

    # Anotações nativas da autora: só as que vieram do PDF são substituídas na reextração.
    # Destaques da IA e anotações aceitas da IA nunca são apagados aqui.
    db.execute(delete(Annotation).where(Annotation.document_id == doc.id, Annotation.pdf_xref.is_not(None)))
    for a in ex.annotations:
        db.add(
            Annotation(
                document_id=doc.id,
                origin="autora",
                status="ativa",
                type=a.type,
                color=a.color,
                page=a.page,
                rects=a.rects,
                quoted_text=a.quoted_text,
                comment=a.comment,
                replies=a.replies,
                author_name=a.author_name,
                annotated_at=a.annotated_at,
                pdf_xref=a.pdf_xref,
            )
        )

    doc.page_count = ex.page_count
    doc.is_scanned = ex.is_scanned
    full_text = "\n".join(p.text for p in ex.pages)
    doc.language = detect_language(full_text) or doc.language

    # Metadados: edições manuais da autora nunca são sobrescritas.
    if doc.metadata_source != "manual":
        guess = guess_metadata(ex.metadata, [p.text for p in ex.pages], ex.first_page_dict)
        doc.doi = guess["doi"] or doc.doi
        doc.title = guess["title"] or doc.title or doc.original_filename.rsplit(".", 1)[0]
        doc.year = guess["year"] or doc.year
        if guess["authors"]:
            set_authors(db, doc, guess["authors"])
        doc.metadata_source = "pdf"
        if doc.doi:
            cr = fetch_crossref(doc.doi)
            if cr:
                apply_crossref(db, doc, cr)

    # Palavras-chave do artigo viram tags
    add_keyword_tags(db, doc, find_keywords([p.text for p in ex.pages], ex.metadata))

    # Duplicata por DOI (o hash já foi barrado antes do upload)
    if doc.doi:
        other = db.scalar(select(Document.id).where(Document.doi == doc.doi, Document.id != doc.id).limit(1))
        doc.duplicate_of = other

    details = []
    if ex.is_scanned:
        details.append("PDF escaneado: não há camada de texto. O OCR será uma etapa opcional posterior.")
    if doc.duplicate_of:
        details.append("Já existe na biblioteca um documento com o mesmo DOI.")
    doc.status = "pronto"
    doc.status_detail = " ".join(details) or None

    # Análise da IA automática (uma vez por documento; depois só sob demanda)
    from .ai.analysis import ai_available
    from .config import get_settings

    has_analysis = db.scalar(select(AiAnalysis.id).where(AiAnalysis.document_id == doc.id).limit(1))
    pending_ai = db.scalar(select(ProcessingJob.id).where(
        ProcessingJob.document_id == doc.id, ProcessingJob.kind == "ia", ProcessingJob.status.in_(("pendente", "executando"))
    ).limit(1))
    if get_settings().ai_auto_run and ai_available()[0] and not ex.is_scanned and not has_analysis and not pending_ai:
        db.add(ProcessingJob(document_id=doc.id, kind="ia", status="pendente"))
    db.commit()
    log.info("Documento %s processado: %d páginas, %d anotações", doc.id, ex.page_count, len(ex.annotations))
