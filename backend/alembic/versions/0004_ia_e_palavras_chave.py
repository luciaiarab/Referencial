"""Análise da IA (M3), registro de consumo e reprocessamento para gerar tags das palavras-chave."""
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE ai_analyses (
            id BIGSERIAL PRIMARY KEY,
            document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            model VARCHAR(64) NOT NULL,
            summary TEXT,
            central_argument TEXT,
            contribution_type VARCHAR(32),
            concepts JSONB NOT NULL DEFAULT '[]',
            insights JSONB NOT NULL DEFAULT '[]',
            questions JSONB NOT NULL DEFAULT '[]',
            discarded JSONB NOT NULL DEFAULT '[]',
            stats JSONB NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX ix_ai_analyses_document_id ON ai_analyses (document_id);

        CREATE TABLE usage_logs (
            id BIGSERIAL PRIMARY KEY,
            document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
            purpose VARCHAR(32) NOT NULL,
            model VARCHAR(64) NOT NULL,
            input_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX ix_usage_logs_document_id ON usage_logs (document_id);

        ALTER TABLE ai_analyses ENABLE ROW LEVEL SECURITY;
        ALTER TABLE usage_logs ENABLE ROW LEVEL SECURITY;

        -- Reprocessa os documentos já importados para gerar as tags a partir das palavras-chave
        INSERT INTO processing_jobs (document_id, kind, status, attempts, max_attempts, run_after, created_at)
        SELECT id, 'extracao', 'pendente', 0, 3, now(), now() FROM documents WHERE status = 'pronto';
        """
    )
    op.execute(
        """
        DO $$
        DECLARE r text;
        BEGIN
          FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
              EXECUTE format('REVOKE ALL ON ai_analyses, usage_logs FROM %I', r);
              EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
            END IF;
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS usage_logs, ai_analyses")
