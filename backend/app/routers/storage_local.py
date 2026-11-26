"""Rotas do armazenamento local (somente desenvolvimento). Exigem sessão E token assinado."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from ..config import get_settings
from ..storage import LocalStorage, get_storage, verify_token

router = APIRouter(prefix="/api/storage/local", tags=["storage"])


def _local() -> LocalStorage:
    st = get_storage()
    if not isinstance(st, LocalStorage):
        raise HTTPException(404, "Não encontrado.")
    return st


@router.put("/{token}")
async def put_object(token: str, request: Request):
    payload = verify_token(token, "put")
    if not payload:
        raise HTTPException(403, "Link de envio inválido ou expirado.")
    data = await request.body()
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "Arquivo maior que o limite permitido.")
    _local().write(payload["key"], data)
    return {"ok": True}


@router.get("/{token}")
def get_object(token: str):
    payload = verify_token(token, "get")
    if not payload:
        raise HTTPException(403, "Link de leitura inválido ou expirado.")
    try:
        data = _local().read(payload["key"])
    except FileNotFoundError:
        raise HTTPException(404, "Arquivo não encontrado.") from None
    return Response(data, media_type="application/pdf", headers={"Cache-Control": "private, no-store"})
