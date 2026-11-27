# CLAUDE.md — Biblioteca Referencial

Biblioteca de PDFs para o referencial teórico de uma tese (usuária única). Interface e mensagens em **português do Brasil**; trechos citados sempre no **idioma original**.

## Princípios (inegociáveis)

1. **Proveniência**: toda anotação tem `origin ∈ {autora, ia}`. A base impõe isso com `CHECK` (`ck_annotations_status_by_origin`): `autora` só tem status `ativa`; `ia` só `sugerida|aceita|rejeitada`. Destaque da IA aceito vira uma **nova** anotação `autora` com `accepted_from_ai=true` e `source_annotation_id` apontando para a original (M3). Visualmente: azul = autora (`autora` no Tailwind), roxo = IA (`ia`). Nunca reutilizar uma cor para a outra.
2. **Fidelidade**: destaque da IA só é salvo se o trecho for encontrado literalmente no texto extraído da página (após `normalize_for_match`, em `app/extraction/text.py`). Sem correspondência aproximada. Não encontrado → descartado e registrado.
3. **Rastreabilidade**: relações entre documentos sempre com evidências (trechos lado a lado) — M4.
4. **Segurança**: toda rota `/api/*` exige sessão, exceto `POST /api/auth/login` e `GET /api/health`. O teste `test_every_api_route_requires_login` percorre o OpenAPI e falha se alguma rota nova responder sem login. **Toda rota nova deve entrar em um router incluído com `dependencies=[Depends(require_user)]`.**
5. **Segredos** só em variáveis de ambiente. Nunca commitar `.env`.
6. **Simplicidade e custo zero** no início (Render free + Supabase free).

## Arquitetura

- `backend/` — FastAPI + SQLAlchemy 2 + Alembic + psycopg 3. Serve também o frontend compilado (`backend/static`, mesma origem → cookies `SameSite=Strict`, sem CORS).
- `frontend/` — React 18 + Vite + TypeScript + Tailwind 3.
- Banco: Postgres (Supabase em produção). Busca textual com a configuração `unaccent_simple` (ignora acentos, igual em PT/EN/ES); colunas `tsv` geradas em `documents` e `pages`.
- Armazenamento: interface `StorageBackend` (`app/storage.py`). `supabase` (bucket privado, URL de upload assinada, URL de leitura assinada de 5 min) ou `local` (dev/testes; rotas `/api/storage/local/*` exigem sessão **e** token HMAC).
- Upload: navegador calcula SHA-256 → `POST /api/documents/uploads` (recusa duplicata por hash com 409) → envia direto ao bucket (XHR com progresso) → `POST /upload-complete` (servidor confere o hash e enfileira).
- Fila: tabela `processing_jobs` com `SELECT … FOR UPDATE SKIP LOCKED` (`app/worker.py`). Roda como thread dentro da API (`RUN_WORKER_IN_PROCESS=true`, plano gratuito tem um só serviço) ou `python -m app.worker`. 3 tentativas com backoff; jobs presos >15 min são retomados.
- Extração (`app/extraction/`): PyMuPDF. Texto por página com coordenadas de palavras (`pages.words`), anotações nativas, detecção de escaneado, metadados (DOI, título por maior fonte), idioma (lingua), Crossref.
  - Texto de highlight/underline: **por caractere** (centro do caractere dentro do quad), linhas unidas desfazendo hifenização.
  - `ink_highlight`: traço à mão largo ou translúcido (marca-texto do app Android do Google Drive) — texto sob o traço; limites aproximados (avisado na interface).
  - Reextração substitui só anotações com `pdf_xref` (as do PDF); nunca apaga IA/aceitas.
  - Metadados com `metadata_source='manual'` nunca são sobrescritos pela reextração.
  - Palavras-chave (`app/extraction/keywords.py`: "Palavras-chave", "Keywords", "Palabras clave", "Mots-clés" nas 3 primeiras páginas + metadados do PDF) viram **tags** automaticamente. Tags são somadas, nunca removidas; comparação sem acento/caixa (`tag_key`).
- IA (`app/ai/`): `analysis.py` monta o prompt com o texto das páginas **idêntico** ao usado na validação (`locate.build_index`: palavras normalizadas, hifenização desfeita), chama `claude-haiku-5-5` com saída estruturada (Pydantic `Analise`: resumo, argumento central, tipo de contribuição, conceitos com definição do autor, destaques por função, pontos de atenção, perguntas). Cada trecho passa por `locate()` (busca exata, sem diferença de caixa, sem reticências, mín. 12 caracteres); se não achar → vai para `discarded`. Destaques válidos viram `Annotation(origin='ia', status='sugerida')`; os que repetem marcação da autora são omitidos. Consumo em `usage_logs` (preço por modelo em `PRICES`). Tarefa `ia` na fila roda automaticamente após a extração (uma vez por documento) se `ANTHROPIC_API_KEY` existir; falha da IA nunca muda o status do documento.
  - Aceitar (`POST /api/annotations/{id}/accept`) cria anotação `autora` com `accepted_from_ai=true` + `source_annotation_id`; a sugestão fica `aceita`. Rejeitar → `rejeitada` (não volta em reanálises).
  - Nos testes, `call_model` é substituído por um falso (`tests/test_ai.py`); nenhum teste chama a API real.
- Autenticação (`app/security.py`): Argon2id, sessão no servidor (tabela `sessions`, token guardado como SHA-256), cookie `httpOnly; SameSite=Strict; Secure` (em prod), CSRF double-submit (`X-CSRF-Token` = `sessions.csrf_token`), bloqueio após 5 falhas em 15 min por e-mail ou IP. Sem cadastro pela interface.
- Senha: `POST /api/auth/password` (troca encerra as outras sessões). A usuária criada no deploy (`INITIAL_USER_*`) recebe `must_change_password=true` e a interface exige a troca no primeiro acesso (Render free não tem terminal).
- Supabase: migração `0002_rls` liga RLS sem policies e revoga `anon/authenticated` em todas as tabelas (a Data API do Supabase não enxerga nada).

- Leitor (M2, `frontend/src/pages/ReaderPage.tsx`, carregado sob demanda): PDF.js 4.10 (`src/pdf.ts`; worker servido pela app, `isEvalSupported: false`, arquivo baixado inteiro porque a URL assinada expira). Camadas por página: canvas → anotações (coordenadas PyMuPDF × zoom; autora = cor original + sublinhado azul sólido, IA = roxo tracejado) → camada de texto (seleção). Selecionar texto cria rascunho de **nota no trecho** (`POST /api/documents/{id}/passage-notes` → `Annotation` tipo `passage_note`, origin `autora`, `pdf_xref` NULL). Notas livres: tabela `document_notes` (`/api/documents/{id}/notes`, `/api/notes/{id}`). Só anotações criadas na plataforma podem ser editadas/apagadas; as do PDF não.

## Comandos

```bash
# Backend (de backend/)
python -m venv ../.venv && ../.venv/bin/pip install -r requirements-dev.txt
../.venv/bin/alembic upgrade head
../.venv/bin/uvicorn app.main:app --reload          # http://localhost:8000
../.venv/bin/python -m app.cli criar-usuaria email@exemplo.org
../.venv/bin/python -m app.cli trocar-senha email@exemplo.org   # encerra todas as sessões
TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/biblioteca_test ../.venv/bin/python -m pytest -q

# Frontend (de frontend/)
npm ci && npm run dev        # http://localhost:5173 com proxy de /api para :8000
npm run build && rm -rf ../backend/static && cp -r dist ../backend/static

# Tudo em Docker
docker compose up --build    # http://localhost:8000
```

Nova migração: criar `backend/alembic/versions/000N_nome.py` com `revision`/`down_revision`; SQL explícito; se criar tabela, incluir na lista do RLS (`ENABLE ROW LEVEL SECURITY`).

## Variáveis de ambiente

Ver `.env.example`. Principais: `DATABASE_URL` (prefixo `postgresql+psycopg://`; no Supabase usar o **Session pooler**, IPv4), `APP_ENV=prod`, `SECRET_KEY`, `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_BUCKET`, `MAX_UPLOAD_MB` (50 no plano gratuito do Supabase), `INITIAL_USER_EMAIL`/`INITIAL_USER_PASSWORD` (só no primeiro deploy), `CROSSREF_MAILTO` (opcional), `AI_ENABLED` (padrão true), `ANTHROPIC_API_KEY` (sem ela a IA fica indisponível e a interface avisa), `AI_MODEL` (padrão `claude-haiku-5-5`), `AI_AUTO_RUN`.

## Testes e fixtures

- PDFs de teste são **gerados** em `backend/tests/fixtures.py` (textos genéricos PT/EN/ES com anotações conhecidas). Nenhum PDF real é versionado (decisão da usuária).
- Testes obrigatórios: extração de anotações (`test_extraction.py`), controle de acesso (`test_access.py`), fluxo de documentos (`test_documents.py`); validação literal da IA entra no M3.
- Os testes recriam o schema `public` do banco apontado por `TEST_DATABASE_URL` — **nunca** apontar para o banco de produção.

## Decisões registradas

| Data | Decisão | Motivo |
|---|---|---|
| 2026-11 | Render (free) + Supabase (free: Postgres + Storage) | Custo zero no início; subdomínio `onrender.com` com HTTPS |
| 2026-11 | Fila em tabela Postgres, worker em thread | Sem Redis; plano gratuito tem um só serviço |
| 2026-11 | Frontend servido pelo FastAPI | Mesma origem: cookies Strict, sem CORS |
| 2026-11 | Login e-mail + senha (sem TOTP) | Pedido da usuária |
| 2026-11 | Modelo de IA mais barato (Claude Haiku 5.5) no M3 | Pedido da usuária; textos são públicos; validação literal protege a fidelidade |
| 2026-11 | Limite de upload 50 MB | Limite do Supabase free; acervo são artigos de periódicos |
| 2026-11 | Nome: "Biblioteca Referencial" | Pedido da usuária |
| 2026-11 | Palavras-chave dos artigos viram tags | Pedido da usuária: navegar por artigos relacionados pelas palavras-chave |
| 2026-11 | M3 antecipado: análise da IA com pontos de atenção e perguntas | Pedido da usuária: a IA deve complementar a leitura dela |
| 2026-11 | IA pronta, mas **desativada** (sem `ANTHROPIC_API_KEY`) | Decisão da usuária: adiar o investimento. Para ativar: chave no Render (Environment) e redeploy |
| 2026-11 | Anotações via Google Drive | Comentários do Drive web NÃO ficam no PDF (ficam no Drive); marca-texto do app Android fica no PDF como Ink → `ink_highlight`. Importar comentários via API do Drive é opção futura |

## Produção (estado atual)

- Supabase: projeto `zptjuulrkjhbovabdlyx` (us-east-2). A aplicação conecta com o papel dedicado `referencial_app` (dono das tabelas que cria; `search_path = public, extensions`) pelo Session pooler `aws-0-us-east-2.pooler.supabase.com:5432`, usuário `referencial_app.zptjuulrkjhbovabdlyx`. Extensões `unaccent`/`pgcrypto` no schema `extensions`. Bucket `pdfs` privado, 50 MB, só `application/pdf`.
- Render: serviço web gratuito (Docker, região ohio), deploy automático a cada push na `main`. Segredos só nas variáveis do Render.
- O deploy automático do Render (push na `main`) não disparou nos testes: após o push, iniciar o deploy pela API (`POST https://api.render.com/v1/services/srv-dc4omoc9v7es73fqrag0/deploys`) e acompanhar até `live`.
- Manutenção de dados pela Management API do Supabase: o papel `postgres` não tem acesso às tabelas da aplicação; usar `grant referencial_app to postgres; set role referencial_app; …; reset role; revoke referencial_app from postgres;` na mesma consulta.
- Commits com identidade genérica (`Biblioteca Referencial <noreply@users.noreply.github.com>`), sem e-mail pessoal.
- Ambiente de nuvem do Claude `referencial`: libera `api.supabase.com` e `api.render.com`, com as chaves de API injetadas pelo proxy (nunca aparecem no código nem no chat).

## Limitações conhecidas (plano gratuito)

- Render free hiberna após ~15 min sem uso; o primeiro acesso leva ~1 min. A fila só processa com o serviço acordado.
- Supabase free pausa o projeto após ~7 dias sem atividade (os dados são mantidos; reativar no painel). Sem backup automático no free → rotina de backup no M5.

## Marcos

- [x] M1: infraestrutura, login, upload, extração (metadados, texto, anotações), listagem/filtros/busca
- [x] M2: leitor PDF.js com anotações sobrepostas e filtros minhas/IA, notas livres por documento e por trecho
- [x] M3: IA (resumo, conceitos, destaques, pontos de atenção, perguntas) com validação literal, aceitar/rejeitar, custo — falta: editar o texto de um destaque, teto de gasto mensal
- [ ] M4: embeddings multilíngues, relações, grafo
- [ ] M5: conceitos, capítulos, exportações (Markdown, BibTeX, CSL JSON), backup
