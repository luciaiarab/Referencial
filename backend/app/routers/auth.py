from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User, UserSession
from ..security import (
    MIN_PASSWORD,
    _token_hash,
    client_ip,
    hash_password,
    create_session,
    destroy_session,
    is_locked_out,
    record_attempt,
    require_user,
    verify_password,
)

public = APIRouter(prefix="/api/auth", tags=["auth"])
protected = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


@public.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()[:320]
    ip = client_ip(request)
    if is_locked_out(db, email, ip):
        raise HTTPException(429, "Muitas tentativas sem sucesso. Aguarde 15 minutos e tente novamente.")
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if not verify_password(user.password_hash if user else None, body.password):
        record_attempt(db, email, ip, False)
        raise HTTPException(401, "E-mail ou senha incorretos.")
    record_attempt(db, email, ip, True)
    csrf = create_session(db, user, request, response)
    return {"email": user.email, "csrf": csrf, "must_change_password": user.must_change_password}


@protected.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db), _: User = Depends(require_user)):
    destroy_session(db, request, response)
    return {"ok": True}


@protected.get("/me")
def me(request: Request, user: User = Depends(require_user)):
    return {"email": user.email, "csrf": request.state.csrf, "must_change_password": user.must_change_password}


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


@protected.post("/password")
def change_password(body: PasswordChange, request: Request, db: Session = Depends(get_db), user: User = Depends(require_user)):
    ip = client_ip(request)
    if is_locked_out(db, user.email, ip):
        raise HTTPException(429, "Muitas tentativas sem sucesso. Aguarde 15 minutos e tente novamente.")
    if not verify_password(user.password_hash, body.current_password):
        record_attempt(db, user.email, ip, False)
        raise HTTPException(400, "A senha atual está incorreta.")
    if body.new_password == body.current_password:
        raise HTTPException(422, "A nova senha precisa ser diferente da atual.")
    if len(body.new_password) < MIN_PASSWORD:
        raise HTTPException(422, f"A nova senha precisa ter pelo menos {MIN_PASSWORD} caracteres.")
    user = db.get(User, user.id)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    # Encerra todas as outras sessões; mantém a atual
    from ..config import get_settings

    current = _token_hash(request.cookies.get(get_settings().session_cookie, ""))
    db.query(UserSession).filter(UserSession.user_id == user.id, UserSession.token_hash != current).delete()
    db.commit()
    return {"ok": True}
