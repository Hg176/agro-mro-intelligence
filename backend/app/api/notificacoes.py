"""Sino de notificações (app.services.notificacoes). Formato: Notificacoes de frontend/src/api/tipos.ts.

GET  /api/v1/notificacoes                   os últimos avisos da pessoa neste espaço + novidades do
                                            Agro MRO, e quantos não foram lidos.
POST /api/v1/notificacoes/{id}/lida         marca um ("a12" aviso, "n3" novidade).
POST /api/v1/notificacoes/lidas             marca todos.
GET  /api/v1/notificacoes/preferencias      quais alertas de Casos de controle avisam no sino.
PUT  /api/v1/notificacoes/preferencias      {"casos": {"AM-EST-001": false, ...}} (só os enviados mudam).

Tudo é da pessoa da sessão, no espaço da sessão: aviso de outra pessoa ou de outro espaço
responde 404. Qualquer papel e qualquer plano (inclusive somente leitura e bloqueado) usa o sino:
ler e marcar como lido não muda dado do espaço.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import Contexto, relogio, workspace_atual
from app.db.base import get_db
from app.services import notificacoes as servico

router = APIRouter(prefix="/notificacoes", tags=["notificacoes"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]


class PreferenciasIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    casos: dict[str, bool] = Field(max_length=20)


def _traduzir[T](acao: Callable[[], T]) -> T:
    try:
        return acao()
    except servico.NaoEncontrada:
        raise HTTPException(404, {"code": "notificacao_nao_encontrada",
                                  "message": "Notificação não encontrada."}) from None


@router.get("")
def ler(contexto: Membro, db: Banco, agora: Agora) -> dict[str, Any]:
    try:
        return servico.ler(db, contexto.workspace_id, contexto.user_id, agora=agora)
    finally:
        db.rollback()


@router.post("/lidas")
def marcar_todas(contexto: Membro, db: Banco, agora: Agora) -> dict[str, Any]:
    servico.marcar_todas(db, contexto.workspace_id, contexto.user_id, agora=agora)
    db.commit()
    return servico.ler(db, contexto.workspace_id, contexto.user_id, agora=agora)


@router.post("/{ident}/lida")
def marcar(ident: str, contexto: Membro, db: Banco, agora: Agora) -> dict[str, Any]:
    _traduzir(lambda: servico.marcar_lida(db, contexto.workspace_id, contexto.user_id, ident, agora=agora))
    db.commit()
    return servico.ler(db, contexto.workspace_id, contexto.user_id, agora=agora)


@router.get("/preferencias")
def preferencias(contexto: Membro, db: Banco) -> dict[str, Any]:
    try:
        return servico.preferencias(db, contexto.workspace_id, contexto.user_id)
    finally:
        db.rollback()


@router.put("/preferencias")
def salvar_preferencias(corpo: PreferenciasIn, contexto: Membro, db: Banco) -> dict[str, Any]:
    _traduzir(lambda: servico.salvar_preferencias(db, contexto.workspace_id, contexto.user_id, corpo.casos))
    db.commit()
    return servico.preferencias(db, contexto.workspace_id, contexto.user_id)
