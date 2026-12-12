"""Nível de serviço (app.services.nivel_servico). Formato: MatrizNivelServico de frontend/src/api/tipos.ts.

GET    /api/v1/nivel-servico                  qualquer membro. Os 75 casos, a origem e a frase.
                                              posicoes_por_linha vem da leitura da Visão geral
                                              ({} enquanto ela calcula; o cálculo é agendado).
GET    /api/v1/nivel-servico/impacto?caso=&meta=   qualquer membro. Fator z atual × novo.
PUT    /api/v1/nivel-servico/casos/{caso}     editar_regras. {meta_percentual, versao}.
DELETE /api/v1/nivel-servico/casos/{caso}?versao=  editar_regras. O caso fica NC.
GET    /api/v1/nivel-servico/adocao-v3        qualquer membro. Prévia da adoção.
POST   /api/v1/nivel-servico/adocao-v3        editar_regras. {versao}. Os 75 valores V3.

Erros: 404 caso inexistente; 422 meta fora do domínio; 409 versão da matriz mudou; 403 sem
permissão (papel leitura ou plano somente leitura). Toda escrita sobe a versão dos dados do
espaço e agenda o recálculo da Visão geral.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import Contexto, exigir, relogio, workspace_atual
from app.api.visao_geral import conteudo_ou_agendar
from app.db.base import get_db
from app.services import nivel_servico as servico
from app.services import visao_geral

router = APIRouter(prefix="/nivel-servico", tags=["nivel-servico"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Editor = Annotated[Contexto, Depends(exigir("editar_regras"))]
Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]

MSG_VERSAO = "A matriz mudou em outra tela. Atualize a página e confira antes de salvar."


class MetaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    meta_percentual: str = Field(max_length=10)
    versao: int


class VersaoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    versao: int


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, servico.CasoNaoEncontrado):
        return HTTPException(404, {"code": "caso_nao_encontrado", "message": "Caso não encontrado."})
    if isinstance(exc, servico.MetaInvalida):
        return HTTPException(422, {"code": "meta_invalida", "message": str(exc)})
    return HTTPException(409, {"code": "versao_mudou", "message": MSG_VERSAO})


def _ler(sessionmaker, ws: int, posicoes: list[dict[str, Any]] | None) -> dict[str, Any]:
    with sessionmaker() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        try:
            return servico.ler(db, ws, posicoes)
        finally:
            db.rollback()


@router.get("")
async def ler(request: Request, contexto: Membro, tarefas: BackgroundTasks) -> Any:
    conteudo, _ = await conteudo_ou_agendar(request, contexto, tarefas)
    posicoes = conteudo["posicoes"] if conteudo is not None else None
    corpo = await run_in_threadpool(_ler, request.app.state.sessionmaker, contexto.workspace_id, posicoes)
    return JSONResponse(content=corpo, background=tarefas)


@router.get("/impacto")
def impacto(contexto: Membro, db: Banco, caso: Annotated[str, Query(max_length=3)],
            meta: Annotated[str, Query(max_length=10)]) -> dict[str, Any]:
    db.execute(text("SET TRANSACTION READ ONLY"))
    try:
        return servico.impacto(db, contexto.workspace_id, caso, meta)
    except (servico.CasoNaoEncontrado, servico.MetaInvalida) as exc:
        raise _http(exc) from None
    finally:
        db.rollback()


@router.get("/adocao-v3")
def previa_adocao(contexto: Membro, db: Banco) -> dict[str, Any]:
    db.execute(text("SET TRANSACTION READ ONLY"))
    try:
        return servico.previa_adocao(db, contexto.workspace_id)
    finally:
        db.rollback()


def _escrever(request: Request, contexto: Contexto, db: Session, tarefas: BackgroundTasks, escrita) -> dict:
    try:
        escrita()
        db.commit()
    except (servico.CasoNaoEncontrado, servico.MetaInvalida, servico.VersaoMudou) as exc:
        db.rollback()
        raise _http(exc) from None
    tarefas.add_task(visao_geral.pre_calcular, request.app.state.sessionmaker, contexto.workspace_id)
    try:
        return servico.ler(db, contexto.workspace_id, None)
    finally:
        db.rollback()


@router.put("/casos/{caso}")
def salvar(caso: str, corpo: MetaIn, request: Request, contexto: Editor, db: Banco, agora: Agora,
           tarefas: BackgroundTasks) -> dict[str, Any]:
    return _escrever(request, contexto, db, tarefas, lambda: servico.salvar(
        db, contexto.workspace_id, contexto.user_id, caso, corpo.meta_percentual, corpo.versao, agora=agora))


@router.delete("/casos/{caso}")
def remover(caso: str, request: Request, contexto: Editor, db: Banco, agora: Agora, tarefas: BackgroundTasks,
            versao: Annotated[int, Query()]) -> dict[str, Any]:
    return _escrever(request, contexto, db, tarefas, lambda: servico.remover(
        db, contexto.workspace_id, contexto.user_id, caso, versao, agora=agora))


@router.post("/adocao-v3")
def adotar(corpo: VersaoIn, request: Request, contexto: Editor, db: Banco, agora: Agora,
           tarefas: BackgroundTasks) -> dict[str, Any]:
    return _escrever(request, contexto, db, tarefas, lambda: servico.adotar_v3(
        db, contexto.workspace_id, contexto.user_id, corpo.versao, agora=agora))
