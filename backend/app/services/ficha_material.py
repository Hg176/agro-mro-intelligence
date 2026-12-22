"""Ficha do material: leitura de uma posição (SKU + Local) para a ficha técnica.

Só leitura (a rota abre a transação como REPEATABLE READ READ ONLY). SEM fórmula nova: os números
vêm do mesmo caminho da análise (app.services.analise_material) e das projeções portadas do
protótipo. A população é a da posição (``carregar_posicao``): classes da coorte gravadas pelo
cálculo da Visão geral da versão atual, e só os dados desta posição.

- um calculate_approved no PERFIL SALVO (planning_parameters.selected_scenario); sem perfil
  salvo, o Motor como padrão de leitura, com a origem dizendo isso;
- project_sheet (I03): campos com estado/motivo/regra/origem e o termômetro (saldo × ES/PP/EM);
- build_temporal(..., months=12) (I05): consolidação mensal (entradas, saídas, fechamento,
  mês parcial);
- situação do saldo (AM-EST-001 / AM-REP-001 / AM-EST-002) pelos mesmos predicados da análise.

O que é desta camada (apresentação, não cálculo de estoque): a escala do termômetro (posições em
% de uma régua que vai de min(0, saldo) a 1,15 × o maior valor) e a frase de conclusão por regra.

Material sem datas nos Dados Mestres: a ficha abre do mesmo jeito (identidade, fotos, dados
mestres com origem) e a parte calculada fica indisponível com os motivos do motor.
Pedidos em aberto (``pending_orders``): só aviso, listados por data prevista; não entram no saldo,
no termômetro nem nos indicadores. null com ``not_imported`` enquanto o espaço não importou pedidos.
Campos do cadastro técnico (descrição longa, aplicação, grupos, criticidade...) ainda não existem
no modelo: ``catalog`` é null com o motivo ``catalog_fields_not_imported``.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ImportLoad, Material, PipelineOrder
from app.motor.approved_temporal import build_temporal
from app.services import imagens_material, regras_produto, saude_dados
from app.services.analise_material import (
    MaterialNaoEncontrado,
    _campo,
    _dec,
    _disponivel,
    _fmt,
    _texto,
    carregar_posicao,
    com_unidade,
    numero,
)
from app.services.leitura_posicoes import ler_posicao

VERSAO = "agro-mro-ficha-material-1.0.0"
INDICADORES = ("average_daily_consumption", "daily_demand_std_dev", "tmea_days", "average_stock",
               "coverage_days", "turnover")
LIMITES = ("safety_stock", "reorder_point", "maximum_stock")
FOLGA_DA_REGUA = Decimal("1.15")
LIMITE_PEDIDOS = 50  # pedidos listados na ficha (os totais contam todos)
MOTIVO_TEXTO = {
    "fundamental_parameters_missing": "falta o prazo de reposição (LT)",
    "movements_insufficient": "o histórico não tem movimentos suficientes",
    "service_level_zero": "o nível de serviço é zero",
    "service_origin_unconfirmed": "a origem do nível de serviço não foi confirmada",
    "service_level_unresolved": "o nível de serviço está indisponível (sem origem confirmada)",
    "quantity_quantum_missing": "falta a unidade de medida ou o múltiplo de embalagem",
}


def _declarado(valor: Any, *, origem: str = "customer") -> dict:
    """Valor do cadastro/MD: presente = origem informada; ausente = ND (nunca zero)."""
    if valor is None:
        return {"value": None, "state": "not_declared", "source": "not_declared", "reason": "not_declared"}
    return {"value": numero(valor) if not isinstance(valor, str) else valor,
            "state": "zero" if (not isinstance(valor, str) and valor == 0) else "available",
            "source": origem, "reason": None}


def _regua(limites: dict, saldo: dict) -> dict:
    """Escala do termômetro (apresentação): posições em % e faixas entre limites conhecidos."""
    valores = {k: _dec(v["value"]) for k, v in limites.items() if _disponivel(v)}
    q = _dec(saldo["value"]) if _disponivel(saldo) else None
    conhecidos = list(valores.values()) + ([q] if q is not None else [])
    if not conhecidos:
        return {"min": None, "max": None, "marks": [], "bands": [], "stock_percent": None}
    minimo = min(Decimal(0), *(v for v in conhecidos))
    maximo = max(conhecidos) * FOLGA_DA_REGUA if max(conhecidos) > 0 else Decimal(1)
    if minimo < 0:
        minimo *= FOLGA_DA_REGUA
    largura = maximo - minimo

    def pct(v: Decimal) -> str:
        return numero(((v - minimo) / largura * 100).quantize(Decimal("0.01"), ROUND_HALF_UP))

    marcas = [{"key": k, "value": numero(v), "percent": pct(v)} for k, v in valores.items()]
    faixas = []
    es, pp, em = (valores.get(k) for k in LIMITES)
    if es is not None and pp is not None and em is not None:
        # Abaixo do ES: ruptura; ES–PP: alerta; PP–EM: ok; acima do EM: alerta (protótipo da ficha).
        cortes = [(minimo, es, "below_safety"), (es, pp, "below_reorder"), (pp, em, "within_limits"),
                  (em, maximo, "above_maximum")]
        faixas = [{"kind": tipo, "from_percent": pct(a), "to_percent": pct(b)} for a, b, tipo in cortes if b > a]
    return {"min": numero(minimo), "max": numero(maximo), "marks": marcas, "bands": faixas,
            "stock_percent": pct(q) if q is not None else None}


def _uma_casa(valor: Any) -> str:
    return _fmt(_dec(valor).quantize(Decimal("0.1"), ROUND_HALF_UP))


def _frase(perfil: dict, fields: dict, situacao: str, unit: str | None) -> list[dict]:
    """Frase de conclusão da ficha, por regra (mesmo padrão de trechos da análise)."""
    out: list[dict] = []

    def t(texto: str, enfase: bool = False) -> None:
        out.append({"text": texto, "emphasis": enfase})

    def q(field: dict) -> str:
        return com_unidade(_fmt(field["value"]), unit)

    stock, pp, em = fields["stock_quantity"], fields["reorder_point"], fields["maximum_stock"]
    if not _disponivel(stock):
        t("O saldo oficial não está nos Dados Mestres: não dá para comparar com os limites.")
        return out
    if perfil["source"] == "planning_parameter":
        t("No perfil salvo (")
        t(perfil["name"], True)
        t("), o saldo de ")
    else:
        t("Sem perfil salvo, lido no ")
        t(perfil["name"], True)
        t(": o saldo de ")
    t(q(stock), True)
    if situacao == "AM-EST-001":
        t(" está negativo.")
    elif situacao == "AM-REP-001":
        t(" está abaixo do PP de ")
        t(q(pp), True)
        t(".")
    elif situacao == "AM-EST-002":
        t(" está acima do máximo de ")
        t(q(em), True)
        t(".")
    elif not _disponivel(pp):
        t(f" não pode ser comparado com os limites: {MOTIVO_TEXTO.get(pp['reason'], 'faltam dados para calcular a política')}.")
    else:
        t(" está no PP de " if _dec(stock["value"]) == _dec(pp["value"]) else " está acima do PP de ")
        t(q(pp), True)
        t(".")
    consumo, cobertura = fields["average_daily_consumption"], fields["coverage_days"]
    if _disponivel(consumo) and _disponivel(cobertura) and _dec(cobertura["value"]) >= 0:
        t(" Consumo médio de ")
        t(com_unidade(_fmt(consumo["value"]), unit) + "/dia", True)
        t(" cobre ")
        t(f"{_uma_casa(cobertura['value'])} dias", True)
        t(".")
    return out


def _mensal(read) -> dict:
    try:
        trail = build_temporal(read, months=12)
    except ValueError as exc:
        return {"status": "unavailable", "reason": "temporal_projection_unavailable", "message": str(exc),
                "rows": [], "warnings": []}
    return {
        "status": trail["status"], "reason": trail["reason"],
        "period": trail["analysis_period"], "visual_period": trail["visual_period"],
        "rows": [{"period": m["period"], "start": m["start"], "end": m["end"], "days": m["days"],
                  "partial_month": m["partial_month"], "entries": _texto(m["entries"]),
                  "outputs": _texto(m["outputs"]), "closing": _texto(m["stock"]),
                  "official": _texto(m["official_stock"]), "state": m["state"], "reason": m["reason"]}
                 for m in trail["rows"]],
        "warnings": trail["warnings"],
    }


def _indisponivel(reason: str) -> dict:
    return {"value": None, "state": "unavailable", "reason": reason, "rule": None, "source": None}


def pedidos_em_aberto(db: Session, workspace_id: int, material_id: int, hoje: date) -> tuple[dict | None, str | None]:
    """(pedidos, motivo). Espaço que nunca importou pedidos: (None, "not_imported"). Senão a lista
    da posição (pode ser vazia), por data prevista. Só aviso: nada disto entra no saldo nem no
    cálculo (CONTEXTO §9.4). ``overdue`` = entrega prevista antes de hoje."""
    importou = db.scalar(select(ImportLoad.id).where(
        ImportLoad.workspace_id == workspace_id, ImportLoad.dataset == "pipeline",
        ImportLoad.estado == "completed").limit(1)) is not None
    if not importou:
        return None, "not_imported"
    todos = list(db.scalars(select(PipelineOrder).where(
        PipelineOrder.workspace_id == workspace_id, PipelineOrder.material_id == material_id)
        .order_by(PipelineOrder.expected_on, PipelineOrder.id)))
    com_valor = [p.supply_value for p in todos if p.supply_value is not None]
    return {
        "count": len(todos),
        "total_quantity": numero(sum((p.quantity for p in todos), Decimal(0))) if todos else None,
        "total_value": numero(sum(com_valor, Decimal(0))) if com_valor else None,
        "without_value": len(todos) - len(com_valor),
        "overdue": sum(1 for p in todos if p.expected_on < hoje),
        "orders": [{"expected_on": p.expected_on.isoformat(), "quantity": numero(p.quantity),
                    "reference": p.reference, "supplier": p.supplier,
                    "supply_value": numero(p.supply_value) if p.supply_value is not None else None,
                    "overdue": p.expected_on < hoje} for p in todos[:LIMITE_PEDIDOS]],
    }, None


def ficha(db: Session, workspace_id: int, material_id: int, hoje: date | None = None) -> dict:
    material = db.scalar(select(Material).where(Material.id == material_id, Material.workspace_id == workspace_id))
    if material is None:
        raise MaterialNaoEncontrado(material_id)
    pop = carregar_posicao(db, workspace_id, material)
    imagens = imagens_material.listar(db, workspace_id, material_id)
    pedidos = pedidos_em_aberto(db, workspace_id, material_id, hoje or date.today())
    return montar_ficha(pop, material, imagens, pedidos)


def montar_ficha(pop, material, imagens: list[dict], pedidos: tuple[dict | None, str | None] = (None, "not_imported")
                 ) -> dict:
    # Mesma leitura da Visão geral (RB-LEI-03): app.services.leitura_posicoes.
    leitura = ler_posicao(pop, material)
    master, parameter, classes = leitura.master, leitura.parameter, leitura.classes
    perfil, context = leitura.perfil, leitura.context

    md = {
        "initial_stock": _declarado(getattr(master, "initial_stock", None)),
        "initial_stock_date": _declarado(_iso(getattr(master, "initial_stock_date", None)),
                                         origem=regras_produto.ORIGEM_DATA_ASSUMIDA
                                         if regras_produto.data_assumida(master) else "customer"),
        "opening_balance_timing": _declarado(getattr(master, "opening_balance_timing", None)),
        "final_stock": _declarado(getattr(master, "final_stock", None)),
        "final_stock_date": _declarado(_iso(getattr(master, "final_stock_date", None))),
        "accounting_price": _declarado(getattr(master, "average_price", None)),
        "maximum_stock_md": _declarado(getattr(master, "maximum_stock", None)),
        "lead_time_days": _declarado(getattr(parameter, "lead_time_days", None)
                                     if getattr(parameter, "lead_time_days", None) is not None
                                     else getattr(master, "lead_time_days", None)),
        "lead_time_std_dev": _declarado(getattr(parameter, "lead_time_std_dev", None)),
        "review_period_days": _declarado(getattr(parameter, "review_period_days", None)),
        "package_multiple": _declarado(getattr(parameter, "package_multiple", None)),
    }
    base = {
        "version": VERSAO,
        "mode": "read_only",
        "identity": {"id": material.id, "code": material.code, "location": material.location,
                     "unit": material.unit, "short_description": material.short_description,
                     # Origem da unidade, como a do XYZ: customer (declarada) ou not_declared.
                     "unit_source": _origem_unidade(material),
                     "locations": [{"material_id": m.id, "location": m.location, "current": m.id == material.id}
                                   for m in sorted(pop.materials, key=lambda m: (m.location, m.id))
                                   if m.code == material.code]},
        "catalog": None,
        "catalog_reason": "catalog_fields_not_imported",
        "saved_profile": perfil,
        "images": imagens,
        "pending_orders": pedidos[0],
        "pending_orders_reason": pedidos[1],
        # Saúde dos dados da posição: o que falta para o cálculo sair (tooltip do NC na ficha).
        "data_health": saude_dados.da_posicao(leitura),
    }

    if not context.available:
        motivo = "analysis_unavailable"
        return {
            **base,
            "availability": {"state": "unavailable", "reason": motivo, "issues": list(context.issues)},
            "period": None,
            "classes": _classes(classes, None),
            "service_level": None,
            "master_data": {**md, "period": None, "stock_value": _indisponivel(motivo),
                            "quantity_policy": None},
            "thermometer": {"state": "unavailable", "missing": ["stock_quantity", *LIMITES], "limits": None,
                            "scale": _regua({}, _indisponivel(motivo)), "reason": motivo},
            "monthly": {"status": "unavailable", "reason": motivo, "rows": [], "warnings": []},
            "physical": {name: _indisponivel(motivo) for name in ("stock_quantity", *INDICADORES)},
            "situation": {"code": "not_evaluated", "reason": motivo},
            "summary_sentence": [{"text": "Os Dados Mestres desta posição não têm as datas do período: "
                                          "saldo, limites e indicadores ficam indisponíveis até corrigir.",
                                  "emphasis": False}],
        }

    service, read, physical_only = leitura.service, leitura.read, leitura.physical_only
    sheet, fields, situacao = leitura.sheet, leitura.fields, leitura.situacao
    r = read.result
    origins = r["analysis_context"]["effective_parameter_origins"]
    for nome in ("lead_time_days", "lead_time_std_dev", "review_period_days"):
        o = origins.get(nome, {})
        if o.get("value") is None:
            # O motor diz onde procurou; para a ficha, ausente é ND (nunca zero nem padrão).
            md[nome] = _declarado(None)
        else:
            md[nome] = {"value": o["value"], "state": "zero" if o["value"] == 0 else "available",
                        "source": o.get("source") or "customer", "reason": None}
    # σLT e R vazios usam o padrão do Agro MRO (5% do LT; 30 dias): a ficha mostra "padrão".
    for nome, origem in regras_produto.parametros_efetivos(parameter)[1].items():
        if md[nome]["value"] is not None:
            md[nome]["source"] = origem
    policy = r["quantity_policy"]
    termometro = sheet["thermometer"]
    limites = {k: _campo(termometro["limits"][k]) for k in LIMITES}
    saldo = _campo(termometro["limits"]["stock_quantity"])
    return {
        **base,
        "availability": {"state": sheet["availability"]["state"], "reason": None, "issues": [],
                         "physical_only": physical_only,
                         "physical_only_reason": r["reason"] if physical_only else None},
        "period": dict(context.period),
        "classes": _classes(classes, sheet["classification_view"]),
        "service_level": {"value": numero(service["effective_value"]), "status": service["status"],
                          "source": service["source"], "case": service["case"], "reason": service.get("reason"),
                          "matrix_version": service["matrix_version"]},
        "master_data": {
            **md,
            "period": dict(context.period),
            "stock_value": _campo(fields["stock_value"]),
            "quantity_policy": {"quantum": policy["quantum"], "nature": policy["nature"], "state": policy["state"],
                                "reason": policy["reason"], "origin": policy["quantum_origin"]},
        },
        "thermometer": {"state": termometro["state"], "missing": termometro["missing"],
                        "stock": saldo, "limits": limites, "scale": _regua(limites, saldo),
                        "diagnosis": termometro["diagnosis"], "reason": termometro["reason"]},
        "monthly": _mensal(read),
        "physical": {name: _campo(fields[name]) for name in ("stock_quantity", *INDICADORES)},
        "situation": situacao,
        "summary_sentence": _frase(perfil, fields, situacao["code"], material.unit),
    }


def _origem_unidade(material) -> str:
    """customer (declarada na importação), not_declared (sem unidade) ou legacy_unconfirmed
    (unidade gravada antes da 0005, sem origem registrada)."""
    if material.unit is None:
        return "not_declared"
    return getattr(material, "unit_source", None) or "legacy_unconfirmed"


def _iso(valor: Any) -> str | None:
    return None if valor is None else valor.isoformat()


def _classes(classes: dict, view: dict | None) -> dict:
    return {
        "abc": {"value": classes["abc_consumption"], "status": classes["status"], "reason": classes.get("reason"),
                "source": "approved_v3_cohort",
                "customer_declared": view["declared"]["customer_abc"] if view else None},
        "pqr_output": {"value": classes["output_grade"]},
        "pqr_entry": {"value": classes["entry_grade"]},
        "n_state": classes["n_state"],
        "xyz": ({"value": view["effective"]["xyz"], "source": view["effective"]["xyz_source"],
                 "declared": view["declared"]["xyz"]} if view else None),
        "purchasability": ({"value": view["effective"]["purchasability"],
                            "source": view["effective"]["purchasability_source"],
                            "declared": view["declared"]["purchasability"]} if view else None),
        "warnings": view["warnings"] if view else [],
    }
