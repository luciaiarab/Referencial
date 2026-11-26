"""Armazenamento de PDFs atrás de uma interface.

- SupabaseStorage: bucket PRIVADO; o navegador envia via URL de upload assinada e lê via URL assinada
  de curta duração. A chave service_role fica só no servidor.
- LocalStorage: desenvolvimento/testes; mesmas garantias via rotas /api/storage/local/* que exigem
  sessão + token HMAC com validade.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx

from .config import get_settings


@dataclass
class UploadTarget:
    url: str
    method: str
    headers: dict[str, str]


class StorageBackend(Protocol):
    def create_upload(self, key: str, content_type: str) -> UploadTarget: ...
    def signed_download_url(self, key: str, seconds: int) -> str: ...
    def read(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


# ---------- tokens HMAC (backend local) ----------

def sign_token(payload: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = hmac.new(get_settings().secret_key.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def verify_token(token: str, action: str) -> dict | None:
    try:
        body, sig = token.rsplit(".", 1)
    except ValueError:
        return None
    expected = hmac.new(get_settings().secret_key.encode(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        return None
    if payload.get("act") != action or payload.get("exp", 0) < time.time():
        return None
    return payload


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("chave inválida")
        return p

    def create_upload(self, key: str, content_type: str) -> UploadTarget:
        tok = sign_token({"act": "put", "key": key, "exp": int(time.time()) + 3600})
        return UploadTarget(url=f"/api/storage/local/{tok}", method="PUT", headers={"Content-Type": content_type})

    def signed_download_url(self, key: str, seconds: int) -> str:
        tok = sign_token({"act": "get", "key": key, "exp": int(time.time()) + seconds})
        return f"/api/storage/local/{tok}"

    def write(self, key: str, data: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class SupabaseStorage:
    def __init__(self, url: str, service_key: str, bucket: str):
        if not url or not service_key:
            raise RuntimeError("SUPABASE_URL e SUPABASE_SERVICE_KEY são obrigatórias com STORAGE_BACKEND=supabase")
        self.base = url.rstrip("/") + "/storage/v1"
        self.bucket = bucket
        self.headers = {"Authorization": f"Bearer {service_key}", "apikey": service_key}

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=60.0, headers=self.headers)

    def _obj(self, key: str) -> str:
        return f"{self.bucket}/{quote(key)}"

    def create_upload(self, key: str, content_type: str) -> UploadTarget:
        with self._client() as c:
            r = c.post(f"{self.base}/object/upload/sign/{self._obj(key)}")
            r.raise_for_status()
            rel = r.json()["url"]  # "/object/upload/sign/<bucket>/<key>?token=..."
        return UploadTarget(url=f"{self.base}{rel}", method="PUT", headers={"Content-Type": content_type})

    def signed_download_url(self, key: str, seconds: int) -> str:
        with self._client() as c:
            r = c.post(f"{self.base}/object/sign/{self._obj(key)}", json={"expiresIn": seconds})
            r.raise_for_status()
            rel = r.json()["signedURL"]
        return f"{self.base}{rel if rel.startswith('/') else '/' + rel}"

    def read(self, key: str) -> bytes:
        with self._client() as c:
            r = c.get(f"{self.base}/object/authenticated/{self._obj(key)}")
            if r.status_code == 404 or r.status_code == 400:
                raise FileNotFoundError(key)
            r.raise_for_status()
            return r.content

    def delete(self, key: str) -> None:
        with self._client() as c:
            c.request("DELETE", f"{self.base}/object/{self.bucket}", json={"prefixes": [key]})


_storage: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _storage
    if _storage is None:
        s = get_settings()
        if s.storage_backend == "supabase":
            _storage = SupabaseStorage(s.supabase_url, s.supabase_service_key, s.supabase_bucket)
        else:
            _storage = LocalStorage(s.local_storage_dir)
    return _storage


def reset_storage() -> None:
    global _storage
    _storage = None
