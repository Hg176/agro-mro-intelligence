"""Casos de controle (app.services.casos_controle). Formato: CasosControle de frontend/src/api/tipos.ts.

GET    /api/v1/casos-controle             qualquer membro lê. Os 8 alertas, a ação de cada um e
                                          as contagens da leitura da Visão geral (null enquanto
                                          ela calcula; o cálculo é agendado).
PUT    /api/v1/casos-controle/{codigo}    editar_regras. {acao, observacao}.
DELETE /api/v1/casos-controle/{codigo}    editar_regras. Volta à ação padrão Agro MRO.

Erros: 404 alerta inexistente; 422 texto vazio ou longo demais; 403 sem permissão (papel leitura
ou plano somente leitura). A ação e a observação são só texto: não mudam o cálculo, então a
escrita não sobe a versão dos dados nem agenda recálculo. Tudo pelo espaço da sessão.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import Contexto, exigir, relogio, workspace_atual
from app.api.visao_geral import conteudo_ou_agendar
from app.db.base import get_db
from app.services import casos_controle as servico

router = APIRouter(prefix="/casos-controle", tags=["casos-controle"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Editor = Annotated[Contexto, Depends(exigir("editar_regras"))]
Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]


class AcaoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Folga sobre os limites do serviço (espaços nas pontas são tirados antes de contar).
    acao: str = Field(max_length=2000)
    observacao: str | None = Field(default=None, max_length=2000)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, servico.CasoNaoEncontrado):
        return HTTPException(404, {"code": "caso_nao_encontrado", "message": "Alerta não encontrado."})
    return HTTPException(422, {"code": "texto_invalido", "message": str(exc)})


def _ler(sessionmaker, ws: int, resumo: dict[str, Any] | None) -> dict[str, Any]:
    with sessionmaker() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        try:
            return servico.ler(db, ws, resumo)
        finally:
            db.rollback()


async def _resposta(request: Request, contexto: Contexto, tarefas: BackgroundTasks) -> JSONResponse:
    conteudo, _ = await conteudo_ou_agendar(request, contexto, tarefas, ("resumo",))
    resumo = conteudo["resumo"] if conteudo is not None else None
    corpo = await run_in_threadpool(_ler, request.app.state.sessionmaker, contexto.workspace_id, resumo)
    return JSONResponse(content=corpo, background=tarefas)


@router.get("")
async def ler(request: Request, contexto: Membro, tarefas: BackgroundTasks) -> Any:
    return await _resposta(request, contexto, tarefas)


def _escrever(db: Session, escrita) -> None:
    try:
        escrita()
        db.commit()
    except (servico.CasoNaoEncontrado, servico.TextoInvalido) as exc:
        db.rollback()
        raise _http(exc) from None


@router.put("/{codigo}")
async def salvar(codigo: str, corpo: AcaoIn, request: Request, contexto: Editor, db: Banco, agora: Agora,
                 tarefas: BackgroundTasks) -> Any:
    await run_in_threadpool(_escrever, db, lambda: servico.salvar(
        db, contexto.workspace_id, contexto.user_id, codigo, corpo.acao, corpo.observacao, agora=agora))
    return await _resposta(request, contexto, tarefas)


@router.delete("/{codigo}")
async def restaurar(codigo: str, request: Request, contexto: Editor, db: Banco, tarefas: BackgroundTasks) -> Any:
    await run_in_threadpool(_escrever, db, lambda: servico.restaurar(db, contexto.workspace_id, codigo))
    return await _resposta(request, contexto, tarefas)
