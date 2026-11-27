"""Notas da autora feitas NA PLATAFORMA (M2): notas livres por documento e notas sobre um trecho do PDF.

Notas por trecho são anotações origin='autora' com pdf_xref NULL e accepted_from_ai=false:
a reextração do PDF nunca as apaga.
"""
from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Annotation, Document, DocumentNote, Page

router = APIRouter(prefix="/api", tags=["notas"])
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _doc(db: Session, doc_id: uuid.UUID) -> Document:
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "Documento não encontrado.")
    return d


def _note_out(n: DocumentNote) -> dict:
    return {"id": str(n.id), "body": n.body, "created_at": n.created_at.isoformat(), "updated_at": n.updated_at.isoformat()}


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=20000)


@router.get("/documents/{doc_id}/notes")
def list_notes(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    _doc(db, doc_id)
    rows = db.scalars(select(DocumentNote).where(DocumentNote.document_id == doc_id).order_by(DocumentNote.created_at.desc()))
    return [_note_out(n) for n in rows]


@router.post("/documents/{doc_id}/notes")
def create_note(doc_id: uuid.UUID, body: NoteIn, db: Session = Depends(get_db)):
    _doc(db, doc_id)
    if not body.body.strip():
        raise HTTPException(422, "A nota está vazia.")
    n = DocumentNote(document_id=doc_id, body=body.body.strip())
    db.add(n)
    db.commit()
    db.refresh(n)
    return _note_out(n)


def _get_note(db: Session, note_id: uuid.UUID) -> DocumentNote:
    n = db.get(DocumentNote, note_id)
    if not n:
        raise HTTPException(404, "Nota não encontrada.")
    return n


@router.patch("/notes/{note_id}")
def update_note(note_id: uuid.UUID, body: NoteIn, db: Session = Depends(get_db)):
    n = _get_note(db, note_id)
    if not body.body.strip():
        raise HTTPException(422, "A nota está vazia.")
    n.body = body.body.strip()
    db.commit()
    db.refresh(n)
    return _note_out(n)


@router.delete("/notes/{note_id}")
def delete_note(note_id: uuid.UUID, db: Session = Depends(get_db)):
    db.delete(_get_note(db, note_id))
    db.commit()
    return {"ok": True}


class PassageNoteIn(BaseModel):
    page: int = Field(ge=1)
    rects: list[list[float]] = Field(min_length=1, max_length=200)
    quoted_text: str = Field(min_length=1, max_length=5000)
    comment: str | None = Field(default=None, max_length=20000)
    color: str | None = None

    @field_validator("rects")
    @classmethod
    def _rects(cls, v: list[list[float]]) -> list[list[float]]:
        out = []
        for r in v:
            if len(r) != 4 or not (r[0] < r[2] and r[1] < r[3]):
                raise ValueError("retângulo inválido")
            out.append([round(float(x), 2) for x in r])
        return out


@router.post("/documents/{doc_id}/passage-notes")
def create_passage_note(doc_id: uuid.UUID, body: PassageNoteIn, db: Session = Depends(get_db)):
    _doc(db, doc_id)
    page = db.scalar(select(Page).where(Page.document_id == doc_id, Page.page_no == body.page))
    if not page:
        raise HTTPException(422, "Página inexistente neste documento.")
    for r in body.rects:
        if r[0] < -5 or r[1] < -5 or r[2] > page.width + 5 or r[3] > page.height + 5:
            raise HTTPException(422, "A marcação está fora da página.")
    if body.color and not HEX.match(body.color):
        raise HTTPException(422, "Cor inválida.")
    a = Annotation(
        document_id=doc_id, origin="autora", status="ativa", type="passage_note",
        color=body.color or "#fde047", page=body.page, rects=body.rects,
        quoted_text=" ".join(body.quoted_text.split()), comment=(body.comment or "").strip() or None,
    )
    db.add(a)
    db.commit()
    return {"id": str(a.id)}


def _platform_annotation(db: Session, ann_id: uuid.UUID) -> Annotation:
    a = db.get(Annotation, ann_id)
    if not a:
        raise HTTPException(404, "Anotação não encontrada.")
    if a.origin != "autora" or a.pdf_xref is not None:
        raise HTTPException(409, "Anotações que vieram do PDF não podem ser alteradas aqui; edite no arquivo e reprocesse.")
    return a


@router.delete("/annotations/{ann_id}")
def delete_annotation(ann_id: uuid.UUID, db: Session = Depends(get_db)):
    a = _platform_annotation(db, ann_id)
    if a.accepted_from_ai and a.source_annotation_id:
        src = db.get(Annotation, a.source_annotation_id)
        if src and src.status == "aceita":
            src.status = "rejeitada"  # desfazer o aceite não faz a sugestão voltar
    db.delete(a)
    db.commit()
    return {"ok": True}
