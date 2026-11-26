"""Esquema inicial (M1): usuários, sessões, documentos, páginas, anotações, tags, jobs."""
from alembic import op

revision = "0001"
down_revision = None

DDL = r"""
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE authors (
	id UUID NOT NULL, 
	name VARCHAR(400) NOT NULL, 
	name_key VARCHAR(400) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name_key)
);
CREATE TABLE documents (
	id UUID NOT NULL, 
	title TEXT, 
	year INTEGER, 
	journal TEXT, 
	doi VARCHAR(255), 
	language VARCHAR(8), 
	abstract TEXT, 
	authors_text TEXT, 
	file_hash VARCHAR(64) NOT NULL, 
	storage_key VARCHAR(300) NOT NULL, 
	file_size BIGINT NOT NULL, 
	original_filename VARCHAR(400) NOT NULL, 
	page_count INTEGER, 
	is_scanned BOOLEAN NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	status_detail TEXT, 
	reading_status VARCHAR(16) NOT NULL, 
	metadata_source VARCHAR(16), 
	duplicate_of UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_documents_status CHECK (status IN ('aguardando_upload', 'na_fila', 'processando', 'pronto', 'erro')), 
	CONSTRAINT ck_documents_reading CHECK (reading_status IN ('nao_lido', 'lendo', 'lido')), 
	UNIQUE (file_hash), 
	FOREIGN KEY(duplicate_of) REFERENCES documents (id) ON DELETE SET NULL
);
CREATE INDEX ix_documents_doi ON documents (doi);
CREATE TABLE login_attempts (
	id BIGSERIAL NOT NULL, 
	email VARCHAR(320) NOT NULL, 
	ip VARCHAR(64) NOT NULL, 
	success BOOLEAN NOT NULL, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_login_attempts_at ON login_attempts (at);
CREATE INDEX ix_login_attempts_email ON login_attempts (email);
CREATE INDEX ix_login_attempts_ip ON login_attempts (ip);
CREATE TABLE tags (
	id UUID NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);
CREATE TABLE users (
	id UUID NOT NULL, 
	email VARCHAR(320) NOT NULL, 
	password_hash TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (email)
);
CREATE TABLE annotations (
	id UUID NOT NULL, 
	document_id UUID NOT NULL, 
	origin VARCHAR(8) NOT NULL, 
	type VARCHAR(32) NOT NULL, 
	color VARCHAR(9), 
	page INTEGER NOT NULL, 
	rects JSONB NOT NULL, 
	quoted_text TEXT, 
	comment TEXT, 
	replies JSONB NOT NULL, 
	author_name VARCHAR(200), 
	annotated_at TIMESTAMP WITH TIME ZONE, 
	status VARCHAR(16) NOT NULL, 
	function VARCHAR(32), 
	accepted_from_ai BOOLEAN NOT NULL, 
	source_annotation_id UUID, 
	pdf_xref INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_annotations_origin CHECK (origin IN ('autora', 'ia')), 
	CONSTRAINT ck_annotations_status_by_origin CHECK ((origin = 'autora' AND status = 'ativa') OR (origin = 'ia' AND status IN ('sugerida', 'aceita', 'rejeitada'))), 
	CONSTRAINT uq_annotations_pdf_xref UNIQUE (document_id, pdf_xref), 
	FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE, 
	FOREIGN KEY(source_annotation_id) REFERENCES annotations (id) ON DELETE SET NULL
);
CREATE INDEX ix_annotations_document_id ON annotations (document_id);
CREATE TABLE document_authors (
	document_id UUID NOT NULL, 
	author_id UUID NOT NULL, 
	position INTEGER NOT NULL, 
	PRIMARY KEY (document_id, author_id), 
	FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE, 
	FOREIGN KEY(author_id) REFERENCES authors (id) ON DELETE CASCADE
);
CREATE TABLE document_tags (
	document_id UUID NOT NULL, 
	tag_id UUID NOT NULL, 
	PRIMARY KEY (document_id, tag_id), 
	FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE, 
	FOREIGN KEY(tag_id) REFERENCES tags (id) ON DELETE CASCADE
);
CREATE TABLE pages (
	id BIGSERIAL NOT NULL, 
	document_id UUID NOT NULL, 
	page_no INTEGER NOT NULL, 
	width DOUBLE PRECISION NOT NULL, 
	height DOUBLE PRECISION NOT NULL, 
	text TEXT NOT NULL, 
	words JSONB NOT NULL, 
	language VARCHAR(8), 
	PRIMARY KEY (id), 
	UNIQUE (document_id, page_no), 
	FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE
);
CREATE INDEX ix_pages_document_id ON pages (document_id);
CREATE TABLE processing_jobs (
	id BIGSERIAL NOT NULL, 
	document_id UUID, 
	kind VARCHAR(32) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	attempts INTEGER NOT NULL, 
	max_attempts INTEGER NOT NULL, 
	error TEXT, 
	run_after TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	locked_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_jobs_status CHECK (status IN ('pendente', 'executando', 'concluido', 'erro')), 
	FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE
);
CREATE INDEX ix_processing_jobs_document_id ON processing_jobs (document_id);
CREATE INDEX ix_processing_jobs_status ON processing_jobs (status);
CREATE TABLE sessions (
	token_hash VARCHAR(64) NOT NULL, 
	user_id UUID NOT NULL, 
	csrf_token VARCHAR(64) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	ip VARCHAR(64), 
	user_agent VARCHAR(400), 
	PRIMARY KEY (token_hash), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

-- Busca textual que ignora acentos e funciona igual em PT/EN/ES
CREATE TEXT SEARCH CONFIGURATION unaccent_simple (COPY = simple);
ALTER TEXT SEARCH CONFIGURATION unaccent_simple
    ALTER MAPPING FOR hword, hword_part, word WITH unaccent, simple;

ALTER TABLE documents ADD COLUMN tsv tsvector GENERATED ALWAYS AS (
    setweight(to_tsvector('unaccent_simple'::regconfig, coalesce(title, '')), 'A') ||
    setweight(to_tsvector('unaccent_simple'::regconfig, coalesce(authors_text, '')), 'A') ||
    setweight(to_tsvector('unaccent_simple'::regconfig, coalesce(journal, '')), 'B') ||
    setweight(to_tsvector('unaccent_simple'::regconfig, coalesce(abstract, '')), 'B')
) STORED;
CREATE INDEX ix_documents_tsv ON documents USING gin (tsv);

ALTER TABLE pages ADD COLUMN tsv tsvector GENERATED ALWAYS AS (
    to_tsvector('unaccent_simple'::regconfig, coalesce(text, ''))
) STORED;
CREATE INDEX ix_pages_tsv ON pages USING gin (tsv);
"""


def upgrade() -> None:
    op.execute(DDL)


def downgrade() -> None:
    op.execute(
        "DROP TABLE IF EXISTS processing_jobs, annotations, pages, document_tags, document_authors, "
        "tags, documents, authors, login_attempts, sessions, users CASCADE; "
        "DROP TEXT SEARCH CONFIGURATION IF EXISTS unaccent_simple;"
    )
