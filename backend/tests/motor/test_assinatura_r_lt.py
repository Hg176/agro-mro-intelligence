"""Decisão 5 do B2: LT e R sem valor inventado em calculate_approved.

- lead_time_days: obrigatório (keyword-only, sem padrão). physical_only=True aceita None.
- review_period_days: padrão None (R ausente continua ausente).
- selected_scenario continua "engine" (precedência aprovada).
Sem R: EM-02 (Agro MRO) e o EM Motor (Q(LT) + Q(R)) ficam sem valor e o EM escolhido cai
no Tradicional (R17). Os motivos abaixo são os que o código original devolve (medido no 6b83059).
"""

from __future__ import annotations

import inspect
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace as Row

import pytest

from app.motor.approved_inventory import calculate_approved

START = date(2026, 1, 1)
END = date(2026, 1, 12)


def _moves() -> list[Row]:
    # Mesma série de controlled() em test_approved_math_p3.py (6b83059).
    return [Row(occurred_on=START + timedelta(days=i), direction="OUT", quantity=Decimal(q))
            for i, q in enumerate((2, 0, 4, 0, 6, 0, 2, 0, 4, 0, 6, 0)) if q]


def _kw(**over):
    kw = dict(period_start=START, as_of=END, official_stock=100, declared_average_price=Decimal("1.25"),
              lead_time_days=2, lead_time_std_dev=1, service_level=Decimal(".975"), quantity_nature="inteiro")
    kw.update(over)
    return kw


def _row(result, family, key):
    return next(m for m in result["calculation_methods"][family] if m["key"] == key)


def test_assinatura_lead_time_obrigatorio_e_review_period_none() -> None:
    params = inspect.signature(calculate_approved).parameters
    lt = params["lead_time_days"]
    assert lt.kind is inspect.Parameter.KEYWORD_ONLY and lt.default is inspect.Parameter.empty
    assert params["review_period_days"].default is None
    assert params["selected_scenario"].default == "engine"
    # Nenhum outro parâmetro ficou obrigatório.
    obrigatorios = [n for n, p in params.items() if p.default is inspect.Parameter.empty]
    assert obrigatorios == ["movements", "period_start", "as_of", "lead_time_days"]


def test_sem_lead_time_days_da_type_error() -> None:
    kw = _kw()
    del kw["lead_time_days"]
    with pytest.raises(TypeError, match="lead_time_days"):
        calculate_approved(_moves(), **kw)


def test_physical_only_continua_aceitando_lead_time_none() -> None:
    r = calculate_approved(_moves(), **_kw(lead_time_days=None, service_level=None, physical_only=True,
                                           selected_scenario=None))
    assert r["physical_only"] is True
    assert r["reason"] == "fundamental_parameters_missing"
    assert r["lead_time_demand"] is None
    assert r["outgoing_quantity"] == 24.0


def test_physical_only_sem_lead_time_days_tambem_da_type_error() -> None:
    kw = _kw(physical_only=True)
    del kw["lead_time_days"]
    with pytest.raises(TypeError, match="lead_time_days"):
        calculate_approved(_moves(), **kw)


def test_sem_review_period_em_motor_sem_valor_e_escolhido_cai_no_tradicional() -> None:
    r = calculate_approved(_moves(), **_kw())  # review_period_days omitido = None
    engine = _row(r, "maximum_stock", "engine")
    agro = _row(r, "maximum_stock", "agro_mro")
    trad = _row(r, "maximum_stock", "traditional")
    assert engine["value"] is None and not engine["available"]
    assert engine["reason"] == "complete_lead_or_review_window_missing"
    assert agro["value"] is None and agro["reason"] == "review_period_missing"
    assert trad["value"] == 8.0
    assert r["selected_sources"]["maximum_stock"] == "traditional"
    assert r["maximum_stock"] == 8.0
    assert all(m["reason"] == "review_period_missing" for m in r["additional_maximum_methods"])


def test_com_review_period_o_em_motor_tem_valor() -> None:
    r = calculate_approved(_moves(), **_kw(review_period_days=3))
    assert _row(r, "maximum_stock", "engine")["value"] == 16.0
    assert r["selected_sources"]["maximum_stock"] == "engine"


def test_lead_time_fora_do_dominio_continua_recusado() -> None:
    for lt in (0, 366, 1.5, True, None):
        with pytest.raises(ValueError, match="lead time"):
            calculate_approved(_moves(), **_kw(lead_time_days=lt))
