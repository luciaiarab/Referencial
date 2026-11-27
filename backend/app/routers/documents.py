from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, exists, func, literal_column, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..extraction.crossref import fetch_crossref
from ..extraction.language import LANGUAGE_NAMES
from ..extraction.metadata import clean_doi
from ..models import READING_STATUS, Annotation, Author, Document, Page, ProcessingJob, Tag, document_authors
from ..pipeline import apply_crossref, set_authors
from ..storage import get_storage
from ..worker import enqueue

router = APIRouter(prefix="/api", tags=["documentos"])

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


# ---------------- esquemas ----------------

class UploadInit(BaseModel):
    filename: str = Field(max_length=400)
    size: int = Field(gt=0)
    sha256: str

    @field_validator("sha256")
    @classmethod
    def _sha(cls, v: str) -> str:
        v = v.lower()
        if not SHA256_RE.match(v):
            raise ValueError("hash SHA-256 inválido")
        return v


class DocumentPatch(BaseModel):
    title: str | None = None
    year: int | None = Field(default=None, ge=1000, le=2100)
    journal: str | None = None
    doi: str | None = None
    language: str | None = Field(default=None, max_length=8)
    abstract: str | None = None
    authors: list[str] | None = None
    tags: list[str] | None = None
    reading_status: str | None = None


def _doc_out(d: Document, counts: dict | None = None) -> dict:
    return {
        "id": str(d.id),
        "title": d.title,
        "authors": [a.name for a in d.authors],
        "year": d.year,
        "journal": d.journal,
        "doi": d.doi,
        "language": d.language,
        "language_name": LANGUAGE_NAMES.get(d.language or "", d.language),
        "abstract": d.abstract,
        "tags": sorted(t.name for t in d.tags),
        "page_count": d.page_count,
        "is_scanned": d.is_scanned,
        "status": d.status,
        "status_detail": d.status_detail,
        "reading_status": d.reading_status,
        "metadata_source": d.metadata_source,
        "duplicate_of": str(d.duplicate_of) if d.duplicate_of else None,
        "original_filename": d.original_filename,
        "file_size": d.file_size,
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "annotation_counts": counts or {},
    }


def _get_doc(db: Session, doc_id: uuid.UUID) -> Document:
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "Documento não encontrado.")
    return d


def _counts(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    if not ids:
        return {}
    rows = db.execute(
        select(Annotation.document_id, Annotation.origin, func.count())
        .where(Annotation.document_id.in_(ids), Annotation.status.in_(("ativa", "sugerida")))
        .group_by(Annotation.document_id, Annotation.origin)
    ).all()
    out: dict[uuid.UUID, dict] = {}
    for did, origin, n in rows:
        out.setdefault(did, {})[origin] = n
    return out


# ---------------- upload ----------------

@router.post("/documents/uploads")
def init_upload(body: UploadInit, db: Session = Depends(get_db)):
    s = get_settings()
    if body.size > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"O arquivo excede o limite de {s.max_upload_mb} MB.")
    if not body.filename.lower().endswith(".pdf"):
        raise HTTPException(422, "Apenas arquivos PDF são aceitos.")
    dup = db.scalar(select(Document).where(Document.file_hash == body.sha256))
    if dup:
        if dup.status == "aguardando_upload":  # envio anterior interrompido: reaproveita
            target = get_storage().create_upload(dup.storage_key, "application/pdf")
            return {"document_id": str(dup.id), "upload": target.__dict__}
        return JSONResponse(
            status_code=409,
            content={"detail": f"Este arquivo já está na biblioteca: “{dup.title or dup.original_filename}”.", "document_id": str(dup.id)},
        )
    doc_id = uuid.uuid4()
    key = f"documents/{doc_id}.pdf"
    doc = Document(
        id=doc_id,
        file_hash=body.sha256,
        storage_key=key,
        file_size=body.size,
        original_filename=body.filename,
        status="aguardando_upload",
        reading_status="nao_lido",
        is_scanned=False,
    )
    db.add(doc)
    db.commit()
    target = get_storage().create_upload(key, "application/pdf")
    return {"document_id": str(doc_id), "upload": target.__dict__}


@router.post("/documents/{doc_id}/upload-complete")
def complete_upload(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    doc = _get_doc(db, doc_id)
    if doc.status != "aguardando_upload":
        return _doc_out(doc)
    try:
        data = get_storage().read(doc.storage_key)
    except FileNotFoundError:
        raise HTTPException(409, "O arquivo ainda não chegou ao armazenamento. Tente enviar novamente.") from None
    if hashlib.sha256(data).hexdigest() != doc.file_hash:
        get_storage().delete(doc.storage_key)
        db.delete(doc)
        db.commit()
        raise HTTPException(422, "O arquivo recebido não confere com o enviado (hash diferente). Envie novamente.")
    if not data.startswith(b"%PDF"):
        get_storage().delete(doc.storage_key)
        db.delete(doc)
        db.commit()
        raise HTTPException(422, "O arquivo não parece ser um PDF válido.")
    doc.status = "na_fila"
    enqueue(db, doc.id)
    db.commit()
    return _doc_out(doc)


# ---------------- listagem e busca ----------------

@router.get("/documents")
def list_documents(
    db: Session = Depends(get_db),
    q: str | None = Query(None, max_length=300),
    language: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    author: str | None = None,
    tag: str | None = None,
    reading_status: str | None = None,
    status: str | None = None,
    sort: str = "recentes",
    limit: int = Query(50, le=200),
    offset: int = 0,
):
    stmt = select(Document)
    conds = []
    rank = None
    if q and q.strip():
        tsq = func.websearch_to_tsquery(literal_column("'unaccent_simple'::regconfig"), q.strip())
        doc_tsv = literal_column("documents.tsv")
        page_match = exists().where(
            and_(Page.document_id == Document.id, literal_column("pages.tsv").op("@@")(tsq))
        )
        conds.append(or_(doc_tsv.op("@@")(tsq), page_match))
        rank = func.ts_rank(doc_tsv, tsq)
    if language:
        conds.append(Document.language == language)
    if year_from:
        conds.append(Document.year >= year_from)
    if year_to:
        conds.append(Document.year <= year_to)
    if reading_status:
        conds.append(Document.reading_status == reading_status)
    if status:
        conds.append(Document.status == status)
    if author:
        conds.append(Document.authors.any(Author.name == author))
    if tag:
        conds.append(Document.tags.any(Tag.name == tag))
    if conds:
        stmt = stmt.where(*conds)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    if sort == "ano":
        stmt = stmt.order_by(Document.year.desc().nulls_last(), Document.title)
    elif sort == "titulo":
        stmt = stmt.order_by(func.lower(Document.title))
    elif rank is not None:
        stmt = stmt.order_by(rank.desc(), Document.created_at.desc())
    else:
        stmt = stmt.order_by(Document.created_at.desc())
    docs = db.scalars(stmt.limit(limit).offset(offset)).all()
    counts = _counts(db, [d.id for d in docs])
    return {"total": total, "items": [_doc_out(d, counts.get(d.id)) for d in docs]}


@router.get("/facets")
def facets(db: Session = Depends(get_db)):
    langs = db.scalars(select(Document.language).where(Document.language.is_not(None)).distinct()).all()
    years = db.execute(select(func.min(Document.year), func.max(Document.year))).one()
    tags = db.scalars(select(Tag.name).order_by(Tag.name)).all()
    authors = db.scalars(
        select(Author.name).join(document_authors, document_authors.c.author_id == Author.id).distinct().order_by(Author.name)
    ).all()
    return {
        "languages": [{"code": l, "name": LANGUAGE_NAMES.get(l, l)} for l in sorted(langs)],
        "year_min": years[0],
        "year_max": years[1],
        "tags": tags,
        "authors": authors,
        "reading_status": list(READING_STATUS),
    }


# ---------------- documento ----------------

@router.get("/documents/{doc_id}")
def get_document(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = _get_doc(db, doc_id)
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.document_id == d.id).order_by(ProcessingJob.id.desc()).limit(1))
    out = _doc_out(d, _counts(db, [d.id]).get(d.id))
    out["last_job"] = (
        {"kind": job.kind, "status": job.status, "attempts": job.attempts, "error": job.error} if job else None
    )
    return out


@router.patch("/documents/{doc_id}")
def update_document(doc_id: uuid.UUID, body: DocumentPatch, db: Session = Depends(get_db)):
    d = _get_doc(db, doc_id)
    data = body.model_dump(exclude_unset=True)
    meta_fields = {"title", "year", "journal", "doi", "language", "abstract", "authors"}
    if "reading_status" in data:
        if data["reading_status"] not in READING_STATUS:
            raise HTTPException(422, "Status de leitura inválido.")
        d.reading_status = data["reading_status"]
    for f in ("title", "year", "journal", "language", "abstract"):
        if f in data:
            v = data[f]
            setattr(d, f, v.strip() if isinstance(v, str) and v.strip() else (v if not isinstance(v, str) else None))
    if "doi" in data:
        d.doi = clean_doi(data["doi"]) if data["doi"] else None
    if "authors" in data and data["authors"] is not None:
        set_authors(db, d, [a for a in data["authors"] if a.strip()])
    if "tags" in data and data["tags"] is not None:
        tags = []
        for name in {t.strip() for t in data["tags"] if t.strip()}:
            t = db.scalar(select(Tag).where(Tag.name == name)) or Tag(name=name[:120])
            tags.append(t)
        d.tags = tags
    if meta_fields & data.keys():
        d.metadata_source = "manual"
    db.commit()
    return get_document(doc_id, db)


@router.post("/documents/{doc_id}/crossref")
def refresh_crossref(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = _get_doc(db, doc_id)
    if not d.doi:
        raise HTTPException(422, "Informe o DOI antes de consultar o Crossref.")
    data = fetch_crossref(d.doi)
    if not data:
        raise HTTPException(502, "O Crossref não retornou dados para este DOI.")
    apply_crossref(db, d, data)
    db.commit()
    return get_document(doc_id, db)


@router.post("/documents/{doc_id}/reprocess")
def reprocess(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = _get_doc(db, doc_id)
    if d.status == "aguardando_upload":
        raise HTTPException(409, "O envio deste arquivo não foi concluído.")
    d.status = "na_fila"
    d.status_detail = None
    enqueue(db, d.id)
    db.commit()
    return get_document(doc_id, db)


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = _get_doc(db, doc_id)
    get_storage().delete(d.storage_key)
    db.delete(d)
    db.commit()
    return {"ok": True}


@router.get("/documents/{doc_id}/file-url")
def file_url(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = _get_doc(db, doc_id)
    if d.status == "aguardando_upload":
        raise HTTPException(409, "O envio deste arquivo não foi concluído.")
    s = get_settings()
    return {"url": get_storage().signed_download_url(d.storage_key, s.signed_url_seconds), "expires_in": s.signed_url_seconds}


@router.get("/documents/{doc_id}/annotations")
def list_annotations(doc_id: uuid.UUID, origin: str | None = None, db: Session = Depends(get_db)):
    _get_doc(db, doc_id)
    stmt = select(Annotation).where(Annotation.document_id == doc_id)
    if origin:
        if origin not in ("autora", "ia"):
            raise HTTPException(422, "Origem inválida: use 'autora' ou 'ia'.")
        stmt = stmt.where(Annotation.origin == origin)
    rows = db.scalars(stmt.order_by(Annotation.page, Annotation.created_at)).all()

    def ts(x: datetime | None):
        return x.isoformat() if x else None

    return [
        {
            "id": str(a.id),
            "origin": a.origin,
            "type": a.type,
            "color": a.color,
            "page": a.page,
            "rects": a.rects,
            "quoted_text": a.quoted_text,
            "comment": a.comment,
            "replies": a.replies,
            "author_name": a.author_name,
            "annotated_at": ts(a.annotated_at),
            "status": a.status,
            "function": a.function,
            "accepted_from_ai": a.accepted_from_ai,
            "from_pdf": a.pdf_xref is not None,
        }
        for a in rows
    ]


@router.get("/documents/{doc_id}/pages/{page_no}")
def get_page(doc_id: uuid.UUID, page_no: int, db: Session = Depends(get_db)):
    p = db.scalar(select(Page).where(Page.document_id == doc_id, Page.page_no == page_no))
    if not p:
        raise HTTPException(404, "Página não encontrada.")
    return {"page_no": p.page_no, "width": p.width, "height": p.height, "text": p.text, "language": p.language}


@router.get("/jobs")
def list_jobs(document_id: uuid.UUID | None = None, db: Session = Depends(get_db)):
    stmt = select(ProcessingJob).order_by(ProcessingJob.id.desc()).limit(100)
    if document_id:
        stmt = stmt.where(ProcessingJob.document_id == document_id)
    return [
        {"id": j.id, "document_id": str(j.document_id) if j.document_id else None, "kind": j.kind, "status": j.status,
         "attempts": j.attempts, "error": j.error, "created_at": j.created_at.isoformat()}
        for j in db.scalars(stmt).all()
    ]
