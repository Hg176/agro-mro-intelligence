"""Saúde dos dados: o que falta nos dados de cada posição para o cálculo sair completo.

Só leitura e SEM regra nova: cada causa é uma pré-condição que o motor V3 já aplica, conferida
nos mesmos dados que ele lê (sondagem de 18/12/2026 em massa sintética, um caso por causa):

- ``sem_dados_mestres``: posição criada só por movimento (sem linha no MD). Nada calcula.
- ``periodo_invalido``: falta a Data inicial ou a final do saldo, ou estão invertidas (D-04).
  prepare_analysis devolve indisponível e nada calcula.
- ``movimento_invalido``: o período está certo, mas há movimento que o motor recusa (quantidade,
  data, sentido ou tipo do ERP sem regra homologada). Nada calcula. Sem planilha: o conserto é
  na importação de movimentos.
- ``sem_preco``: preço médio vazio, zero ou negativo. Valor do estoque NC (vazio) ou zero; a ABC
  usa R$ 0,01 (padrão do sistema, decisão do Sander de 22/12/2026, app/services/regras_produto.py)
  e não trava mais o período. O aviso existe para o cliente corrigir no MD.
- ``sem_movimento``: nenhum movimento dentro do período. Consumo, ES/PP/EM NC; a ABC é D (sem
  movimentação) e não trava mais o período (mesma decisão).
- ``data_inicial_assumida`` (informativo): a Data inicial do saldo veio vazia e o cálculo usa a do
  movimento mais antigo do espaço (mesma decisão). Corrigir é opcional.
- ``sem_saldo_final``: saldo final vazio (``official_stock_missing``). Saldo, valor, cobertura e
  situação NC.
- ``sem_unidade``: sem passo de arredondamento (quantity_policy do motor: unidade fora de
  UN/PC/PECA/PEÇA e sem múltiplo de embalagem). ES/PP/EM aplicados NC
  (``quantity_quantum_missing``).
- ``sem_lead_time``: LT não informado (``fundamental_parameters_missing``). ES/PP/EM NC.
- ``historico_curto``: período do MD com menos dias que max(2, LT) (pré-condição 8.1 do
  CONTEXTO, ``history_shorter_than_lead_time``). ES/PP/EM NC.
- ``nivel_servico_zero`` (informativo, não é erro): o NS efetivo da posição é zero (ex.: sem saída
  no período, PQR S). O motor não calcula política com NS zero; não há o que corrigir na planilha.
- ``abc_travada`` (consequência, só na ficha): a ABC desta posição está travada por outra posição
  do mesmo período sem preço ou sem movimento.

A nota geral é a parte das posições com cálculo completo: situação do saldo avaliada (saldo, PP e
EM calculados), a mesma régua da Visão geral (``sem_calculo``).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from app.motor.approved_quantity import quantity_policy
from app.services import regras_produto

# Ordem de gravidade (o que trava mais vem antes).
CAUSAS = ("sem_dados_mestres", "periodo_invalido", "movimento_invalido", "sem_preco", "sem_movimento", "sem_saldo_final",
          "sem_unidade", "sem_lead_time", "historico_curto", "nivel_servico_zero", "data_inicial_assumida")
INFORMATIVAS = ("nivel_servico_zero", "data_inicial_assumida")
# Desde 22/12/2026 (regras_produto) nenhuma causa trava a ABC do período: sem preço usa R$ 0,01 e
# sem movimento é D. O mecanismo fica para o motor V3 original (abc_cohort_incomplete).
TRAVAM_ABC: tuple[str, ...] = ()
EXEMPLOS = 3
CAMPOS_DE_DATA = ("initial_stock_date", "final_stock_date")

# Campos do MD (ids de app.importacao.campos) que cada causa pede para preencher ou conferir na
# planilha de correção. Causa informativa não tem planilha.
CAMPOS_DA_CAUSA: dict[str, tuple[str, ...]] = {
    "sem_dados_mestres": ("short_description", "unit", "initial_stock_date", "final_stock",
                          "final_stock_date", "average_price", "lead_time_days"),
    "periodo_invalido": ("initial_stock_date", "final_stock_date"),
    "sem_preco": ("average_price",),
    "sem_movimento": ("initial_stock_date", "final_stock_date"),
    "sem_saldo_final": ("final_stock",),
    "sem_unidade": ("unit",),
    "sem_lead_time": ("lead_time_days",),
    "historico_curto": ("initial_stock_date", "lead_time_days"),
    "data_inicial_assumida": ("initial_stock_date",),
}
O_QUE_FALTA = {
    "sem_dados_mestres": "Posição sem Dados Mestres: preencha a linha inteira (descrição, unidade, datas, "
                         "saldo final, preço e lead time).",
    "periodo_invalido": "Data inicial ou final do saldo vazia, ou a final antes da inicial.",
    "sem_preco": "Preço médio vazio ou zero: a classificação ABC usa R$ 0,01 até você corrigir.",
    "sem_movimento": "Nenhum movimento no período. Confira as datas; se estiverem certas, importe os "
                     "movimentos do item.",
    "sem_saldo_final": "Falta o saldo final.",
    "sem_unidade": "Falta a unidade (UN ou PC). Itens em KG, L ou M ainda ficam sem ES, PP e EM.",
    "sem_lead_time": "Falta o lead time (dias, de 1 a 365).",
    "historico_curto": "O período tem menos dias que o lead time. Amplie o período (data inicial mais "
                       "antiga, com os movimentos) ou confira o lead time.",
    "data_inicial_assumida": "Data inicial do saldo vazia: o cálculo usa a data do movimento mais antigo. "
                             "Preencha se quiser outra data.",
}


def _periodo(lp) -> tuple[str, str] | None:
    p = lp.context.period
    return (p["start"], p["end"]) if p else None


def causas(lp) -> list[str]:
    """Causas da posição, na ordem de CAUSAS. Lê a leitura completa (antes de enxugar)."""
    if lp.master is None:
        return ["sem_dados_mestres"]
    master, parameter, material = lp.master, lp.parameter, lp.material
    achadas: set[str] = set()
    if not lp.context.available:
        de_data = any(i.get("field") in CAMPOS_DE_DATA for i in lp.context.issues)
        achadas.add("periodo_invalido" if de_data else "movimento_invalido")
    preco = master.average_price
    if preco is None or Decimal(preco) <= 0:
        achadas.add("sem_preco")
    if regras_produto.data_assumida(master):
        achadas.add("data_inicial_assumida")
    if master.final_stock is None:
        achadas.add("sem_saldo_final")
    multiplo = getattr(parameter, "package_multiple", None)
    if quantity_policy(package_multiple=multiplo, declared_unit=material.unit)["state"] != "resolved":
        achadas.add("sem_unidade")
    lt = getattr(parameter, "lead_time_days", None)
    if lt is None:
        achadas.add("sem_lead_time")
    if lp.context.available:
        periodo = _periodo(lp)
        if not lp.context.movements:
            achadas.add("sem_movimento")
        elif lt is not None and periodo is not None:
            dias = (date.fromisoformat(periodo[1]) - date.fromisoformat(periodo[0])).days + 1
            if dias < max(2, lt):
                achadas.add("historico_curto")
        efetivo = (lp.service or {}).get("effective_value")
        if efetivo is not None and Decimal(str(efetivo)) == 0:
            achadas.add("nivel_servico_zero")
    return [c for c in CAUSAS if c in achadas]


def da_posicao(lp) -> dict[str, Any]:
    """Para a ficha: as causas da posição e se a ABC dela está travada pelo período."""
    lista = causas(lp)
    return {"causas": lista, "abc_travada": _travada_por_outra(lp, lista)}


def _travada_por_outra(lp, lista: list[str]) -> bool:
    """ABC travada pelo período por OUTRA posição (a que não tem preço ou movimento também fica
    com a ABC travada, mas a causa dela já aparece como sem_preco/sem_movimento)."""
    return ((lp.classes or {}).get("reason") == "abc_cohort_incomplete"
            and not any(c in TRAVAM_ABC for c in lista))


def montar(leituras: list) -> dict[str, Any]:
    """Parte ``saude`` do cache. Cada leitura traz ``causas`` (preenchidas antes de enxugar).

    ``material_ids`` de cada pendência servem só à planilha de correção (a rota tira da resposta)."""
    total = len(leituras)
    completas = sum(lp.situacao.get("code") != "not_evaluated" for lp in leituras)
    por_causa: dict[str, list] = {c: [] for c in CAUSAS}
    for lp in leituras:
        for c in lp.causas:
            por_causa[c].append(lp)
    travadas = [lp for lp in leituras if _travada_por_outra(lp, lp.causas)]
    pendencias = []
    for causa in CAUSAS:
        lps = por_causa[causa]
        if not lps:
            continue
        ordem = sorted(lps, key=lambda lp: (lp.material.code, lp.material.location))
        item: dict[str, Any] = {
            "causa": causa,
            "tipo": "informativa" if causa in INFORMATIVAS else "corrigir",
            "posicoes": len(lps),
            "travam_abc": None,
            "exemplos": [{"code": lp.material.code, "location": lp.material.location,
                          "material_id": lp.material.id} for lp in ordem[:EXEMPLOS]],
            "material_ids": [lp.material.id for lp in ordem],
        }
        if causa in TRAVAM_ABC:
            periodos = {_periodo(lp) for lp in lps} - {None}
            item["travam_abc"] = sum(1 for lp in travadas if _periodo(lp) in periodos)
        pendencias.append(item)
    return {"posicoes": total, "completas": completas, "travadas_abc": len(travadas), "pendencias": pendencias}
