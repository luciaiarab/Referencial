"""Rotas da análise por IA e da revisão dos destaques sugeridos (aceitar/rejeitar)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ai.analysis import FUNCOES_PT, ai_available, estimate
from ..db import get_db
from ..models import AiAnalysis, Annotation, Document, ProcessingJob, UsageLog

router = APIRouter(prefix="/api", tags=["ia"])

CONTRIB_PT = {"teorica": "Teórica", "metodologica": "Metodológica", "empirica": "Empírica", "revisao": "Revisão"}


def _doc(db: Session, doc_id: uuid.UUID) -> Document:
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "Documento não encontrado.")
    return d


@router.get("/ai/status")
def ai_status(db: Session = Depends(get_db)):
    ok, why = ai_available()
    total = db.scalar(select(func.coalesce(func.sum(UsageLog.cost_usd), 0.0)))
    return {"available": ok, "reason": why, "total_cost_usd": round(total or 0.0, 4), "functions": FUNCOES_PT}


@router.get("/documents/{doc_id}/ai")
def get_analysis(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = _doc(db, doc_id)
    a = db.scalar(select(AiAnalysis).where(AiAnalysis.document_id == d.id).order_by(AiAnalysis.id.desc()).limit(1))
    job = db.scalar(
        select(ProcessingJob).where(ProcessingJob.document_id == d.id, ProcessingJob.kind == "ia").order_by(ProcessingJob.id.desc()).limit(1)
    )
    cost = db.scalar(select(func.coalesce(func.sum(UsageLog.cost_usd), 0.0)).where(UsageLog.document_id == d.id))
    ok, why = ai_available()
    return {
        "available": ok,
        "reason": why,
        "job": {"status": job.status, "error": job.error} if job else None,
        "document_cost_usd": round(cost or 0.0, 5),
        "estimate": estimate(db, d) if d.status == "pronto" and not d.is_scanned else None,
        "analysis": None if not a else {
            "model": a.model,
            "created_at": a.created_at.isoformat(),
            "summary": a.summary,
            "central_argument": a.central_argument,
            "contribution_type": a.contribution_type,
            "contribution_label": CONTRIB_PT.get(a.contribution_type or "", a.contribution_type),
            "concepts": a.concepts,
            "insights": a.insights,
            "questions": a.questions,
            "discarded": a.discarded,
            "stats": a.stats,
        },
    }


@router.post("/documents/{doc_id}/ai/run")
def run_analysis(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = _doc(db, doc_id)
    ok, why = ai_available()
    if not ok:
        raise HTTPException(409, why)
    if d.status != "pronto":
        raise HTTPException(409, "Aguarde a extração do documento terminar.")
    if d.is_scanned:
        raise HTTPException(409, "PDF escaneado: sem texto para a IA analisar.")
    pending = db.scalar(select(ProcessingJob.id).where(
        ProcessingJob.document_id == d.id, ProcessingJob.kind == "ia", ProcessingJob.status.in_(("pendente", "executando"))
    ).limit(1))
    if not pending:
        db.add(ProcessingJob(document_id=d.id, kind="ia", status="pendente"))
        db.commit()
    return get_analysis(doc_id, db)


class Review(BaseModel):
    comment: str | None = None


def _suggestion(db: Session, ann_id: uuid.UUID) -> Annotation:
    a = db.get(Annotation, ann_id)
    if not a:
        raise HTTPException(404, "Anotação não encontrada.")
    if a.origin != "ia":
        raise HTTPException(409, "Só destaques sugeridos pela IA podem ser aceitos ou rejeitados.")
    if a.status != "sugerida":
        raise HTTPException(409, "Este destaque já foi revisado.")
    return a


@router.post("/annotations/{ann_id}/accept")
def accept(ann_id: uuid.UUID, body: Review | None = None, db: Session = Depends(get_db)):
    """Aceitar: cria uma anotação SUA, com registro de que veio da IA; a sugestão fica marcada como aceita."""
    a = _suggestion(db, ann_id)
    comment = (body.comment.strip() if body and body.comment else None)
    mine = Annotation(
        document_id=a.document_id, origin="autora", status="ativa", type="highlight", color="#1d4ed8",
        page=a.page, rects=a.rects, quoted_text=a.quoted_text, comment=comment, function=a.function,
        accepted_from_ai=True, source_annotation_id=a.id,
    )
    a.status = "aceita"
    db.add(mine)
    db.commit()
    return {"ok": True, "annotation_id": str(mine.id)}


@router.post("/annotations/{ann_id}/reject")
def reject(ann_id: uuid.UUID, db: Session = Depends(get_db)):
    a = _suggestion(db, ann_id)
    a.status = "rejeitada"
    db.commit()
    return {"ok": True}


class NotePatch(BaseModel):
    comment: str | None = None


@router.patch("/annotations/{ann_id}")
def edit_note(ann_id: uuid.UUID, body: NotePatch, db: Session = Depends(get_db)):
    """Editar o seu comentário numa anotação feita na plataforma (as do PDF são reimportadas do arquivo)."""
    a = db.get(Annotation, ann_id)
    if not a:
        raise HTTPException(404, "Anotação não encontrada.")
    if a.origin != "autora" or a.pdf_xref is not None:
        raise HTTPException(409, "Anotações que vieram do PDF não podem ser alteradas aqui; edite no arquivo e reprocesse.")
    a.comment = (body.comment or "").strip() or None
    db.commit()
    return {"ok": True}
