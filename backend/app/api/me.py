"""GET /api/v1/me: a sessão para o front (formato de frontend/src/api/tipos.ts → Sessao).

- usuario: nome, e-mail, iniciais;
- espaco: nome; locais (Locais distintos das posições); periodo e atualizacao a partir dos
  movimentos (null quando não há movimento);
- plano: estado (workspaces.plan_state), itens_usados (posições do espaço); itens_limite,
  fracao_uso e renova_em = null por enquanto (limite e cobrança são outro passo; null é "não
  declarado", não zero);
- permissoes (papel ∩ plano, só no backend), papel e tem_outros_espacos.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Contexto, relogio, workspace_atual
from app.db.base import get_db
from app.models import Material, Movement, Workspace, WorkspaceMember

router = APIRouter(tags=["sessão"])


def iniciais(nome: str) -> str:
    partes = [p for p in nome.split() if p]
    if not partes:
        return "?"
    letras = partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")
    return letras.upper()


@router.get("/me")
def me(
    request: Request,
    contexto: Annotated[Contexto, Depends(workspace_atual)],
    db: Annotated[Session, Depends(get_db)],
    agora: Annotated[datetime, Depends(relogio)],
) -> dict:
    ws = contexto.workspace_id
    try:
        nome_espaco = db.scalar(select(Workspace.name).where(Workspace.id == ws))
        posicoes, locais = db.execute(
            select(func.count(Material.id), func.count(func.distinct(Material.location)))
            .where(Material.workspace_id == ws)
        ).one()
        inicio, fim, ultima = db.execute(
            select(func.min(Movement.occurred_on), func.max(Movement.occurred_on), func.max(Movement.created_at))
            .where(Movement.workspace_id == ws)
        ).one()
        outros = db.scalar(select(func.count()).select_from(WorkspaceMember)
                           .where(WorkspaceMember.user_id == contexto.user_id)) or 0
    finally:
        db.rollback()

    fuso = ZoneInfo(request.app.state.settings.APP_DISPLAY_TIMEZONE)
    atualizacao = None
    if ultima is not None:
        ha_dias = (agora.astimezone(fuso).date() - ultima.astimezone(fuso).date()).days
        atualizacao = {"em": ultima.isoformat(), "ha_dias": max(0, ha_dias)}
    s = contexto.sessao
    return {
        "usuario": {"nome": s.nome, "email": s.email, "iniciais": iniciais(s.nome)},
        "espaco": {
            "nome": nome_espaco,
            "locais": locais,
            "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()} if inicio is not None else None,
            "atualizacao": atualizacao,
        },
        "plano": {"estado": contexto.plan_state, "itens_usados": posicoes, "itens_limite": None,
                  "fracao_uso": None, "renova_em": None},
        "permissoes": contexto.permissoes,
        "papel": contexto.papel,
        "tem_outros_espacos": outros > 1,
    }
