"""Regras do produto sobre o motor V3 (decisões do Sander, 22/12/2026).

Registro: docs/referencia/decisoes/2026-12-22-bateria-top10.md. O motor em app/motor continua o
V3 original (é o que o Golden Master testa); estas regras entram na leitura do espaço:

- Posição com período e sem movimento no período: classe D na ABC (N se for item novo), sem
  travar a ABC das outras posições do mesmo período.
- Preço médio vazio ou zero: a ABC usa R$ 0,01 (padrão do sistema). O preço do MD não muda (o
  valor do estoque continua com o preço informado) e a Saúde dos dados avisa.
- Data inicial do saldo vazia (com a data final preenchida): a data do movimento mais antigo do
  espaço, a mesma para todas as posições (a ABC agrupa as posições pelo mesmo período). O MD não
  muda; a ficha e a Saúde dos dados mostram que a data foi assumida.
- Variação do prazo (σLT) vazia: 5% do lead time. Revisão (R) vazia: 30 dias. Valor informado
  (Dados Mestres ou parâmetro) prevalece.

Sem limite de 12 meses no período: o motor usa o período que vier. Trabalhar com 12 meses é uma
boa prática que o Agro MRO recomenda ao cliente, não uma trava.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from app.motor.analysis_context import digest, prepare_analysis
from app.motor.approved_classifications import VERSION as VERSAO_CLASSIFICACAO
from app.motor.approved_classifications import classify_approved, consumption_evidence
from app.motor.classifications import is_new_item, pqr_frequency

CUSTO_PADRAO_ABC = Decimal("0.01")
REVISAO_PADRAO_DIAS = 30
FRACAO_SIGMA_LT = Decimal("0.05")
ORIGEM_PADRAO = "agro_mro_default"
ORIGEM_DATA_ASSUMIDA = "oldest_movement"


class _MDComPrecoPadrao:
    """MD só para a ABC: preço vazio ou zero vira R$ 0,01. O resto delega à linha original."""

    def __init__(self, md: Any):
        self._md = md
        self.average_price = CUSTO_PADRAO_ABC

    def __getattr__(self, nome: str) -> Any:
        return getattr(self._md, nome)


def sem_preco(md: Any) -> bool:
    preco = getattr(md, "average_price", None)
    return preco is None or Decimal(preco) == 0


class MDComDataAssumida:
    """Dados Mestres de leitura com a Data inicial do saldo assumida. Não é a linha do banco (nada
    é gravado): delega todo o resto à linha original."""

    def __init__(self, md: Any, inicio: date):
        self._md = md
        self.initial_stock_date = inicio
        self.initial_stock_date_source = ORIGEM_DATA_ASSUMIDA

    def __getattr__(self, nome: str) -> Any:
        return getattr(self._md, nome)


def data_assumida(md: Any) -> bool:
    return getattr(md, "initial_stock_date_source", None) == ORIGEM_DATA_ASSUMIDA


def com_datas_assumidas(masters: dict, mais_antigo: date | None) -> dict:
    """Troca, só na leitura, o MD sem Data inicial (e com Data final) pelo MD com a data do
    movimento mais antigo do espaço. Sem movimento no espaço: fica como está (período NC)."""
    if mais_antigo is None:
        return masters
    return {mid: MDComDataAssumida(md, mais_antigo)
            if md is not None and md.initial_stock_date is None and md.final_stock_date is not None else md
            for mid, md in masters.items()}


def sigma_lt_padrao(lead_time_days: int | None) -> Decimal | None:
    """5% do LT, sem zeros à direita (LT 30 → 1.5; LT 20 → 1; nunca em notação 1E+1)."""
    if lead_time_days is None:
        return None
    valor = Decimal(lead_time_days) * FRACAO_SIGMA_LT
    return valor.quantize(Decimal(1)) if valor == valor.to_integral_value() else valor.normalize()


def parametros_efetivos(parameter: Any) -> tuple[dict, dict]:
    """σLT e R efetivos e de onde vieram ("planning_parameter" ou o padrão do Agro MRO)."""
    lt = getattr(parameter, "lead_time_days", None)
    valores, origens = {}, {}
    sigma = getattr(parameter, "lead_time_std_dev", None)
    if sigma is None and lt is not None:
        valores["lead_time_std_dev"], origens["lead_time_std_dev"] = sigma_lt_padrao(lt), ORIGEM_PADRAO
    else:
        valores["lead_time_std_dev"] = sigma
    revisao = getattr(parameter, "review_period_days", None)
    if revisao is None:
        valores["review_period_days"], origens["review_period_days"] = REVISAO_PADRAO_DIAS, ORIGEM_PADRAO
    else:
        valores["review_period_days"] = revisao
    return valores, origens


def classificar(materials: list, masters: dict, grouped: dict, settings: dict) -> dict:
    """ABC/PQR da população com as regras do produto, sem mudar o motor V3 (app/motor, conferido
    por sha256 contra o protótipo e pelo Golden Master).

    - Preço vazio ou zero: o motor recebe R$ 0,01 (cost_source = "system_default").
    - Sem movimento no período: a posição sai da chamada do motor (lá ela travaria a coorte) e
      recebe aqui o resultado que o V3 dá a um consumo zero: ABC D (``approved_abc``: valor 0 = D;
      N se o item é novo pela mesma regra de idade) e PQR pela mesma ``pqr_frequency`` com zero
      entradas e saídas. Um item de valor zero não muda o Pareto das outras posições, então as
      classes delas são as mesmas que sairiam com ele dentro.
    """
    masters_abc = {mid: _MDComPrecoPadrao(md) if md is not None and sem_preco(md) else md
                   for mid, md in masters.items()}
    contextos = {m.id: prepare_analysis(m, masters_abc.get(m.id), grouped.get(m.id, [])) for m in materials}
    parados = {m.id for m in materials if contextos[m.id].available and not contextos[m.id].movements}
    no_motor = [m for m in materials if m.id not in parados]
    classes = classify_approved(no_motor, masters_abc, grouped, settings) if no_motor else {}
    for mid, r in classes.items():
        if r.get("status") == "available" and sem_preco(masters.get(mid)):
            r["cost_source"] = "system_default"
    for m in materials:
        if m.id not in parados:
            continue
        ctx, md = contextos[m.id], masters_abc[m.id]
        inicio, fim = date.fromisoformat(ctx.period["start"]), date.fromisoformat(ctx.period["end"])
        dias = (fim - inicio).days + 1
        evidencia = consumption_evidence(ctx)
        registrado = None if evidencia else md.registered_on
        r = {"classification_version": VERSAO_CLASSIFICACAO, "status": "available", "reason": None,
             "analysis_context": ctx.metadata(), "n_evidence_ids": [mv.id for mv in evidencia],
             "n_historical_evidence": [],
             "n_state": "released_by_consumption" if evidencia else "age_policy_without_consumption_evidence",
             "cost_source": "system_default" if sem_preco(masters.get(m.id)) else "master_accounting",
             "product_rule": "no_movement_class_d"}
        r.update(pqr_frequency(entries=0, outputs=0, window_days=dias, registered_on=registrado, as_of=fim,
                               entry_q=settings["pqr_entry_q"], entry_p=settings["pqr_entry_p"],
                               output_q=settings["pqr_output_q"], output_p=settings["pqr_output_p"],
                               new_item_days=settings["new_item_days"]))
        r["classification_version"] = VERSAO_CLASSIFICACAO
        r.update(abc_consumption="N" if is_new_item(registrado, fim, settings["new_item_days"]) else "D",
                 abc_daily_value=0.0, cumulative_share=None,
                 cohort_period={"start": ctx.period["start"], "end": ctx.period["end"]})
        classes[m.id] = r
    # Coorte por período (todas as posições com o mesmo período, inclusive as sem movimento) e uma
    # impressão digital que muda junto com as regras do produto.
    coortes: dict[tuple, list] = {}
    for m in materials:
        p = contextos[m.id].period
        if p:
            coortes.setdefault((p["start"], p["end"]), []).append(m.id)
    versao = digest({"v3": {k: v.get("cohort_version") for k, v in classes.items() if k not in parados},
                     "sem_movimento_d": sorted(parados), "custo_padrao": str(CUSTO_PADRAO_ABC),
                     "contextos": {k: c.source_version for k, c in contextos.items()}})
    tamanho = sum(1 for r in classes.values() if r.get("status") == "available")
    for m in materials:
        r = classes[m.id]
        p = contextos[m.id].period
        if p:
            membros = coortes[(p["start"], p["end"])]
            r.update(cohort_period={"start": p["start"], "end": p["end"]}, cohort_members=membros,
                     cohort_status="eligible" if r.get("reason") != "abc_cohort_incomplete" else "incomplete")
        r.update(cohort_version=versao, cohort_size=tamanho, excluded_positions=len(materials) - tamanho)
    return classes
