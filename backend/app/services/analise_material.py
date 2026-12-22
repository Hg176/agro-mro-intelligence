"""Análise do material: leitura dos 4 perfis, da Trilha e da física de uma posição (SKU + Local).

Só leitura: nenhum INSERT/UPDATE, nenhum AnalysisRun, nenhuma simulação. O fluxo segue
ApprovedAnalysisService._prepare/_sheet_from_population do protótipo (6b83059):

1. população do workspace inteiro (a coorte do ABC precisa de todos os materiais);
2. prepare_analysis da posição; período MD inválido → AnaliseIndisponivel (422) com os motivos
   do motor;
3. NS: simulado (origem customer, como o "NS manual" do laboratório) ou o gravado;
4. calculate_approved UMA VEZ POR PERFIL, com selected_scenario explícito (como o lab.py). O campo
   result["scenarios"] de uma única chamada compõe famílias de outro jeito e não é usado;
5. sem LT: leitura só física (physical_only), política NC com motivo;
6. build_temporal (I05) e project_sheet/project_fields (I03) para estados, regras e origens.

Fronteira (MAPA-DE-PORTE §4.5): o motor devolve float; aqui cada número vira texto decimal pela
representação exata do float (repr), SEM arredondar. A Trilha já sai em texto do motor.

A situação do saldo usa os predicados AM-EST-001, AM-REP-001 e AM-EST-002 de
approved_dashboard.signals (6b83059, linhas 90-116; contrato 0.4 §13.3), só para essas três
famílias. Normalidade não é inferida da falta de dado: sem saldo, PP e EM avaliáveis, o estado é
"não avaliado" com motivo.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Material, MaterialMasterData, Movement, PlanningParameter, PosicaoClasses, Workspace
from app.motor import lineage
from app.motor.analysis_context import MASTER_FIELDS, MOVEMENT_FIELDS, PARAMETER_FIELDS, fields, prepare_analysis
from app.motor.approved_inventory import calculate_approved
from app.motor.approved_material_sheet import project_sheet
from app.motor.approved_service import resolve_approved_service, standard_matrix
from app.motor.approved_temporal import build_temporal
from app.motor.classifications import DEFAULT_CLASSIFICATION_SETTINGS
from app.services import regras_produto
from app.services.nivel_servico import matriz_para_o_motor

VERSAO = "agro-mro-analise-material-1.0.0"
CENARIOS = ("engine", "conservative", "protection", "risk")
NOME_CENARIO = {"engine": "Motor Agro MRO", "conservative": "Conservador",
                "protection": "Maior proteção", "risk": "Com risco"}
FAMILIAS = ("safety_stock", "reorder_point", "maximum_stock")
PARAMETROS = ("lead_time_days", "review_period_days", "lead_time_std_dev", "package_multiple",
              "manual_safety_stock", "manual_reorder_point", "manual_maximum_stock")
FISICA = ("incoming_quantity", "outgoing_quantity", "average_daily_consumption", "daily_demand_std_dev",
          "maximum_daily_consumption", "tmea_days", "stock_quantity", "average_stock", "coverage_days",
          "turnover", "stock_value", "accounting_price", "observation_days", "opening_used",
          "inferred_opening", "opening_declared", "reconciliation_delta")
CAMPOS_METODO = ("key", "label", "formula", "rule", "method_id", "raw_value", "value", "state",
                 "raw_state", "reason", "warning", "selection_role", "applicability")
MOTIVO_TEXTO = {
    "fundamental_parameters_missing": "falta o prazo de reposição (LT)",
    "movements_insufficient": "o histórico não tem movimentos suficientes",
    "service_level_zero": "o nível de serviço é zero",
    "service_origin_unconfirmed": "a origem do nível de serviço não foi confirmada",
    "service_level_unresolved": "o nível de serviço está indisponível (sem origem confirmada)",
    "quantity_quantum_missing": "falta a unidade de medida ou o múltiplo de embalagem",
}


class MaterialNaoEncontrado(Exception):
    """Não existe no workspace (inclusive quando existe em outro): a rota responde 404."""


class AnaliseIndisponivel(Exception):
    def __init__(self, code: str, issues: list[dict], message: str | None = None):
        super().__init__(code)
        self.code, self.issues, self.message = code, issues, message


# --- fronteira numérica -------------------------------------------------------------------------

def numero(value: Any) -> Any:
    """float/Decimal → texto decimal exato (sem expoente, sem zeros à direita). None fica None."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, float):
        value = Decimal(repr(value))
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("número não finito na fronteira")
        texto = format(value, "f")
        if "." in texto:
            texto = texto.rstrip("0").rstrip(".")
        return "0" if texto in ("-0", "") else texto
    return value


def _texto(value: str | None) -> str | None:
    """Texto decimal do motor → mesma normalização de numero() (sem zeros à direita)."""
    return None if value is None else numero(Decimal(value))


def _campo(field: dict) -> dict:
    return {"value": numero(field["value"]), "state": field["state"], "reason": field["reason"],
            "rule": field["rule"], "source": field["source"]}


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(repr(value)) if isinstance(value, float) else Decimal(str(value))


# --- leitura do banco ---------------------------------------------------------------------------

@dataclass
class _Populacao:
    materials: list
    masters: dict
    grouped: dict
    parameters: dict
    classes: dict
    # Matriz de NS do espaço para o motor: (private_matrix, matrix_version); (None, None) = V3.
    matriz: tuple = (None, None)


def populacao_de(materials, masters, grouped, parameters, matriz: tuple = (None, None)) -> _Populacao:
    # Sem tabela de cortes por workspace ainda: cortes padrão do motor (80/95, 3/12, N 180).
    # Sem histórico P2 (preserved_consumption), a evidência histórica de N é vazia.
    # Regras do produto (Sander, 22/12/2026; app/services/regras_produto.py): sem movimento = D, sem
    # travar o período; preço vazio ou zero = R$ 0,01 só na ABC.
    classes = regras_produto.classificar(list(materials), masters, grouped, DEFAULT_CLASSIFICATION_SETTINGS)
    return _Populacao(list(materials), masters, grouped, parameters, classes, matriz)


def _movimento_mais_antigo(db: Session, workspace_id: int):
    return db.scalar(select(func.min(Movement.occurred_on)).where(Movement.workspace_id == workspace_id))


def _populacao(db: Session, workspace_id: int) -> _Populacao:
    materials = db.scalars(select(Material).where(Material.workspace_id == workspace_id).order_by(Material.id)).all()
    masters = {r.material_id: r for r in db.scalars(
        select(MaterialMasterData).where(MaterialMasterData.workspace_id == workspace_id))}
    grouped: dict[int, list] = defaultdict(list)
    for move in db.scalars(select(Movement).where(Movement.workspace_id == workspace_id).order_by(Movement.id)):
        grouped[move.material_id].append(move)
    parameters = {r.material_id: r for r in db.scalars(
        select(PlanningParameter).where(PlanningParameter.workspace_id == workspace_id))}
    masters = regras_produto.com_datas_assumidas(masters, _movimento_mais_antigo(db, workspace_id))
    return populacao_de(materials, masters, grouped, parameters, matriz_para_o_motor(db, workspace_id))


def carregar_populacao(db: Session, workspace_id: int) -> _Populacao:
    """População inteira do workspace, classificada agora (o cálculo da Visão geral)."""
    return _populacao(db, workspace_id)


def carregar_posicao(db: Session, workspace_id: int, material, versao: int | None = None) -> _Populacao:
    """População para ler UMA posição (ficha, análise, simulação no Planejamento).

    A classe ABC/PQR depende da coorte inteira; ela vem de posicao_classes, gravada pelo mesmo
    cálculo da Visão geral na versão atual dos dados (``versao``, ou workspaces.data_version lido
    na mesma transação). Assim a ficha e a Visão geral não trocam de base (RB-LEI-03) e abrir uma
    posição não recarrega nem reclassifica o espaço inteiro. Dados Mestres, movimentos e
    parâmetros: só desta posição; ``materials``: as posições do mesmo SKU (o filtro de Local).

    Sem as classes desta versão (cálculo ainda pendente, ou cache de formato antigo): a população
    inteira, classificada agora, como antes (mesmo resultado, mais lento)."""
    if versao is None:
        versao = db.scalar(select(Workspace.data_version).where(Workspace.id == workspace_id))
    classes = None if versao is None else db.scalar(select(PosicaoClasses.classes).where(
        PosicaoClasses.workspace_id == workspace_id, PosicaoClasses.data_version == versao,
        PosicaoClasses.material_id == material.id))
    if classes is None:
        return _populacao(db, workspace_id)
    mesmo_sku = db.scalars(select(Material).where(Material.workspace_id == workspace_id,
                                                  Material.code == material.code).order_by(Material.id)).all()
    master = db.scalar(select(MaterialMasterData).where(MaterialMasterData.workspace_id == workspace_id,
                                                        MaterialMasterData.material_id == material.id))
    movimentos = list(db.scalars(select(Movement).where(Movement.workspace_id == workspace_id,
                                                        Movement.material_id == material.id).order_by(Movement.id)))
    parametro = db.scalar(select(PlanningParameter).where(PlanningParameter.workspace_id == workspace_id,
                                                          PlanningParameter.material_id == material.id))
    grouped: dict[int, list] = defaultdict(list, {material.id: movimentos})
    masters = regras_produto.com_datas_assumidas({material.id: master} if master is not None else {},
                                                 _movimento_mais_antigo(db, workspace_id))
    return _Populacao(list(mesmo_sku), masters, grouped,
                      {material.id: parametro} if parametro is not None else {}, {material.id: classes},
                      matriz_para_o_motor(db, workspace_id))


def _dependencias(pop: _Populacao, material) -> dict:
    return {"identity": fields(material, ("id", "code", "location", "unit")),
            "master_data": fields(pop.masters.get(material.id), MASTER_FIELDS),
            "movements": [fields(m, MOVEMENT_FIELDS) for m in pop.grouped[material.id]],
            "parameters": fields(pop.parameters.get(material.id), PARAMETER_FIELDS),
            "rules": {"matrix": pop.matriz[1], "standard_matrix": standard_matrix()["version"],
                      "settings": DEFAULT_CLASSIFICATION_SETTINGS},
            "classification_population": {"version": pop.classes[material.id]["cohort_version"]}}


def _servico(parameter, master, classes, service_level: Decimal | None, matriz: tuple = (None, None)) -> dict:
    avisos = []
    if service_level is not None:
        stored_value, stored_source = service_level, "customer"
    else:
        stored_value = getattr(parameter, "service_level", None)
        stored_source = getattr(parameter, "service_level_source", None)
        if stored_source is None:
            # NS sem origem (inclusive sem parâmetro gravado): usa a matriz em uso no espaço (V3
            # por padrão, ou a própria). Decisão do Hugo, 12/12/2026 (antes: NC com motivo
            # service_origin_unconfirmed). Um valor gravado sem origem não é usado.
            stored_source = "default"
            avisos.append("NS sem origem registrada: valor da sua matriz de nível de serviço")
    xyz = None if getattr(master, "xyz_source", None) == "agro_mro_default" else getattr(master, "xyz_criticality", None)
    private_matrix, matrix_version = matriz
    service = resolve_approved_service(stored_value=stored_value, stored_source=stored_source,
                                       pqr=classes["output_grade"], abc=classes["abc_consumption"], xyz=xyz,
                                       private_matrix=private_matrix, matrix_version=matrix_version)
    service["warnings"] = [*service["warnings"], *avisos]
    return service


# --- perfis -------------------------------------------------------------------------------------

def _calcular(context, material, master, parameter, classes, service, deps, scenario, simulated):
    effective = {name: getattr(parameter, name, None) for name in PARAMETROS}
    padroes, _ = regras_produto.parametros_efetivos(parameter)  # σLT 5% do LT e R 30 quando vazios
    effective.update(padroes)
    effective.update(
        selected_scenario=scenario, declared_unit=material.unit,
        period_start=date.fromisoformat(context.period["start"]), as_of=date.fromisoformat(context.period["end"]),
        opening_stock=master.initial_stock, official_stock=master.final_stock,
        declared_average_price=master.average_price,
        service_level=service["effective_value"], service_level_resolution=service)
    physical_only = effective["lead_time_days"] is None
    result = calculate_approved(context.movements, physical_only=physical_only, **effective)
    result["classifications"] = classes
    overrides = {"selected_scenario": scenario, **({"service_level": simulated} if simulated is not None else {})}
    result["analysis_context"] = context.metadata(effective, overrides=overrides)
    result["analysis_context"]["effective_parameter_origins"]["declared_unit"].update(
        source="material", precedence="stored_catalog_unit")
    result["analysis_context"]["effective_parameter_origins"]["official_stock"].update(
        source=context.parameters["final_stock"]["source"], precedence="official_final_from_master")
    read = SimpleNamespace(result=result, identity=context.identity, dependencies=deps, contract_version=VERSAO)
    return read, physical_only


def _disponivel(field: dict) -> bool:
    return field["state"] in ("available", "zero") and field["value"] is not None


def _situacao(fields_: dict) -> dict:
    """AM-EST-001 / AM-REP-001 / AM-EST-002, na precedência do contrato (§13.3)."""
    stock, pp, em = fields_["stock_quantity"], fields_["reorder_point"], fields_["maximum_stock"]
    if not _disponivel(stock):
        return {"code": "not_evaluated", "reason": stock["reason"] or "required_field_unavailable"}
    q = _dec(stock["value"])
    if q < 0:
        return {"code": "AM-EST-001", "reason": None}
    if _disponivel(pp) and q < _dec(pp["value"]):
        return {"code": "AM-REP-001", "reason": None}
    if _disponivel(em) and q > _dec(em["value"]):
        return {"code": "AM-EST-002", "reason": None}
    if not (_disponivel(pp) and _disponivel(em)):
        faltando = pp if not _disponivel(pp) else em
        return {"code": "not_evaluated", "reason": faltando["reason"] or "required_field_unavailable"}
    return {"code": "within_limits", "reason": None}


def _metodos(sheet: dict, scenario: str, fields_: dict, selected_sources: dict) -> dict:
    """Métodos por família, com o escolhido marcado (o front não decide qual foi)."""
    out = {}
    for family, rows in sheet["methods"].items():
        source = selected_sources.get(family)
        chosen_value = fields_["maximum_stock" if family == "maximum_stock" else family]["value"]
        if family == "maximum_stock":
            chosen_value = sheet["indicators"]["maximum_selected"]
        marked = False
        lista = []
        for row in rows:
            item = {k: numero(row.get(k)) if k in ("raw_value", "value") else row.get(k) for k in CAMPOS_METODO}
            selected = False
            if row["selection_role"] == "automatic" and not marked:
                if source == row["key"] or (source in ("protection", "risk") and row["value"] is not None
                                            and chosen_value is not None and row["value"] == chosen_value):
                    selected = marked = True
            elif row["selection_role"] == "manual" and source == "client":
                selected = True
            item["selected"] = selected
            lista.append(item)
        aggregate = None
        if source == "conservative":
            aggregate = {"kind": "mean_of_applied", "rule": "R25", "value": numero(chosen_value)}
        elif source in ("protection", "risk"):
            aggregate = {"kind": "largest_applied" if source == "protection" else "smallest_positive_applied",
                         "rule": "R25", "value": numero(chosen_value)}
        out[family] = {"selected_source": source, "aggregate": aggregate, "rows": lista}
    return out


def _fmt(value: Any) -> str:
    """Número em pt-BR para a frase (até 4 casas, sem zeros à direita)."""
    d = _dec(value)
    sinal = "-" if d < 0 else ""
    inteiro, _, frac = format(abs(d).quantize(Decimal("0.0001")), "f").partition(".")
    frac = frac.rstrip("0")
    grupos = f"{int(inteiro):,}".replace(",", ".")
    return f"{sinal}{grupos}{',' + frac if frac else ''}"


def com_unidade(texto: str, unit: str | None) -> str:
    """Número formatado + unidade; sem unidade (NULL desde a 0005), só o número."""
    return f"{texto} {unit}" if unit else texto


def _frase(scenario: str, perfis: dict, unit: str | None) -> list[dict]:
    """Frase de conclusão por regra (padrão do protótipo da página). Trechos com ênfase."""
    f = perfis[scenario]["fields"]
    situacao = perfis[scenario]["situation"]["code"]
    out: list[dict] = []

    def t(texto: str, enfase: bool = False) -> None:
        out.append({"text": texto, "emphasis": enfase})

    def q(field: dict) -> str:
        return com_unidade(_fmt(field["value"]), unit)

    t("No perfil ")
    t(NOME_CENARIO[scenario], True)
    stock = f["stock_quantity"]
    if not _disponivel(stock):
        t(", o saldo oficial não está nos Dados Mestres: não dá para comparar com os limites.")
        return out
    t(", o saldo de ")
    t(q(stock), True)
    pp, em = f["reorder_point"], f["maximum_stock"]
    if situacao == "AM-EST-001":
        t(" está negativo. Qualquer perfil pede reposição")
        if _disponivel(pp):
            t("; o PP proposto é ")
            t(q(pp), True)
        t(".")
    elif situacao == "AM-REP-001":
        t(" está abaixo do PP de ")
        t(q(pp), True)
        t(". Hora de repor.")
    elif situacao == "AM-EST-002":
        t(" está acima do máximo de ")
        t(q(em), True)
        t(".")
    elif not _disponivel(pp):
        motivo = MOTIVO_TEXTO.get(pp["reason"], "faltam dados para calcular a política")
        t(f" não pode ser comparado com os limites: {motivo}.")
    else:
        igual = _dec(stock["value"]) == _dec(pp["value"])
        t(" está no PP de " if igual else " está acima do PP de ")
        t(q(pp), True)
        t(".")
        pro = perfis["protection"]["fields"]["reorder_point"]
        risk = perfis["risk"]["fields"]["maximum_stock"]
        if scenario != "protection" and _disponivel(pro) and _dec(stock["value"]) < _dec(pro["value"]):
            t(" Em Maior proteção o PP sobe para ")
            t(q(pro), True)
            t(" e o item já pediria reposição.")
        elif scenario != "risk" and _disponivel(risk):
            t(" Em Com risco, o máximo cai para ")
            t(q(risk), True)
            t(".")
    return out


def _diferenca(perfis: dict, scenario: str) -> dict:
    """proposta − Motor, só se os dois existem (contrato 0.4 §13.4); zero é igualdade."""
    out = {}
    for family in FAMILIAS:
        a, b = perfis["engine"]["fields"][family], perfis[scenario]["fields"][family]
        if _disponivel(a) and _disponivel(b):
            delta = _dec(b["value"]) - _dec(a["value"])
            out[family] = {"delta": numero(delta), "state": "zero" if delta == 0 else "available", "reason": None}
        else:
            out[family] = {"delta": None, "state": "unavailable",
                           "reason": (b if not _disponivel(b) else a)["reason"] or "required_field_unavailable"}
    return out


# --- entrada ------------------------------------------------------------------------------------

def analisar(db: Session, workspace_id: int, material_id: int, *, service_level: Decimal | None = None,
             visual_start: date | None = None, visual_end: date | None = None) -> dict:
    material = db.scalar(select(Material).where(Material.id == material_id, Material.workspace_id == workspace_id))
    if material is None:
        raise MaterialNaoEncontrado(material_id)
    return montar_analise(carregar_posicao(db, workspace_id, material), material, service_level=service_level,
                          visual_start=visual_start, visual_end=visual_end)


def montar_analise(pop: _Populacao, material, *, service_level: Decimal | None = None,
                   visual_start: date | None = None, visual_end: date | None = None) -> dict:
    """Miolo sem banco: a população já carregada (e isolada por workspace) e a posição."""
    material_id = material.id
    master = pop.masters.get(material_id)
    parameter = pop.parameters.get(material_id)
    classes = pop.classes[material_id]
    context = prepare_analysis(material, master, pop.grouped[material_id], parameter)
    if not context.available:
        raise AnaliseIndisponivel("analysis_unavailable", list(context.issues))
    service = _servico(parameter, master, classes, service_level, pop.matriz)
    deps = _dependencias(pop, material)
    simulated = None if service_level is None else format(service_level, "f")

    perfis: dict[str, dict] = {}
    engine_read = None
    physical_only = False
    for scenario in CENARIOS:
        read, physical_only = _calcular(context, material, master, parameter, classes, service, deps,
                                        scenario, simulated)
        sheet = project_sheet(read, {"short_description": material.short_description})
        engine_read = engine_read or read
        perfis[scenario] = {"read": read, "sheet": sheet, "fields": sheet["fields"]}
    for scenario in CENARIOS:
        p = perfis[scenario]
        p["situation"] = _situacao(p["fields"])

    try:
        trail = build_temporal(engine_read, visual_start=visual_start, visual_end=visual_end)
    except ValueError as exc:
        raise AnaliseIndisponivel("temporal_projection_unavailable", [], str(exc)) from exc

    r = engine_read.result
    origins = r["analysis_context"]["effective_parameter_origins"]
    view = perfis["engine"]["sheet"]["classification_view"]
    counts = {d: sum(m.direction == d for m in context.movements) for d in ("IN", "OUT")}
    period_days = context.period["days"]

    scenarios = {}
    for scenario in CENARIOS:
        p = perfis[scenario]
        f, raw = p["fields"], p["read"].result
        scenarios[scenario] = {
            "name": NOME_CENARIO[scenario],
            "safety_stock": _campo(f["safety_stock"]),
            "reorder_point": _campo(f["reorder_point"]),
            "maximum_stock": _campo(f["maximum_stock"]),
            "maximum_selected": numero(raw["maximum_selected"]),
            "manual_conflict": raw["manual_conflict"],
            "selected_sources": dict(raw["selected_sources"]),
            "calculation_methods": _metodos(p["sheet"], scenario, f, raw["selected_sources"]),
            "comparison_maximum_methods": [
                {k: numero(m.get(k)) if k in ("raw_value", "value") else m.get(k) for k in CAMPOS_METODO}
                for m in p["sheet"]["methods"]["maximum_stock"] if m["selection_role"] == "comparison_only"],
            "situation": p["situation"],
            "difference_to_engine": _diferenca(perfis, scenario),
            "summary_sentence": _frase(scenario, perfis, material.unit),
        }

    padrao = regras_produto.parametros_efetivos(pop.parameters.get(material_id))[1]

    def origem(name: str) -> dict:
        o = origins.get(name, {})
        # O motor já entrega o valor "plano" (Decimal em texto, inteiro como inteiro). σLT e R vazios
        # usam o padrão do Agro MRO (regras_produto): a origem diz isso.
        fonte = padrao.get(name) if o.get("value") is not None and name in padrao else o.get("source")
        return {"value": o.get("value"), "source": fonte, "availability": o.get("availability")}

    fisica = {name: _campo(perfis["engine"]["fields"][name]) for name in FISICA}
    fisica["annualized_consumption"] = {"value": numero(r["annualized_consumption"]),
                                        "state": "available" if r["annualized_consumption"] is not None else "unavailable",
                                        "reason": None if r["annualized_consumption"] is not None else "movements_insufficient",
                                        "rule": "R04", "source": "approved_v3_result"}

    return {
        "version": VERSAO,
        "mode": "read_only",
        "identity": {**context.identity, "description": material.short_description,
                     # Mesmo SKU em outros locais do workspace (filtro "Local" da página).
                     "locations": [{"material_id": m.id, "location": m.location, "current": m.id == material_id}
                                   for m in sorted(pop.materials, key=lambda m: (m.location, m.id))
                                   if m.code == material.code]},
        "period": dict(context.period),
        "classes": {
            "abc": {"value": classes["abc_consumption"], "status": classes["status"], "reason": classes.get("reason"),
                    "source": "approved_v3_cohort", "customer_declared": view["declared"]["customer_abc"]},
            "pqr_output": {"value": classes["output_grade"], "frequency_year": numero(classes.get("output_frequency_year"))},
            "pqr_entry": {"value": classes["entry_grade"], "frequency_year": numero(classes.get("entry_frequency_year"))},
            "n_state": classes["n_state"],
            "xyz": {"value": view["effective"]["xyz"], "source": view["effective"]["xyz_source"],
                    "declared": view["declared"]["xyz"]},
            "purchasability": {"value": view["effective"]["purchasability"],
                               "source": view["effective"]["purchasability_source"],
                               "declared": view["declared"]["purchasability"]},
            "warnings": view["warnings"],
        },
        "parameters": {
            "lead_time_days": origem("lead_time_days"),
            "lead_time_std_dev": origem("lead_time_std_dev"),
            "review_period_days": origem("review_period_days"),
            "service_level": {"value": numero(service["effective_value"]), "status": service["status"],
                              "source": service["source"], "case": service["case"], "reason": service.get("reason"),
                              "matrix_version": service["matrix_version"], "simulated": simulated is not None,
                              "warnings": service["warnings"]},
            "quantity_policy": {"quantum": r["quantity_policy"]["quantum"], "nature": r["quantity_policy"]["nature"],
                                "state": r["quantity_policy"]["state"], "reason": r["quantity_policy"]["reason"],
                                "origin": r["quantity_policy"]["quantum_origin"]},
            "physical_only": physical_only,
            "physical_only_reason": r["reason"] if physical_only else None,
        },
        "trail": {
            "status": trail["status"], "reason": trail["reason"],
            "period": trail["analysis_period"], "visual_period": trail["visual_period"],
            # O motor formata com a escala da coluna (NUMERIC(18,4) → "30.0000"); mesmo valor, sem os zeros.
            "daily": [{"date": d["date"], "opening": _texto(d["opening_stock"]), "entries": _texto(d["entries"]),
                       "outputs": _texto(d["outputs"]), "closing": _texto(d["stock"]),
                       "official": _texto(d["official_stock"]), "state": d["state"], "reason": d["reason"]}
                      for d in trail["daily"]],
            "openings": {k: _texto(v) if k in ("declared", "inferred", "used") else v
                         for k, v in trail["openings"].items()},
            "warnings": trail["warnings"],
        },
        "scenarios": scenarios,
        "physical": {
            **fisica,
            "movement_counts": counts,
            "entry_interval_days": numero(Decimal(period_days) / counts["IN"]) if counts["IN"] else None,
        },
        "memory": {"mode": "read_only", "analysis_id": None,
                   "source_version": context.source_version,
                   "dependency_fingerprint": lineage.hash_value(deps)},
    }

