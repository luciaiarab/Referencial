# Imagem única: compila o frontend e serve tudo pelo FastAPI (mesma origem, cookies SameSite=Strict).
FROM node:22-slim AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=frontend /fe/dist ./static
RUN useradd --create-home app && chown -R app /app
USER app
EXPOSE 8000
# Migrações + criação da usuária (só se não existir) + servidor
CMD ["sh", "-c", "alembic upgrade head && python -m app.cli inicializar && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
