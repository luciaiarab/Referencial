"""Autenticação de usuária única: Argon2id, sessão no servidor, cookie httpOnly, CSRF e força bruta."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import LoginAttempt, User, UserSession

_ph = PasswordHasher()  # Argon2id com parâmetros recomendados (RFC 9106)
_DUMMY_HASH = _ph.hash("senha-ficticia-para-tempo-constante")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
MIN_PASSWORD = 12


def hash_password(pw: str) -> str:
    if len(pw) < MIN_PASSWORD:
        raise ValueError(f"A senha precisa ter pelo menos {MIN_PASSWORD} caracteres.")
    return _ph.hash(pw)


def verify_password(stored: str | None, pw: str) -> bool:
    try:
        return _ph.verify(stored or _DUMMY_HASH, pw) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def client_ip(request: Request) -> str:
    # Atrás do proxy do Render, o IP real é o ÚLTIMO item do X-Forwarded-For (o que o proxy acrescentou);
    # itens anteriores podem ser forjados pelo cliente. O bloqueio por e-mail independe disso.
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[-1].strip()[:64]
    return (request.client.host if request.client else "desconhecido")[:64]


def is_locked_out(db: Session, email: str, ip: str) -> bool:
    s = get_settings()
    since = _now() - timedelta(minutes=s.login_window_minutes)
    failures = db.scalar(
        select(func.count())
        .select_from(LoginAttempt)
        .where(LoginAttempt.success.is_(False), LoginAttempt.at >= since)
        .where(or_(LoginAttempt.email == email, LoginAttempt.ip == ip))
    )
    return (failures or 0) >= s.login_max_failures


def record_attempt(db: Session, email: str, ip: str, success: bool) -> None:
    db.add(LoginAttempt(email=email, ip=ip, success=success))
    db.commit()


def create_session(db: Session, user: User, request: Request, response: Response) -> str:
    s = get_settings()
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    db.add(
        UserSession(
            token_hash=_token_hash(token),
            user_id=user.id,
            csrf_token=csrf,
            expires_at=_now() + timedelta(days=s.session_days),
            ip=client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:400],
        )
    )
    db.commit()
    max_age = s.session_days * 86400
    response.set_cookie(
        s.session_cookie, token, max_age=max_age, httponly=True, secure=s.is_prod, samesite="strict", path="/"
    )
    # Cookie de CSRF legível pelo JS (double-submit); o valor também é checado contra a sessão.
    response.set_cookie(s.csrf_cookie, csrf, max_age=max_age, httponly=False, secure=s.is_prod, samesite="strict", path="/")
    return csrf


def destroy_session(db: Session, request: Request, response: Response) -> None:
    s = get_settings()
    token = request.cookies.get(s.session_cookie)
    if token:
        sess = db.get(UserSession, _token_hash(token))
        if sess:
            db.delete(sess)
            db.commit()
    response.delete_cookie(s.session_cookie, path="/")
    response.delete_cookie(s.csrf_cookie, path="/")


def require_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Dependência aplicada a TODAS as rotas protegidas (ver main.py)."""
    s = get_settings()
    token = request.cookies.get(s.session_cookie)
    if not token:
        raise HTTPException(status_code=401, detail="Faça login para continuar.")
    sess = db.get(UserSession, _token_hash(token))
    if not sess or sess.expires_at < _now():
        raise HTTPException(status_code=401, detail="Sua sessão expirou. Faça login novamente.")
    if request.method not in SAFE_METHODS:
        header = request.headers.get("x-csrf-token", "")
        if not header or not secrets.compare_digest(header, sess.csrf_token):
            raise HTTPException(status_code=403, detail="Falha na verificação de segurança (CSRF). Recarregue a página.")
    user = db.get(User, sess.user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Faça login para continuar.")
    request.state.csrf = sess.csrf_token
    return user
