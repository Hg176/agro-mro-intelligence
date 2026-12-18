"""Leitura única por posição (SKU + Local): a mesma base para a ficha e para a Visão geral.

RB-LEI-03: o indicador da Visão geral e a ficha não podem trocar de base. Por isso os dois usam
``ler_posicao``: prepare_analysis → classes da coorte (já na população) → NS → calculate_approved no
cenário SALVO da posição (selected_scenario; ausente = precedência aprovada do motor, o Motor
Agro MRO) → project_sheet (I03). Daqui saem os campos com estado/valor/motivo, a situação do saldo
(AM-EST-001 / AM-REP-001 / AM-EST-002, como a análise) e os sinais de controle.

Sinais: mesmos predicados de approved_dashboard.signals do protótipo (6b83059, linhas 90-116). Um
sinal só é avaliado quando os campos de que depende estão disponíveis; não avaliado não conta como
normal. AM-DAD-001 e AM-DAD-002 ficam não avaliados (contrato pendente no protótipo).

Nenhuma fórmula nova: só chamadas ao motor e projeções portadas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.motor.analysis_context import AnalysisContext, prepare_analysis
from app.motor.approved_material_sheet import FIELD_RULES, project_sheet
from app.services.analise_material import (
    CENARIOS,
    NOME_CENARIO,
    _calcular,
    _dec,
    _dependencias,
    _disponivel,
    _servico,
    _situacao,
)

VERSAO = "agro-mro-leitura-posicoes-1.0.0"

# approved_dashboard.STANDARD_CASES / control_rules.STANDARD_CASES do protótipo: código → gravidade.
CASOS = {
    "AM-EST-001": "critical",
    "AM-REP-001": "high",
    "AM-EST-002": "medium",
    "AM-DAD-001": "medium",
    "AM-DAD-002": "medium",
    "AM-COB-001": "medium",
    "AM-GIR-001": "low",
    "AM-PAR-001": "info",
}
GRAVIDADE = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
PENDENTES_DE_CONTRATO = ("AM-DAD-001", "AM-DAD-002")


@dataclass
class LeituraPosicao:
    material: Any
    master: Any
    parameter: Any
    classes: dict
    perfil: dict
    context: AnalysisContext
    disponivel: bool
    fields: dict
    situacao: dict
    sinais: list[dict] = field(default_factory=list)
    service: dict | None = None
    read: Any = None
    sheet: dict | None = None
    physical_only: bool = False
    # Causas da Saúde dos dados (app.services.saude_dados), preenchidas no cálculo da Visão geral.
    causas: list[str] = field(default_factory=list)

    @property
    def material_id(self) -> int:
        return self.material.id

    def sinal(self, codigo: str) -> dict:
        return next(s for s in self.sinais if s["code"] == codigo)

    @property
    def gravidade(self) -> int:
        """Menor gravidade entre os sinais ativos (5 = nenhum ativo)."""
        return min((GRAVIDADE[s["severity"]] for s in self.sinais if s["active"] is True), default=5)


def perfil_salvo(parameter) -> dict:
    salvo = getattr(parameter, "selected_scenario", None)
    if salvo in CENARIOS:
        return {"value": salvo, "name": NOME_CENARIO[salvo], "source": "planning_parameter", "reason": None}
    # Ausente (ou valor que não é perfil): lê no Motor, e a origem diz que é o padrão de leitura.
    return {"value": "engine", "name": NOME_CENARIO["engine"], "source": "reading_default",
            "reason": "saved_profile_missing" if salvo is None else "saved_profile_unknown"}


def _campos_indisponiveis(motivo: str) -> dict:
    return {nome: {"value": None, "state": "unavailable", "reason": motivo, "rule": regra, "source": None}
            for nome, regra in FIELD_RULES.items()}


def sinais(fields: dict, parameter) -> list[dict]:
    """approved_dashboard.signals do protótipo, sem as preferências do cliente (ainda não portadas)."""
    def valor(nome: str) -> Decimal | None:
        return _dec(fields[nome]["value"]) if _disponivel(fields[nome]) else None

    q, pp, em = valor("stock_quantity"), valor("reorder_point"), valor("maximum_stock")
    cobertura, giro = valor("coverage_days"), valor("turnover")
    saldo_ok = q is not None
    manuais = ("manual_safety_stock", "manual_reorder_point", "manual_maximum_stock")
    checagens = {
        "AM-EST-001": (saldo_ok, saldo_ok and q < 0),
        "AM-REP-001": (saldo_ok and (q < 0 or pp is not None), saldo_ok and q >= 0 and pp is not None and q < pp),
        "AM-EST-002": (saldo_ok and em is not None, saldo_ok and em is not None and q > em),
        "AM-COB-001": (cobertura is not None, cobertura is not None and cobertura > 365),
        "AM-GIR-001": (giro is not None, giro is not None and giro <= 0),
        "AM-PAR-001": (parameter is not None,
                       parameter is not None and any(getattr(parameter, k, None) is not None for k in manuais)),
    }
    out = []
    for codigo, gravidade in CASOS.items():
        conhecido, ativo = checagens.get(codigo, (False, False))
        out.append({"code": codigo, "severity": gravidade, "state": "evaluated" if conhecido else "not_evaluated",
                    "active": bool(ativo) if conhecido else None,
                    "reason": None if conhecido else ("contract_decision_pending" if codigo in PENDENTES_DE_CONTRATO
                                                      else "required_field_unavailable")})
    return out


def ler_posicao(pop, material) -> LeituraPosicao:
    master = pop.masters.get(material.id)
    parameter = pop.parameters.get(material.id)
    classes = pop.classes[material.id]
    perfil = perfil_salvo(parameter)
    context = prepare_analysis(material, master, pop.grouped[material.id], parameter)
    if not context.available:
        campos = _campos_indisponiveis("analysis_unavailable")
        return LeituraPosicao(material, master, parameter, classes, perfil, context, False, campos,
                              {"code": "not_evaluated", "reason": "analysis_unavailable"}, sinais(campos, parameter))
    service = _servico(parameter, master, classes, None, pop.matriz)
    read, physical_only = _calcular(context, material, master, parameter, classes, service,
                                    _dependencias(pop, material), perfil["value"], None)
    sheet = project_sheet(read, {"short_description": material.short_description})
    campos = sheet["fields"]
    return LeituraPosicao(material, master, parameter, classes, perfil, context, True, campos, _situacao(campos),
                          sinais(campos, parameter), service, read, sheet, physical_only)


def ler_posicoes(pop) -> list[LeituraPosicao]:
    """Uma leitura por posição da população inteira (classes já calculadas na coorte toda)."""
    return [ler_posicao(pop, m) for m in pop.materials]
