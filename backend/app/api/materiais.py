"""Materiais e busca global (app.services.materiais). Formatos: PaginaMateriais e ResultadoBusca de
frontend/src/api/tipos.ts.

GET /api/v1/materiais?q=&filtro=&abc=&pqr=&sinal=&pagina=   qualquer membro lê. 100 por página.
    Leitura da Visão geral ainda em cálculo: 200 com o catálogo do banco e metricas
    indisponível (RB-LEI-04), e o cálculo é agendado.
GET /api/v1/materiais/excel?q=&filtro=&abc=&pqr=&sinal=     permissão exportar_excel. Conjunto
    filtrado inteiro. Ainda calculando: 409 visao_calculando.
GET /api/v1/busca?q=                                       qualquer membro lê. Até 6 posições; sem
    texto, os 3 atalhos com contagem.

Valor fora da lista (filtro, abc, pqr, sinal) é ignorado, como na tela. Tudo pelo espaço da
sessão: nenhum material de outro espaço aparece.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.api.deps import Contexto, exigir, workspace_atual
from app.api.visao_geral import conteudo_ou_agendar, planilha
from app.services import materiais as servico
from app.services.visao_geral import SINAIS

router = APIRouter(tags=["materiais"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Exporta = Annotated[Contexto, Depends(exigir("exportar_excel"))]
SINAIS_VALIDOS = {codigo for codigo, _, _ in SINAIS}


def _um_de(valor: str | None, opcoes) -> str | None:
    return valor if valor in opcoes else None


def _consulta(q: str, filtro: str | None, abc: str | None, pqr: str | None, sinal: str | None) -> dict[str, Any]:
    return {"q": q[:200], "filtro": _um_de(filtro, servico.FILTROS), "abc": _um_de(abc, servico.ABC),
            "pqr": _um_de(pqr, servico.PQR), "sinal": _um_de(sinal, SINAIS_VALIDOS)}


Texto = Annotated[str, Query()]
Opcional = Annotated[str | None, Query()]


@router.get("/materiais")
async def listar(request: Request, contexto: Membro, tarefas: BackgroundTasks, q: Texto = "",
                 filtro: Opcional = None, abc: Opcional = None, pqr: Opcional = None, sinal: Opcional = None,
                 pagina: Annotated[int, Query(ge=1, le=100_000)] = 1) -> Any:
    conteudo, _ = await conteudo_ou_agendar(request, contexto, tarefas, ("posicoes",))
    resposta = await run_in_threadpool(
        servico.pagina, request.app.state.sessionmaker, contexto.workspace_id, conteudo,
        numero_pagina=pagina, **_consulta(q, filtro, abc, pqr, sinal))
    return JSONResponse(content=resposta, background=tarefas)


@router.get("/materiais/excel")
async def excel(request: Request, contexto: Exporta, tarefas: BackgroundTasks, q: Texto = "",
                filtro: Opcional = None, abc: Opcional = None, pqr: Opcional = None,
                sinal: Opcional = None) -> Response:
    conteudo, mensagem = await conteudo_ou_agendar(request, contexto, tarefas,
                                                   ("visao", "linhas", "posicoes", "calculado_em"))
    if conteudo is None:
        return JSONResponse(status_code=409, content={"detail": {"code": "visao_calculando", "message": mensagem}},
                            background=tarefas)
    filtrado = dict(conteudo, linhas=servico.linhas_excel(conteudo, **_consulta(q, filtro, abc, pqr, sinal)))
    dados, nome = await run_in_threadpool(planilha, filtrado, request.app.state.settings.APP_DISPLAY_TIMEZONE,
                                          "materiais")
    return Response(
        content=dados,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome}"', "X-Content-Type-Options": "nosniff"},
    )


def _registros_busca(sessionmaker, workspace_id: int, conteudo: dict[str, Any] | None) -> list[dict[str, Any]]:
    if conteudo is not None:
        return conteudo["posicoes"]
    with sessionmaker() as db:
        registros = servico.registros_sem_metricas(db, workspace_id)
        db.rollback()
    return registros


@router.get("/busca")
async def busca(request: Request, contexto: Membro, tarefas: BackgroundTasks, q: Texto = "") -> Any:
    conteudo, _ = await conteudo_ou_agendar(request, contexto, tarefas, ("posicoes",))
    registros = await run_in_threadpool(_registros_busca, request.app.state.sessionmaker,
                                        contexto.workspace_id, conteudo)
    return JSONResponse(content=servico.buscar(registros, q[:200], conteudo is not None), background=tarefas)

