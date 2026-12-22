"""GET /api/v1/plano: dados da tela Seu plano (formato de frontend/src/api/tipos.ts → ResumoPlano).

Lê só o espaço da sessão. Sem cobrança nesta etapa: nada de assinatura, faturas ou pagamento
(isso entra com o gateway). O estado vem de workspaces.plan_state, nunca do front.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Contexto, workspace_atual
from app.db.base import get_db
from app.models import Material, MaterialMasterData
from app.services.plano import resumo_do_plano

router = APIRouter(tags=["plano"])


@router.get("/plano")
def plano(
    contexto: Annotated[Contexto, Depends(workspace_atual)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    ws = contexto.workspace_id
    try:
        posicoes = db.scalar(select(func.count()).select_from(Material).where(Material.workspace_id == ws)) or 0
        com_md = db.scalar(select(func.count()).select_from(MaterialMasterData)
                           .where(MaterialMasterData.workspace_id == ws)) or 0
    finally:
        db.rollback()
    return resumo_do_plano(contexto.plan_state, posicoes, com_md)
