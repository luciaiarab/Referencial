"""Aplicação FastAPI. Serve a API em /api e o frontend compilado (mesma origem, sem CORS)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .config import get_settings
from .db import session_factory
from .routers import ai, auth, documents, notes, storage_local
from .security import require_user

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop = None
    if get_settings().run_worker_in_process:
        from .worker import start_in_thread

        stop = start_in_thread()
    yield
    if stop:
        stop.set()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="Biblioteca Referencial",
        lifespan=lifespan,
        docs_url=None if s.is_prod else "/api/docs",
        redoc_url=None,
        openapi_url=None if s.is_prod else "/api/openapi.json",
    )

    # Rotas públicas: apenas login e health. TODO o resto exige sessão.
    app.include_router(auth.public)
    protected = [Depends(require_user)]
    app.include_router(auth.protected)
    app.include_router(documents.router, dependencies=protected)
    app.include_router(ai.router, dependencies=protected)
    app.include_router(notes.router, dependencies=protected)
    app.include_router(storage_local.router, dependencies=protected)

    @app.get("/api/health")
    def health():
        with session_factory()() as db:
            db.execute(text("select 1"))
        return {"ok": True}

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        errors = [{"loc": [str(x) for x in e.get("loc", [])], "msg": str(e.get("msg", ""))} for e in exc.errors()[:5]]
        return JSONResponse(status_code=422, content={"detail": "Dados inválidos na requisição.", "errors": errors})

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        storage_origin = s.supabase_url.rstrip("/") if s.storage_backend == "supabase" else ""
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            f"connect-src 'self' {storage_origin}; "
            f"frame-src 'self' {storage_origin}; "
            "img-src 'self' data: blob:; "
            "font-src 'self' data: blob:; "
            "style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; "
            "worker-src 'self' blob:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if s.is_prod:
            resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # Frontend (SPA). Os arquivos estáticos não contêm dados; os dados só vêm da API autenticada.
    if STATIC_DIR.exists():
        app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Não encontrado."})
            candidate = (STATIC_DIR / full_path).resolve()
            if full_path and candidate.is_file() and STATIC_DIR in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
