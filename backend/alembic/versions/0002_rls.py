"""Supabase expõe o schema public pela Data API (PostgREST) às chaves anon/authenticated.

Ativamos RLS sem nenhuma policy em todas as tabelas: para esses papéis, nenhuma linha é visível.
A aplicação conecta como dona das tabelas (postgres), que não é afetada por RLS.
Também revogamos privilégios dos papéis anon/authenticated quando existem (Supabase).
"""
from alembic import op

revision = "0002"
down_revision = "0001"

TABLES = [
    "users", "sessions", "login_attempts", "authors", "tags", "documents", "document_authors",
    "document_tags", "pages", "annotations", "processing_jobs", "alembic_version",
]


def upgrade() -> None:
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        DO $$
        DECLARE r text;
        BEGIN
          FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
              EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
              EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
              EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM %I', r);
            END IF;
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
