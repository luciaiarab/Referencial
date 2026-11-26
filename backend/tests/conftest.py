import os
import tempfile

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/biblioteca_test")
_tmp = tempfile.mkdtemp(prefix="bt-storage-")
os.environ.update(
    DATABASE_URL=TEST_DB,
    STORAGE_BACKEND="local",
    LOCAL_STORAGE_DIR=_tmp,
    RUN_WORKER_IN_PROCESS="false",
    CROSSREF_ENABLED="false",
    APP_ENV="test",
    SECRET_KEY="chave-de-teste",
)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.db import reset_engine, session_factory  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402

EMAIL = "autora@exemplo.org"
PASSWORD = "senha-de-teste-123"
BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))


@pytest.fixture(scope="session", autouse=True)
def _schema():
    eng = create_engine(TEST_DB)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        c.execute(text("DROP TEXT SEARCH CONFIGURATION IF EXISTS unaccent_simple"))
        # Simula os papéis que o Supabase expõe pela Data API
        c.execute(text("DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon; END IF; END $$"))
        c.execute(text("GRANT USAGE ON SCHEMA public TO anon; ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO anon"))
    eng.dispose()
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    command.upgrade(cfg, "head")
    reset_engine()
    yield


@pytest.fixture(autouse=True)
def _clean():
    with session_factory()() as db:
        db.execute(text("TRUNCATE users, sessions, login_attempts, documents, authors, tags, processing_jobs CASCADE"))
        db.add(User(email=EMAIL, password_hash=hash_password(PASSWORD)))
        db.commit()
    yield


@pytest.fixture
def db():
    with session_factory()() as s:
        yield s


@pytest.fixture
def anon():
    from app.main import app

    return TestClient(app)


@pytest.fixture
def client():
    """Cliente autenticado; envia o token CSRF em toda requisição."""
    from app.main import app

    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf"]
    return c
