"""Visão geral do espaço (app.services.visao_geral). Formato: VisaoGeral de frontend/src/api/tipos.ts.

GET /api/v1/visao-geral         qualquer membro lê. 200 VisaoGeral quando a leitura da versão atual
                                dos dados está pronta; 202 {"estado": "calculando", "message",
                                "etapa", "a_frente", "estimativa_s", "decorrido_s"} enquanto é
                                calculada em segundo plano (a tela consulta de novo e mostra o
                                progresso).
                                Espaço vazio: 200 na hora, com tudo indisponível ("Nenhum dado
                                importado ainda").
GET /api/v1/visao-geral/excel   permissão exportar_excel (a demonstração não exporta): .xlsx com
                                as abas "Posições" e "Leitura". Ainda calculando: 409
                                visao_calculando. Texto que começa com = + - @ vai
                                com apóstrofo (proteção contra fórmula).

A leitura é do cache por versão dos dados; quando não há, é calculada (leitura só leitura) e
gravada. Não grava nada fora do cache.
"""

from __future__ import annotations

import io
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.api.deps import Contexto, exigir, workspace_atual
from app.services import visao_geral as servico

router = APIRouter(prefix="/visao-geral", tags=["visão geral"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Exporta = Annotated[Contexto, Depends(exigir("exportar_excel"))]

SITUACOES = {"ruptura": "Saldo negativo", "abaixo_pp": "Abaixo do PP", "acima_maximo": "Acima do máximo",
             "saudavel": "Dentro dos limites", "sem_calculo": "Sem cálculo", "parado": "Parado"}
COLUNAS = (("Código", "code", "texto"), ("Local", "location", "texto"), ("Descrição", "short_description", "texto"),
           ("Unidade", "unit", "texto"), ("Saldo", "stock_quantity", "numero"), ("PP", "reorder_point", "numero"),
           ("EM", "maximum_stock", "numero"), ("Situação", "situacao", "texto"),
           ("Motivo", "motivo_situacao", "texto"), ("ABC", "abc", "texto"), ("PQR", "pqr", "texto"),
           ("XYZ", "xyz", "texto"), ("Comprabilidade", "comprabilidade", "numero"),
           ("Valor (R$)", "stock_value", "numero"))
# Início de célula que o Excel/LibreOffice pode tratar como fórmula (OWASP "CSV injection"):
# = + - @, tabulação e retorno de carro. Toda exportação com texto do usuário passa por
# texto_seguro (tests/test_exportacao_segura.py confere).
_PERIGOSOS = ("=", "+", "-", "@", "\t", "\r")


async def conteudo_ou_aviso(request: Request, contexto: Contexto, tarefas: BackgroundTasks,
                            partes: tuple[str, ...] | None = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """(conteúdo, aviso). Sem conteúdo, o aviso é o corpo do 202 (mensagem e progresso).
    ``partes``: só essas chaves do conteúdo em cache (servico.PARTES); None = tudo.

    Com CALCULO_NA_FILA, pede o recálculo à fila (o serviço "calculo" calcula); sem, agenda o
    cálculo em segundo plano neste processo."""
    sm = request.app.state.sessionmaker
    if request.app.state.settings.CALCULO_NA_FILA:
        conteudo, posicoes, sit = await run_in_threadpool(servico.ler_ou_enfileirar, sm, contexto.workspace_id, partes)
        return conteudo, servico.aviso_calculando(posicoes, sit, agora_=servico.agora())
    conteudo, agendar, posicoes = await run_in_threadpool(servico.ler_ou_agendar, sm, contexto.workspace_id, partes)
    if conteudo is None and agendar:
        tarefas.add_task(servico.pre_calcular, sm, contexto.workspace_id)
    return conteudo, servico.aviso_calculando(posicoes, None, agora_=servico.agora())


async def conteudo_ou_agendar(request: Request, contexto: Contexto, tarefas: BackgroundTasks,
                              partes: tuple[str, ...] | None = None) -> tuple[dict[str, Any] | None, str]:
    """(conteúdo, mensagem). Sem conteúdo: a mensagem "calculando" com a estimativa de tempo."""
    conteudo, aviso = await conteudo_ou_aviso(request, contexto, tarefas, partes)
    return conteudo, aviso["message"]


def agendar_recalculo(request: Request, tarefas: BackgroundTasks, workspace_id: int) -> None:
    """Depois de uma carga ou mudança de regra: pede a Visão geral da versão nova (a resposta não
    espera). Na fila, grava o pedido agora; senão, calcula em segundo plano depois de responder."""
    sm = request.app.state.sessionmaker
    if request.app.state.settings.CALCULO_NA_FILA:
        servico.enfileirar_versao_atual(sm, workspace_id)
    else:
        tarefas.add_task(servico.pre_calcular, sm, workspace_id)


@router.get("", responses={202: {"description": "leitura sendo calculada"}})
async def ler(request: Request, contexto: Membro, tarefas: BackgroundTasks) -> Any:
    conteudo, aviso = await conteudo_ou_aviso(request, contexto, tarefas, ("visao",))
    if conteudo is None:
        return JSONResponse(status_code=202, content=aviso, background=tarefas)
    return await run_in_threadpool(servico.com_pedidos, request.app.state.sessionmaker, contexto.workspace_id,
                                   conteudo["visao"])


def texto_seguro(valor: Any) -> Any:
    """Texto que começa com = + - @, tab ou CR vira texto com apóstrofo (nunca fórmula no Excel)."""
    if isinstance(valor, str) and valor.startswith(_PERIGOSOS):
        return "'" + valor
    return valor


def _celula(valor: Any, tipo: str) -> Any:
    if valor is None:
        return None
    if tipo == "numero":
        return Decimal(str(valor))
    return texto_seguro(str(valor))


def planilha(conteudo: dict[str, Any], fuso: str, prefixo: str = "visao-geral") -> tuple[bytes, str]:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    calculado = datetime.fromisoformat(conteudo["calculado_em"].replace("Z", "+00:00")).astimezone(ZoneInfo(fuso))
    livro = Workbook()
    aba = livro.active
    aba.title = "Posições"
    aba.append([nome for nome, _, _ in COLUNAS])
    for celula in aba[1]:
        celula.font = Font(bold=True)
    for linha in conteudo["linhas"]:
        valores = dict(linha, situacao=SITUACOES.get(linha["situacao"], linha["situacao"]))
        aba.append([_celula(valores.get(chave), tipo) for _, chave, tipo in COLUNAS])
    for indice, (_, _, tipo) in enumerate(COLUNAS, start=1):
        if tipo == "texto":
            for (celula,) in aba.iter_rows(min_row=2, min_col=indice, max_col=indice):
                celula.number_format = "@"  # código e local continuam texto (zeros à esquerda)
    periodo = conteudo["visao"]["memoria"]["periodo"]
    leitura = livro.create_sheet("Leitura")
    for rotulo, valor in (
        ("Leitura em", calculado.strftime("%d/%m/%Y %H:%M") + f" ({fuso})"),
        ("Período", "—" if periodo is None else
         f"{_br(periodo['inicio'])} a {_br(periodo['fim'])}"),
        ("Versão do cálculo", conteudo["visao"]["memoria"]["versao_calculo"]),
        ("Regras", conteudo["visao"]["memoria"]["regras"]),
        ("Posições", conteudo["visao"]["contexto"]["posicoes"]),
    ):
        leitura.append([rotulo, texto_seguro(valor)])
    for aba_ in (aba, leitura):
        for coluna in aba_.columns:
            aba_.column_dimensions[coluna[0].column_letter].width = min(
                60, max(10, *(len(str(c.value or "")) + 2 for c in coluna[:200])))
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue(), f"{prefixo}-{calculado.strftime('%Y-%m-%d')}.xlsx"


def _br(iso: str) -> str:
    ano, mes, dia = iso.split("-")
    return f"{dia}/{mes}/{ano}"


@router.get("/excel")
async def excel(request: Request, contexto: Exporta, tarefas: BackgroundTasks) -> Response:
    conteudo, mensagem = await conteudo_ou_agendar(request, contexto, tarefas, ("visao", "linhas", "calculado_em"))
    if conteudo is None:
        # Resposta (não exceção): só assim a tarefa agendada roda depois do 409.
        return JSONResponse(status_code=409, content={"detail": {"code": "visao_calculando", "message": mensagem}},
                            background=tarefas)
    dados, nome = await run_in_threadpool(planilha, conteudo, request.app.state.settings.APP_DISPLAY_TIMEZONE)
    return Response(
        content=dados,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome}"', "X-Content-Type-Options": "nosniff"},
    )
