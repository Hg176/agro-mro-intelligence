"""Uso do armazenamento do espaço da sessão (cota de fotos + planilhas, app/services/cota.py).

GET /api/v1/armazenamento → {usado_bytes, limite_bytes, percentual, estado, usado_texto,
limite_texto}. estado: "ok" (< 80%), "aviso" (80% a 99%) ou "cheio" (100%). Qualquer membro lê.
O espaço vem só da sessão: não há id na rota, então não há como pedir o de outro espaço.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import Contexto, workspace_atual
from app.db.base import get_db
from app.services import cota

router = APIRouter(tags=["armazenamento"])


@router.get("/armazenamento")
def uso(request: Request, contexto: Annotated[Contexto, Depends(workspace_atual)],
        db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    try:
        limite = cota.limite_bytes(request.app.state.settings, contexto.plan_state)
        return cota.resumo(db, contexto.workspace_id, limite)
    finally:
        db.rollback()
