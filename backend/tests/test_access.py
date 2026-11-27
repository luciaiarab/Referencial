"""Controle de acesso: nada além de login/health responde sem sessão; CSRF; força bruta; links assinados."""
import hashlib
import re
import uuid

from app.main import app

from .conftest import EMAIL, PASSWORD
from .fixtures import make_text_pdf

PUBLIC = {("POST", "/api/auth/login"), ("GET", "/api/health")}


def _fill(path: str) -> str:
    def repl(m):
        name = m.group(1)
        if name == "page_no":
            return "1"
        if name == "token":
            return "token-invalido"
        return str(uuid.uuid4())

    return re.sub(r"\{(\w+)(?::\w+)?\}", repl, path)


def _api_routes():
    # O esquema OpenAPI lista todas as rotas registradas (nenhuma rota /api usa include_in_schema=False)
    for path, ops in app.openapi()["paths"].items():
        if path.startswith("/api/"):
            for m in ops:
                yield m.upper(), path


def test_every_api_route_requires_login(anon):
    routes = list(_api_routes())
    assert len(routes) > 10
    for method, path in routes:
        if (method, path) in PUBLIC:
            continue
        r = anon.request(method, _fill(path), json={})
        assert r.status_code == 401, f"{method} {path} respondeu {r.status_code} sem login"


def test_pdf_not_accessible_without_login(client, anon):
    data = make_text_pdf("pt")
    sha = hashlib.sha256(data).hexdigest()
    init = client.post("/api/documents/uploads", json={"filename": "a.pdf", "size": len(data), "sha256": sha}).json()
    up = init["upload"]
    assert client.put(up["url"], content=data, headers=up["headers"]).status_code == 200
    assert client.post(f"/api/documents/{init['document_id']}/upload-complete").status_code == 200
    url = client.get(f"/api/documents/{init['document_id']}/file-url").json()["url"]
    # Com sessão: baixa. Sem sessão, mesmo tendo o link assinado: 401.
    assert client.get(url).content == data
    assert anon.get(url).status_code == 401
    # Sem sessão também não envia arquivo
    assert anon.put(up["url"], content=b"%PDF-x").status_code == 401


def test_tampered_or_wrong_action_token_rejected(client):
    data = make_text_pdf("en")
    sha = hashlib.sha256(data).hexdigest()
    init = client.post("/api/documents/uploads", json={"filename": "b.pdf", "size": len(data), "sha256": sha}).json()
    put_url = init["upload"]["url"]
    assert client.get(put_url).status_code == 403  # token de envio não serve para leitura
    body, sig = put_url.rsplit(".", 1)
    assert client.put(body + "." + ("0" * len(sig)), content=data).status_code == 403


def test_csrf_required_on_mutations(client):
    token = client.headers.pop("X-CSRF-Token")
    r = client.post("/api/documents/uploads", json={"filename": "a.pdf", "size": 10, "sha256": "0" * 64})
    assert r.status_code == 403
    client.headers["X-CSRF-Token"] = "errado"
    assert client.post("/api/auth/logout").status_code == 403
    client.headers["X-CSRF-Token"] = token
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/documents").status_code == 401  # sessão destruída


def test_session_cookie_is_httponly_and_strict(anon):
    r = anon.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    cookies = r.headers.get_list("set-cookie")
    sess = next(c for c in cookies if c.startswith("bt_session="))
    assert "HttpOnly" in sess and "SameSite=strict" in sess.replace("Strict", "strict")


def test_bruteforce_lockout(anon):
    for _ in range(5):
        assert anon.post("/api/auth/login", json={"email": EMAIL, "password": "errada-errada"}).status_code == 401
    # Bloqueada mesmo com a senha correta
    r = anon.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 429
    assert "Aguarde" in r.json()["detail"]


def test_wrong_email_same_message(anon):
    a = anon.post("/api/auth/login", json={"email": "outra@exemplo.org", "password": PASSWORD})
    b = anon.post("/api/auth/login", json={"email": EMAIL, "password": "senha-errada-x"})
    assert a.status_code == b.status_code == 401
    assert a.json()["detail"] == b.json()["detail"] == "E-mail ou senha incorretos."


def test_security_headers(anon):
    r = anon.get("/api/health")
    assert r.status_code == 200
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_supabase_data_api_roles_cannot_read_tables(db):
    """Com a chave anon do Supabase, nenhuma tabela pode ser lida (RLS + REVOKE)."""
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import ProgrammingError

    for table in ("users", "sessions", "documents", "annotations", "pages"):
        db.execute(text("SET ROLE anon"))
        try:
            with pytest.raises(ProgrammingError):
                db.execute(text(f"SELECT * FROM {table}")).all()
        finally:
            db.rollback()
            db.execute(text("RESET ROLE"))


def test_change_password_flow(client, anon, db):
    from app.models import User
    from sqlalchemy import select

    u = db.scalar(select(User))
    u.must_change_password = True
    db.commit()
    assert client.get("/api/auth/me").json()["must_change_password"] is True
    r = client.post("/api/auth/password", json={"current_password": "errada-errada", "new_password": "nova-senha-segura-1"})
    assert r.status_code == 400
    r = client.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "curta"})
    assert r.status_code == 422
    # outra sessão aberta deve ser encerrada após a troca
    other = anon.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert other.status_code == 200
    r = client.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "nova-senha-segura-1"})
    assert r.status_code == 200
    assert client.get("/api/auth/me").json()["must_change_password"] is False
    assert anon.get("/api/documents").status_code == 401
    assert anon.post("/api/auth/login", json={"email": EMAIL, "password": "nova-senha-segura-1"}).status_code == 200


def test_bootstrap_requires_password_change(monkeypatch, db):
    from sqlalchemy import select, text

    from app.cli import bootstrap
    from app.models import User

    db.execute(text("TRUNCATE users CASCADE"))
    db.commit()
    monkeypatch.setenv("INITIAL_USER_EMAIL", "Nova@Exemplo.org")
    monkeypatch.setenv("INITIAL_USER_PASSWORD", "provisoria-123456")
    bootstrap()
    db.expire_all()
    u = db.scalar(select(User))
    assert u.email == "nova@exemplo.org" and u.must_change_password is True
    bootstrap()  # segunda execução não cria outra usuária
    assert len(db.scalars(select(User)).all()) == 1
