"""Regras e letras, só leitura (app.services.regras). Formato: RegrasLetras de
frontend/src/api/tipos.ts.

GET /api/v1/regras   qualquer membro lê. Cortes do padrão Agro MRO (o espaço ainda não grava
                     cortes próprios) e as contagens por letra da leitura atual. Leitura ainda em
                     cálculo: 200 com as contagens null, e o cálculo é agendado.

Salvar e restaurar cortes (PUT /regras/cortes, POST /regras/cortes/restaurar) ainda não existem.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from app.api.deps import Contexto, workspace_atual
from app.api.visao_geral import conteudo_ou_agendar
from app.models import Material
from app.services import regras as servico

router = APIRouter(prefix="/regras", tags=["regras"])

Membro = Annotated[Contexto, Depends(workspace_atual)]


def _total(sessionmaker, workspace_id: int) -> int:
    with sessionmaker() as db:
        total = db.scalar(select(func.count()).select_from(Material).where(Material.workspace_id == workspace_id))
        db.rollback()
    return total or 0


@router.get("")
async def ler(request: Request, contexto: Membro, tarefas: BackgroundTasks) -> Any:
    conteudo, _ = await conteudo_ou_agendar(request, contexto, tarefas, ("resumo",))
    total = 0 if conteudo is not None else await run_in_threadpool(
        _total, request.app.state.sessionmaker, contexto.workspace_id)
    return JSONResponse(content=servico.montar(conteudo, total), background=tarefas)
