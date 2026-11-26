from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..security import (
    client_ip,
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
    return {"email": user.email, "csrf": csrf}


@protected.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db), _: User = Depends(require_user)):
    destroy_session(db, request, response)
    return {"ok": True}


@protected.get("/me")
def me(request: Request, user: User = Depends(require_user)):
    return {"email": user.email, "csrf": request.state.csrf}
