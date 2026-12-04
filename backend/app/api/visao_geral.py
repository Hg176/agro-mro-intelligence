"""Visão geral do espaço (app.services.visao_geral). Formato: VisaoGeral de frontend/src/api/tipos.ts.

GET /api/v1/visao-geral         qualquer membro lê. Espaço vazio: 200 com tudo indisponível e o
                                motivo "Nenhum dado importado ainda".
GET /api/v1/visao-geral/excel   permissão exportar_excel (a demonstração não exporta): .xlsx com
                                as abas "Posições" e "Leitura". Texto que começa com = + - @ vai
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

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool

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
_PERIGOSOS = ("=", "+", "-", "@")


@router.get("")
async def ler(request: Request, contexto: Membro) -> dict[str, Any]:
    conteudo = await run_in_threadpool(servico.obter, request.app.state.sessionmaker, contexto.workspace_id)
    return conteudo["visao"]


def texto_seguro(valor: Any) -> Any:
    """Texto que começa com = + - @ vira texto com apóstrofo (nunca fórmula no Excel)."""
    if isinstance(valor, str) and valor.startswith(_PERIGOSOS):
        return "'" + valor
    return valor


def _celula(valor: Any, tipo: str) -> Any:
    if valor is None:
        return None
    if tipo == "numero":
        return Decimal(str(valor))
    return texto_seguro(str(valor))


def planilha(conteudo: dict[str, Any], fuso: str) -> tuple[bytes, str]:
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
    return saida.getvalue(), f"visao-geral-{calculado.strftime('%Y-%m-%d')}.xlsx"


def _br(iso: str) -> str:
    ano, mes, dia = iso.split("-")
    return f"{dia}/{mes}/{ano}"


@router.get("/excel")
async def excel(request: Request, contexto: Exporta) -> Response:
    conteudo = await run_in_threadpool(servico.obter, request.app.state.sessionmaker, contexto.workspace_id)
    dados, nome = await run_in_threadpool(planilha, conteudo, request.app.state.settings.APP_DISPLAY_TIMEZONE)
    return Response(
        content=dados,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome}"', "X-Content-Type-Options": "nosniff"},
    )
