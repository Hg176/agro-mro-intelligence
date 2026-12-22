"""Saúde dos dados (app.services.saude_dados). Formato: SaudeDados de frontend/src/api/tipos.ts.

GET /api/v1/saude-dados                     qualquer membro lê. 200 com a nota geral e as
                                            pendências agrupadas por causa, da leitura da versão
                                            atual dos dados; 202 (mesmo corpo da Visão geral)
                                            enquanto a leitura é calculada.
GET /api/v1/saude-dados/planilha/{causa}    permissão ``importar`` (é para corrigir e importar de
                                            novo). .xlsx no formato da importação de Dados Mestres
                                            com as posições daquela causa, os valores atuais e as
                                            células a preencher em amarelo. Causa sem planilha
                                            (informativa ou conserto fora do MD): 404. Ainda
                                            calculando: 409 visao_calculando.

A planilha traz a linha INTEIRA do MD: na importação, campo ausente grava vazio (a carga do MD é
a declaração nova da posição), então devolver só a coluna que falta apagaria o resto.
XYZ e Comprabilidade que vieram do padrão Agro MRO vão vazios (reimportados, continuam padrão).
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
from sqlalchemy import select

from app.api.deps import Contexto, exigir, workspace_atual
from app.api.visao_geral import conteudo_ou_aviso, texto_seguro
from app.services.visao_geral import percent
from app.importacao.campos import campos
from app.models import Material, MaterialMasterData, PlanningParameter
from app.services import saude_dados as servico

router = APIRouter(prefix="/saude-dados", tags=["saúde dos dados"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Importa = Annotated[Contexto, Depends(exigir("importar"))]

PARTES = ("saude", "calculado_em")
REFERENCIA = {"before_first_day": "antes", "after_first_day": "depois"}
NOME_ARQUIVO = {
    "sem_dados_mestres": "sem-dados-mestres", "periodo_invalido": "periodo", "sem_preco": "sem-preco",
    "sem_movimento": "sem-movimento", "sem_saldo_final": "sem-saldo-final", "sem_unidade": "sem-unidade",
    "sem_lead_time": "sem-lead-time", "historico_curto": "historico-curto",
}


def resposta(conteudo: dict[str, Any]) -> dict[str, Any]:
    saude = conteudo["saude"]
    return {
        "posicoes": saude["posicoes"],
        "completas": saude["completas"],
        # Texto decimal exato (a tela formata); null sem posições.
        "percentual_completas": percent(saude["completas"], saude["posicoes"]),
        "travadas_abc": saude["travadas_abc"],
        "calculado_em": conteudo["calculado_em"],
        "pendencias": [{**{k: v for k, v in p.items() if k != "material_ids"},
                        "planilha": p["causa"] in servico.CAMPOS_DA_CAUSA} for p in saude["pendencias"]],
    }


@router.get("", responses={202: {"description": "leitura sendo calculada"}})
async def ler(request: Request, contexto: Membro, tarefas: BackgroundTasks) -> Any:
    conteudo, aviso = await conteudo_ou_aviso(request, contexto, tarefas, PARTES)
    if conteudo is None:
        return JSONResponse(status_code=202, content=aviso, background=tarefas)
    return JSONResponse(content=resposta(conteudo), background=tarefas)


def _valor(campo_id: str, material: Material, md: MaterialMasterData | None,
           param: PlanningParameter | None) -> Any:
    if campo_id in ("code", "location", "short_description", "unit"):
        return getattr(material, campo_id)
    if campo_id in ("lead_time_std_dev", "review_period_days"):
        return getattr(param, campo_id, None)  # vivem no parâmetro (vazio = padrão do cálculo)
    if md is None:
        return None
    if campo_id == "opening_balance_timing":
        return REFERENCIA.get(md.opening_balance_timing or "", md.opening_balance_timing)
    if campo_id == "xyz_criticality":
        return md.xyz_criticality if md.xyz_source != "agro_mro_default" else None
    if campo_id == "purchasability":
        return md.purchasability if md.purchasability_source != "agro_mro_default" else None
    if campo_id == "lead_time_days":
        return md.lead_time_days if md.lead_time_days is not None else getattr(param, "lead_time_days", None)
    return getattr(md, campo_id, None)


def planilha(db, workspace_id: int, causa: str, ids: list[int], calculado_em: str, fuso: str) -> tuple[bytes, str]:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    materiais = {m.id: m for m in db.scalars(select(Material).where(
        Material.workspace_id == workspace_id, Material.id.in_(ids)))} if ids else {}
    mds = {r.material_id: r for r in db.scalars(select(MaterialMasterData).where(
        MaterialMasterData.workspace_id == workspace_id, MaterialMasterData.material_id.in_(ids)))} if ids else {}
    params = {r.material_id: r for r in db.scalars(select(PlanningParameter).where(
        PlanningParameter.workspace_id == workspace_id, PlanningParameter.material_id.in_(ids)))} if ids else {}

    lista = campos("master_data")
    marcar = set(servico.CAMPOS_DA_CAUSA[causa])
    amarelo = PatternFill("solid", start_color="FFF2CC", end_color="FFF2CC")
    livro = Workbook()
    aba = livro.active
    aba.title = "Dados Mestres"
    aba.append([c.nome for c in lista] + ["O que falta"])
    for celula in aba[1]:
        celula.font = Font(bold=True)
    for indice, c in enumerate(lista):
        if c.id in marcar:
            aba.cell(row=1, column=indice + 1).fill = amarelo
    linha = 2
    for material_id in ids:
        m = materiais.get(material_id)
        if m is None:  # apagada depois do cálculo
            continue
        for indice, c in enumerate(lista, start=1):
            valor = _valor(c.id, m, mds.get(m.id), params.get(m.id))
            celula = aba.cell(row=linha, column=indice)
            if isinstance(valor, str):
                celula.value = texto_seguro(valor)
                celula.number_format = "@"  # código e local continuam texto (zeros à esquerda)
            elif isinstance(valor, Decimal):
                celula.value = valor
            elif valor is not None:
                celula.value = valor
                if c.formato.startswith("Data"):
                    celula.number_format = "DD/MM/YYYY"
            elif c.id in ("code", "location"):
                celula.number_format = "@"
            if c.id in marcar:
                celula.fill = amarelo
        aba.cell(row=linha, column=len(lista) + 1, value=servico.O_QUE_FALTA[causa])
        linha += 1

    calculado = datetime.fromisoformat(calculado_em.replace("Z", "+00:00")).astimezone(ZoneInfo(fuso))
    ajuda = livro.create_sheet("Como usar")
    for texto in (
        "1. Preencha as células em amarelo na aba Dados Mestres (as outras já vêm com o que está no sistema).",
        "2. Não apague colunas nem linhas preenchidas: na importação, campo vazio fica vazio no sistema.",
        "3. Em Importar dados, escolha Dados Mestres e envie esta planilha. A coluna \"O que falta\" é ignorada.",
        f"Leitura de {calculado.strftime('%d/%m/%Y %H:%M')} ({fuso}).",
    ):
        ajuda.append([texto])
    for aba_ in (aba,):
        for coluna in aba_.columns:
            aba_.column_dimensions[coluna[0].column_letter].width = min(
                60, max(12, *(len(str(c.value or "")) + 2 for c in coluna[:200])))
    ajuda.column_dimensions["A"].width = 110
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue(), f"corrigir-{NOME_ARQUIVO[causa]}-{calculado.strftime('%Y-%m-%d')}.xlsx"


def _gerar(sessionmaker, workspace_id: int, causa: str, ids: list[int], calculado_em: str, fuso: str):
    with sessionmaker() as db:
        try:
            return planilha(db, workspace_id, causa, ids, calculado_em, fuso)
        finally:
            db.rollback()


@router.get("/planilha/{causa}")
async def baixar(causa: str, request: Request, contexto: Importa, tarefas: BackgroundTasks) -> Response:
    if causa not in servico.CAMPOS_DA_CAUSA:
        return JSONResponse(status_code=404, content={"detail": {
            "code": "sem_planilha", "message": "Esta pendência não tem planilha de correção."}})
    conteudo, aviso = await conteudo_ou_aviso(request, contexto, tarefas, PARTES)
    if conteudo is None:
        return JSONResponse(status_code=409, content={"detail": {"code": "visao_calculando",
                                                                 "message": aviso["message"]}},
                            background=tarefas)
    pendencia = next((p for p in conteudo["saude"]["pendencias"] if p["causa"] == causa), None)
    ids = pendencia["material_ids"] if pendencia else []
    dados, nome = await run_in_threadpool(_gerar, request.app.state.sessionmaker, contexto.workspace_id, causa, ids,
                                          conteudo["calculado_em"], request.app.state.settings.APP_DISPLAY_TIMEZONE)
    return Response(
        content=dados,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome}"', "X-Content-Type-Options": "nosniff"},
    )
