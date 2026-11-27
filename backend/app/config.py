"""Configuração lida exclusivamente de variáveis de ambiente (nunca do repositório)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Banco (Supabase em produção; Postgres local em desenvolvimento)
    database_url: str = "postgresql+psycopg://postgres@localhost:5432/biblioteca"

    # Ambiente: "dev" desliga o cookie Secure para permitir http://localhost
    app_env: str = "dev"
    # Origem pública (ex.: https://biblioteca-tese.onrender.com) — usada em CSP/CORS
    public_url: str = "http://localhost:8000"

    # Chave para assinar tokens internos (gerar com: python -c "import secrets;print(secrets.token_urlsafe(48))")
    secret_key: str = "dev-inseguro-troque-em-producao"

    # Sessão
    session_days: int = 14
    session_cookie: str = "bt_session"
    csrf_cookie: str = "bt_csrf"

    # Força bruta: N falhas na janela bloqueiam por e-mail e por IP
    login_max_failures: int = 5
    login_window_minutes: int = 15

    # Armazenamento: "supabase" ou "local"
    storage_backend: str = "local"
    local_storage_dir: str = "./data/storage"
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_bucket: str = "pdfs"
    signed_url_seconds: int = 300
    max_upload_mb: int = 50

    # Fila de tarefas
    run_worker_in_process: bool = True
    worker_poll_seconds: float = 2.0

    # Crossref: e-mail opcional para o "polite pool" (definido pela própria usuária)
    crossref_mailto: str = ""
    crossref_enabled: bool = True

    # IA (M3). A chave é lida pelo SDK da variável ANTHROPIC_API_KEY.
    ai_enabled: bool = True
    anthropic_api_key: str = ""
    ai_model: str = "claude-haiku-5-5"
    ai_auto_run: bool = True  # analisar automaticamente após a extração

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"


@lru_cache
def get_settings() -> Settings:
    return Settings()
