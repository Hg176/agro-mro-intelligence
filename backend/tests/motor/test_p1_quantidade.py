"""P-1: contrato de quantidade D-14/V3 (app.motor.approved_quantity).

Portado de test_approved_math_p3.py do protótipo (6b83059), sem mudar valor esperado:
- test_quantity_priority_and_exact_upward_application (linhas 131-136 do original).
Os casos de manual_warning abaixo são NOVOS do B2 (o protótipo só cobre manual_warning
indiretamente, via calculate_approved): valores derivados à mão da regra D-14.
"""

from decimal import Decimal

import pytest

from app.motor.approved_quantity import apply_quantity, decimal_value, manual_warning, quantity_policy


# --- portado: test_approved_math_p3.py:131-136 ---------------------------------------
@pytest.mark.parametrize('nature,step,multiple,q', [('inteiro',None,None,'1'),('fracionavel','.25',None,'.25'),('inteiro',None,'2.5','2.5'),(None,None,None,None)])
def test_quantity_priority_and_exact_upward_application(nature,step,multiple,q):
    p=quantity_policy(nature=nature,fractional_step=step,package_multiple=multiple)
    assert (Decimal(p['quantum']) if p['quantum'] else None)==(Decimal(q) if q else None)
    assert apply_quantity(Decimal('2.01'),p)==({'1':3,'.25':2.25,'2.5':2.5}.get(q))
    assert apply_quantity(-1,p)==(0 if q else None)


# --- novos do B2 (regra D-14, CONTEXTO §8.5) -----------------------------------------
@pytest.mark.parametrize("unit", ["UN", "PC", "PECA", "PEÇA", " un "])
def test_novo_unidade_inteira_declarada_vira_quantum_1(unit):
    p = quantity_policy(declared_unit=unit)
    assert (p["nature"], p["nature_origin"], p["quantum"], p["quantum_origin"]) == (
        "inteiro", "declared_unit_mapping", "1", "integer_nature")


def test_novo_sem_unidade_e_sem_natureza_fica_sem_quantum():
    p = quantity_policy(declared_unit="KG")
    assert (p["quantum"], p["state"], p["reason"]) == (None, "unavailable", "quantity_quantum_missing")


@pytest.mark.parametrize("value,quantum,expected", [
    (None, "1", None),
    (Decimal("2"), None, "manual_preserved_quantum_missing"),
    (Decimal("1.25"), "1", "manual_preserved_quantum_incompatible"),
    (Decimal("2"), "1", None),
    (Decimal("0"), "1", None),
    (Decimal("5"), "2.5", None),
])
def test_novo_manual_warning(value, quantum, expected):
    assert manual_warning(value, {"quantum": quantum}) == expected


@pytest.mark.parametrize("raw,expected", [
    (None, None), (True, None), ("NaN", None), ("Infinity", None), ("abc", None),
    ("1.50", Decimal("1.50")), (0, Decimal("0")),
])
def test_novo_decimal_value_ausente_nao_vira_zero(raw, expected):
    result = decimal_value(raw)
    assert result == expected and (result is None) == (expected is None)
