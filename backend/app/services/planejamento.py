"""Planejamento, "Meu plano de estoque" (Planejamento de frontend/src/api/tipos.ts).

Ciclo de um caso (um por SKU + Local; CONTEXTO §10.3 e §10.7, D-17):

    todo ──simular──▶ ready (proposta completa) ou testing (ES, PP ou EM NC: rever)
    ready ──validar (justificativa ≥ 10)──▶ validated ──Excel de mudanças──▶ exported
    exported ──o cliente declara que aplicou no ERP──▶ applied

- Simular não aplica, validar não aplica, exportar não confirma aplicação: nada aqui muda
  planning_parameters nem o ERP. "Aplicado" é uma declaração do cliente.
- A simulação usa a MESMA análise da tela "Analisar material" (app.services.analise_material):
  "antes" = leitura atual da posição (perfil salvo, NS em uso), "depois" = perfil escolhido, com o
  NS simulado se houver. Nenhuma fórmula nova.
- Dados novos: a simulação guarda workspaces.data_version. Se a versão mudou (carga nova ou matriz
  de NS nova), o caso em teste/validado fica "stale": não valida nem exporta até simular de novo.
- Exportar emite um lote com TODOS os casos validados e atuais (tudo ou nada) e grava o lote, os
  eventos e o estado "exported" na mesma transação. Sem retry automático (o front avisa).
- Reabrir um caso aplicado (novo ciclo) e descartar ficam para depois.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Material, PlanningCase, PlanningEvent, PlanningExportBatch, Workspace
from app.services.analise_material import (
    CENARIOS,
    NOME_CENARIO,
    AnaliseIndisponivel,
    MaterialNaoEncontrado,
    carregar_populacao,
    montar_analise,
    numero,
)
from app.services.importacao import iso_utc
from app.services.leitura_posicoes import ler_posicao

FILTROS = ("active", "todo", "testing", "ready", "validated", "exported", "all")
FAMILIAS = ("safety_stock", "reorder_point", "maximum_stock")
VALIDADOS = ("validated", "exported", "applied")
EM_TESTE = ("testing", "ready", "validated")
LIMITE_SUGESTOES = 6
MIN_JUSTIFICATIVA = 10
MOTIVO_ABAIXO_PP = "Saldo abaixo do ponto de pedido."
MOTIVO_ANALISE = "Levado ao plano pela análise do material."
MOTIVO_STALE = ("Os dados ou as regras do espaço mudaram depois da simulação. "
                "Simule de novo antes de validar ou exportar.")


class CasoNaoEncontrado(Exception):
    pass


class Conflito(Exception):
    """409 com a mensagem para a pessoa."""


class Invalido(Exception):
    """422 com a mensagem para a pessoa."""


# --- leitura ------------------------------------------------------------------------------------

def _versao_dados(db: Session, ws: int, *, travar: bool = False) -> int:
    q = select(Workspace.data_version).where(Workspace.id == ws)
    return db.scalar(q.with_for_update() if travar else q) or 0


def _stale(caso: PlanningCase, versao: int) -> bool:
    return caso.status in EM_TESTE and caso.data_version is not None and caso.data_version != versao


def _exportavel(caso: PlanningCase, versao: int) -> bool:
    return caso.status == "validated" and not _stale(caso, versao)


def _proposta(caso: PlanningCase) -> dict[str, Any] | None:
    p = caso.proposta
    if not p:
        return None
    return {f: {"antes": p["antes"][f], "depois": p["depois"][f]} for f in FAMILIAS}


def para_api(caso: PlanningCase, material: Material, lotes: dict[int, str], versao: int) -> dict[str, Any]:
    stale = _stale(caso, versao)
    return {
        "id": caso.id, "material_id": material.id, "code": material.code, "location": material.location,
        "location_name": material.location, "short_description": material.short_description or material.code,
        "status": caso.status, "reason": caso.reason, "stale": stale,
        "motivo_desatualizado": MOTIVO_STALE if stale else None,
        "proposta": _proposta(caso),
        "validated_at": iso_utc(caso.validado_em) if caso.validado_em else None,
        "exported_at": iso_utc(caso.exportado_em) if caso.exportado_em else None,
        "export_batch_id": lotes.get(caso.export_batch_id) if caso.export_batch_id else None,
        "applied_at": iso_utc(caso.aplicado_em) if caso.aplicado_em else None,
        "external_reference": caso.referencia_externa,
        "entra_no_proximo_excel": _exportavel(caso, versao),
    }


def _casos(db: Session, ws: int) -> list[tuple[PlanningCase, Material]]:
    return list(db.execute(
        select(PlanningCase, Material)
        .join(Material, (Material.id == PlanningCase.material_id) & (Material.workspace_id == PlanningCase.workspace_id))
        .where(PlanningCase.workspace_id == ws)
        .order_by(PlanningCase.updated_at.desc(), PlanningCase.id.desc())).all())


def _lotes(db: Session, ws: int) -> dict[int, str]:
    return dict(db.execute(select(PlanningExportBatch.id, PlanningExportBatch.public_id)
                           .where(PlanningExportBatch.workspace_id == ws)).all())


def _no_filtro(filtro: str, status: str) -> bool:
    return True if filtro == "all" else status != "discarded" if filtro == "active" else status == filtro


def _pct(parte: int, todo: int) -> str | None:
    return None if todo == 0 else str(round(Decimal(100 * parte) / todo))


def ler(db: Session, ws: int, filtro: str, posicoes: list[dict[str, Any]] | None) -> dict[str, Any]:
    """posicoes = leitura da Visão geral (None enquanto calcula: sem sugestões e sem contagem)."""
    versao = _versao_dados(db, ws)
    lotes = _lotes(db, ws)
    linhas = _casos(db, ws)
    casos = [c for c, _ in linhas]
    com_caso = {c.material_id for c in casos}
    validados = sum(c.status in VALIDADOS for c in casos)
    aplicados = sum(c.status == "applied" for c in casos)
    stale = sum(_stale(c, versao) for c in casos)
    exportaveis = sum(_exportavel(c, versao) for c in casos)

    abaixo_pp = None
    sugestoes: list[dict[str, Any]] = []
    if posicoes is not None:
        abaixo = [r["posicao"] for r in posicoes if "AM-REP-001" in r["sinais"]]
        abaixo_pp = len(abaixo)
        sugestoes = [{k: p[k] for k in ("material_id", "code", "location", "location_name", "short_description",
                                        "stock_quantity", "reorder_point")}
                     for p in abaixo if p["material_id"] not in com_caso][:LIMITE_SUGESTOES]
        for s in sugestoes:
            s["short_description"] = s["short_description"] or s["code"]

    if not casos:
        conclusao = {"tipo": "nenhum_caso", "valores": {"posicoes_abaixo_pp": abaixo_pp}}
    elif exportaveis:
        conclusao = {"tipo": "prontos_para_exportar",
                     "valores": {"casos_exportaveis": exportaveis, "casos_com_dados_novos": stale}}
    else:
        conclusao = {"tipo": "aguardando_validacao",
                     "valores": {"casos_a_validar": sum(c.status == "ready" and not _stale(c, versao) for c in casos)}}

    return {
        "conclusao": conclusao, "filtro": filtro,
        "resumo": {"iniciados": len(casos), "validados": validados, "aplicados": aplicados,
                   "dados_para_rever": stale, "percentual_analise": _pct(validados, len(casos)),
                   "percentual_aplicacao": _pct(aplicados, validados)},
        "filtros": [{"id": f, "contagem": sum(_no_filtro(f, c.status) for c in casos)} for f in FILTROS],
        "casos": [para_api(c, m, lotes, versao) for c, m in linhas if _no_filtro(filtro, c.status)],
        "exportaveis": exportaveis,
        "sugestoes": sugestoes,
    }


# --- escrita ------------------------------------------------------------------------------------

def _material(db: Session, ws: int, material_id: int) -> Material:
    m = db.scalar(select(Material).where(Material.id == material_id, Material.workspace_id == ws))
    if m is None:
        raise MaterialNaoEncontrado(material_id)
    return m


def _evento(db: Session, caso: PlanningCase, acao: str, antes: str | None, user_id: int, agora: datetime,
            detalhes: dict[str, Any] | None = None) -> None:
    db.add(PlanningEvent(workspace_id=caso.workspace_id, case_id=caso.id, acao=acao, status_antes=antes,
                         status_depois=caso.status, detalhes=detalhes, feito_por=user_id, em=agora))


def _resposta(db: Session, ws: int, caso: PlanningCase) -> dict[str, Any]:
    material = _material(db, ws, caso.material_id)
    return para_api(caso, material, _lotes(db, ws), _versao_dados(db, ws))


def _caso_travado(db: Session, ws: int, caso_id: int) -> PlanningCase:
    caso = db.scalar(select(PlanningCase).where(PlanningCase.id == caso_id, PlanningCase.workspace_id == ws)
                     .with_for_update())
    if caso is None:
        raise CasoNaoEncontrado(caso_id)
    return caso


def iniciar(db: Session, ws: int, user_id: int, material_id: int, *, agora: datetime,
            motivo: str = MOTIVO_ABAIXO_PP) -> tuple[PlanningCase, bool]:
    """(caso, criado). Já existe caso para a posição: Conflito."""
    _material(db, ws, material_id)
    _versao_dados(db, ws, travar=True)  # serializa a criação de casos do espaço
    existente = db.scalar(select(PlanningCase).where(PlanningCase.workspace_id == ws,
                                                     PlanningCase.material_id == material_id))
    if existente is not None:
        raise Conflito("Esta posição já tem um caso no plano.")
    caso = PlanningCase(workspace_id=ws, material_id=material_id, status="todo", reason=motivo, criado_por=user_id)
    db.add(caso)
    db.flush()
    _evento(db, caso, "iniciar", None, user_id, agora)
    db.flush()
    return caso, True


def simular(db: Session, ws: int, user_id: int, material_id: int, perfil: str, service_level: Decimal | None,
            *, agora: datetime) -> tuple[PlanningCase, bool]:
    """Guarda a proposta do perfil escolhido. Cria o caso se a posição ainda não tem. (caso, criado)."""
    if perfil not in CENARIOS:
        raise Invalido("Perfil desconhecido.")
    material = _material(db, ws, material_id)
    versao = _versao_dados(db, ws, travar=True)
    caso = db.scalar(select(PlanningCase).where(PlanningCase.workspace_id == ws,
                                                PlanningCase.material_id == material_id).with_for_update())
    if caso is not None and caso.status in ("exported", "applied"):
        raise Conflito("Este caso já foi exportado. Confirme a aplicação no ERP antes de simular de novo."
                       if caso.status == "exported" else "Este caso já foi aplicado.")

    pop = carregar_populacao(db, ws)
    analise = montar_analise(pop, material, service_level=service_level)  # AnaliseIndisponivel → 422
    atual = ler_posicao(pop, material)
    depois_cenario = analise["scenarios"][perfil]
    antes = {f: numero(atual.fields[f]["value"]) if atual.disponivel else None for f in FAMILIAS}
    depois = {f: depois_cenario[f]["value"] for f in FAMILIAS}
    proposta = {
        "perfil": perfil, "perfil_nome": NOME_CENARIO[perfil],
        "perfil_atual": atual.perfil["value"],
        "service_level_simulado": None if service_level is None else format(service_level, "f"),
        "service_level_usado": analise["parameters"]["service_level"]["value"],
        "service_level_caso": analise["parameters"]["service_level"]["case"],
        "antes": antes, "depois": depois,
        "motivos": {f: depois_cenario[f]["reason"] for f in FAMILIAS if depois[f] is None},
        "dependency_fingerprint": analise["memory"]["dependency_fingerprint"],
        "versao_analise": analise["version"],
    }

    criado = caso is None
    if criado:
        caso = PlanningCase(workspace_id=ws, material_id=material_id, status="todo", reason=MOTIVO_ANALISE,
                            criado_por=user_id)
        db.add(caso)
        db.flush()
        _evento(db, caso, "iniciar", None, user_id, agora)
    status_antes = caso.status
    caso.status = "ready" if all(v is not None for v in depois.values()) else "testing"
    caso.proposta, caso.data_version = proposta, versao
    caso.simulado_em, caso.simulado_por = agora, user_id
    caso.validado_em = caso.validado_por = caso.justificativa = None
    caso.updated_at = agora
    _evento(db, caso, "simular", status_antes, user_id, agora,
            {"perfil": perfil, "service_level": proposta["service_level_simulado"], "data_version": versao})
    db.flush()
    return caso, criado


def validar(db: Session, ws: int, user_id: int, caso_id: int, justificativa: str, *, agora: datetime) -> PlanningCase:
    texto = (justificativa or "").strip()
    if len(texto) < MIN_JUSTIFICATIVA:
        raise Invalido(f"Escreva uma justificativa com pelo menos {MIN_JUSTIFICATIVA} caracteres.")
    versao = _versao_dados(db, ws, travar=True)
    caso = _caso_travado(db, ws, caso_id)
    if _stale(caso, versao):
        raise Conflito(MOTIVO_STALE)
    if caso.status != "ready":
        raise Conflito("Só um caso simulado com ES, PP e EM calculados pode ser validado."
                       if caso.status in ("todo", "testing") else "Este caso não está esperando validação.")
    caso.status, caso.validado_em, caso.validado_por, caso.justificativa = "validated", agora, user_id, texto
    caso.updated_at = agora
    _evento(db, caso, "validar", "ready", user_id, agora, {"justificativa": texto})
    db.flush()
    return caso


def exportar(db: Session, ws: int, user_id: int, *, agora: datetime, fuso_data: str
             ) -> tuple[PlanningExportBatch, list[tuple[PlanningCase, Material]]]:
    """Emite o lote com todos os casos validados e atuais. fuso_data = data local (AAAA-MM-DD)."""
    versao = _versao_dados(db, ws, travar=True)
    linhas = [(c, m) for c, m in _casos(db, ws) if _exportavel(c, versao)]
    if not linhas:
        raise Conflito("Nenhum caso validado e atual para exportar.")
    do_dia = db.scalar(select(func.count()).select_from(PlanningExportBatch).where(
        PlanningExportBatch.workspace_id == ws, PlanningExportBatch.public_id.like(f"{fuso_data}-%"))) or 0
    lote = PlanningExportBatch(workspace_id=ws, public_id=f"{fuso_data}-{do_dia + 1:02d}", casos=len(linhas),
                               emitido_por=user_id, emitido_em=agora)
    db.add(lote)
    db.flush()
    for caso, _ in sorted(linhas, key=lambda cm: (cm[1].code, cm[1].location)):
        caso.status, caso.export_batch_id, caso.exportado_em, caso.updated_at = "exported", lote.id, agora, agora
        _evento(db, caso, "exportar", "validated", user_id, agora, {"lote": lote.public_id})
    db.flush()
    return lote, sorted(linhas, key=lambda cm: (cm[1].code, cm[1].location))


def aplicar(db: Session, ws: int, user_id: int, caso_id: int, referencia: str | None, *, agora: datetime
            ) -> PlanningCase:
    caso = _caso_travado(db, ws, caso_id)
    if caso.status != "exported":
        raise Conflito("Só casos exportados podem ter a aplicação confirmada.")
    ref = (referencia or "").strip() or None
    if ref is not None and len(ref) > 120:
        raise Invalido("A referência externa pode ter até 120 caracteres.")
    caso.status, caso.aplicado_em, caso.aplicado_por, caso.referencia_externa = "applied", agora, user_id, ref
    caso.updated_at = agora
    _evento(db, caso, "aplicar", "exported", user_id, agora, {"referencia_externa": ref})
    db.flush()
    return caso


def resposta(db: Session, ws: int, caso: PlanningCase) -> dict[str, Any]:
    return _resposta(db, ws, caso)


__all__ = ["AnaliseIndisponivel", "MaterialNaoEncontrado", "CasoNaoEncontrado", "Conflito", "Invalido",
           "ler", "iniciar", "simular", "validar", "exportar", "aplicar", "resposta", "FILTROS"]
