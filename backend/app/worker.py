"""Fila de tarefas em tabela do Postgres (SELECT ... FOR UPDATE SKIP LOCKED).

Roda como thread dentro da API (plano gratuito do Render tem um só serviço) ou como processo:
    python -m app.worker
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import session_factory
from .models import Document, ProcessingJob
from .pipeline import process_document

log = logging.getLogger(__name__)
STALE_AFTER = timedelta(minutes=15)
from .ai.analysis import analyze_document  # noqa: E402

HANDLERS = {"extracao": process_document, "ia": analyze_document}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def enqueue(db: Session, document_id: uuid.UUID, kind: str = "extracao") -> ProcessingJob:
    job = ProcessingJob(document_id=document_id, kind=kind, status="pendente")
    db.add(job)
    return job


def claim_next(db: Session) -> ProcessingJob | None:
    now = _now()
    job = db.scalar(
        select(ProcessingJob)
        .where(
            or_(
                (ProcessingJob.status == "pendente") & (ProcessingJob.run_after <= now),
                (ProcessingJob.status == "executando") & (ProcessingJob.locked_at < now - STALE_AFTER),
            )
        )
        .order_by(ProcessingJob.run_after, ProcessingJob.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        db.rollback()
        return None
    job.status = "executando"
    job.locked_at = now
    job.attempts += 1
    db.commit()
    return job


def run_one(db: Session) -> bool:
    """Executa uma tarefa, se houver. Retorna True se executou algo."""
    job = claim_next(db)
    if job is None:
        return False
    handler = HANDLERS.get(job.kind)
    try:
        if handler is None:
            raise RuntimeError(f"Tipo de tarefa desconhecido: {job.kind}")
        handler(db, job.document_id)
        job = db.get(ProcessingJob, job.id)
        job.status = "concluido"
        job.finished_at = _now()
        job.error = None
        db.commit()
    except Exception as e:  # noqa: BLE001 — registrar qualquer falha na tarefa
        log.exception("Tarefa %s falhou", job.id)
        db.rollback()
        job = db.get(ProcessingJob, job.id)
        job.error = f"{type(e).__name__}: {e}"[:2000]
        # Só a extração muda o status do documento; falha da IA não "quebra" o documento.
        doc = db.get(Document, job.document_id) if job.document_id and job.kind == "extracao" else None
        permanent = job.kind == "ia" and isinstance(e, RuntimeError)  # sem chave, recusa, escaneado: não insistir
        if job.attempts < job.max_attempts and not permanent:
            job.status = "pendente"
            job.run_after = _now() + timedelta(seconds=30 * 2 ** job.attempts)
            if doc:
                doc.status = "na_fila"
                doc.status_detail = f"Falhou na tentativa {job.attempts}; nova tentativa em breve."
        else:
            job.status = "erro"
            job.finished_at = _now()
            if doc:
                doc.status = "erro"
                doc.status_detail = "Não foi possível processar o PDF. Use “Reprocessar” ou verifique se o arquivo abre normalmente."
        db.commit()
    return True


def loop(stop: threading.Event) -> None:
    poll = get_settings().worker_poll_seconds
    log.info("Worker iniciado")
    while not stop.is_set():
        try:
            with session_factory()() as db:
                worked = run_one(db)
        except Exception:  # noqa: BLE001 — banco indisponível etc.: espera e tenta de novo
            log.exception("Erro no loop do worker")
            worked = False
        if not worked:
            stop.wait(poll)


def start_in_thread() -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=loop, args=(stop,), daemon=True, name="worker").start()
    return stop


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ev = threading.Event()
    try:
        loop(ev)
    except KeyboardInterrupt:
        ev.set()
        time.sleep(0.1)
