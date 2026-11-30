"""P-5: ES, PP, EM, quantum e cenários (app.motor.approved_inventory).

Portado de backend/tests/test_approved_math_p3.py (6b83059), linhas 23-129 e 137-177, SEM MUDAR
VALOR ESPERADO. Já portados antes: 131-136 (P-1), 179-186 (P-4), 189-236 (P-3).
Sem pytest.approx (regra do B2):
- linha 57 (raw_value de 14 métodos): passa a usar tolerancia_e41(), a regra que o E41 declara
  no fixture para raw_value. Medido no código original: 5 dos 14 valores diferem do oráculo
  escrito à mão em até 2e-15, então a igualdade exata não vale contra esse oráculo.
  O valor exato (bit a bit) do original fica travado pelo Golden Master V3 (caso p3_controlado).
- linhas 67 e 70: igualdade exata (medido: vale no original com o mesmo valor esperado).
"""
from datetime import date, timedelta
from decimal import Decimal
from math import ceil, sqrt
from types import SimpleNamespace as Row

import pytest

from app.motor.approved_inventory import calculate_approved, poisson_quantile
from app.motor.approved_quantity import quantity_policy
from tests.motor.e41 import tolerancia_e41


def controlled(**overrides):
    start = date(2026, 1, 1)
    moves = [Row(occurred_on=start+timedelta(days=i), direction='OUT', quantity=Decimal(q), unit_price=99)
             for i, q in enumerate((2,0,4,0,6,0,2,0,4,0,6,0)) if q]
    moves.append(Row(occurred_on=start, direction='IN', quantity=Decimal(3), unit_price=999))
    kwargs = dict(period_start=start, as_of=date(2026,1,12), opening_stock=120, official_stock=100,
                  declared_average_price=Decimal('1.25'), lead_time_days=2, review_period_days=3,
                  lead_time_std_dev=1, service_level=Decimal('.975'), quantity_nature='inteiro',
                  protection_safety_stock=7, protection_horizon_days=5, protection_reference='Fictitious H=5 oracle')
    kwargs.update(overrides)
    return calculate_approved(moves, **kwargs)


def rows(result, family):
    source = result['additional_maximum_methods'] if family == 'additional' else result['calculation_methods'][family]
    return {r['key']:r for r in source}


Z = 1.959963984540054
SIGMA = 8/sqrt(11)
@pytest.mark.parametrize('family,key,expected', [
    ('safety_stock','inverse_normal',2+Z*SIGMA),
    ('safety_stock','tmea',(2+Z*SIGMA)*2/(2+Z)),
    ('safety_stock','root_traditional',Z*sqrt(128/11+4)),
    ('safety_stock','factor_traditional',Z*SIGMA*sqrt(2)),
    ('safety_stock','engine',2),
    ('reorder_point','traditional',6),('reorder_point','engine',6),
    ('maximum_stock','traditional',8),('maximum_stock','agro_mro',2+2*(5+Z)),
    ('maximum_stock','engine',16),
    ('additional','periodic_es',17),('additional','normal_fixed',10+Z*SIGMA*sqrt(5)),
    ('additional','normal_variable',10+Z*sqrt(320/11+4)),('additional','poisson_unit',17),
])
def test_independent_formula_oracles(family, key, expected):
    value = rows(controlled(), family)[key]
    assert tolerancia_e41(expected, value['raw_value'])  # original: pytest.approx(expected, abs=1e-10, rel=1e-12)
    assert value['value'] == ceil(expected)
    assert value['applicability'] == 'not_evaluated'


def test_official_balance_accounting_price_daily_mean_and_annual_turnover():
    r = controlled()
    assert (r['stock_quantity'],r['inferred_opening'],r['opening_declared']) == (100,121,120)
    assert (r['reconstructed_final_from_declared'],r['reconciliation_delta']) == (99,-1)
    assert r['stock_value'] == 125  # IN price 999 must not replace MD price 1.25
    assert r['average_stock'] == 1336/12  # original: pytest.approx(1336/12, abs=1e-10); igualdade exata vale
    assert r['turnover'] == 6.56
    assert r['average_daily_consumption'] == 2
    assert r['daily_demand_std_dev'] == SIGMA  # original: pytest.approx(SIGMA, abs=1e-10); igualdade exata vale
    assert r['tmea_days'] == 2 and r['observation_days'] == 12


@pytest.mark.parametrize('final,cost,value', [(0,2,0),(None,2,None),(10,0,0),(10,None,None),(10,-1,None)])
def test_absence_zero_and_accounting_value(final,cost,value):
    r=controlled(official_stock=final,declared_average_price=cost)
    assert r['stock_quantity']==final and r['stock_value']==value


def test_zero_service_preserves_manual_and_physical_without_inverse_normal():
    r=controlled(service_level=0,manual_safety_stock=0,manual_reorder_point=0,manual_maximum_stock=0)
    assert r['service_factor'] is None and r['reason']=='service_level_zero'
    assert (r['safety_stock'],r['reorder_point'],r['maximum_stock']) == (0,0,0)
    assert r['stock_value']==125
    assert all(v['raw_value'] is None for v in r['additional_maximum_methods'])


def test_half_service_is_legitimate_zero_z_and_deviation_missing_differs_from_zero():
    r=controlled(service_level='.5',lead_time_std_dev=0)
    assert r['service_factor']==0
    assert rows(r,'safety_stock')['root_traditional']['value']==0
    absent=controlled(lead_time_std_dev=None)
    assert rows(absent,'safety_stock')['root_traditional']['value'] is None
    assert rows(absent,'maximum_stock')['agro_mro']['value'] is None
    assert rows(absent,'additional')['normal_fixed']['available']


def test_manual_exact_conflict_and_scenarios_exclude_comparison_and_manual():
    r=controlled(manual_maximum_stock=Decimal('1.25'),selected_scenario='conservative')
    assert r['maximum_selected']==1.25 and r['maximum_stock'] is None and r['manual_conflict']
    assert r['manual_warnings']['maximum_stock']=='manual_preserved_quantum_incompatible'
    a=controlled(protection_safety_stock=7000,selected_scenario='conservative')
    b=controlled(protection_safety_stock=7,selected_scenario='conservative')
    assert a['scenarios']==b['scenarios']
    maxima=rows(a,'maximum_stock')
    assert a['scenarios']['conservative']['maximum_stock']==ceil(sum(maxima[k]['value'] for k in ('traditional','agro_mro','engine'))/3)


@pytest.mark.parametrize('changes', [{'protection_horizon_days':6},{'protection_reference':None},{'protection_safety_stock':None}])
def test_periodic_es_requires_matching_horizon_and_reference(changes):
    r=controlled(**changes)
    assert rows(r,'additional')['periodic_es']['value'] is None
    assert rows(r,'additional')['normal_fixed']['available']


def test_poisson_count_guard_capacity_and_zero_without_capping():
    assert poisson_quantile(10,.975)==17  # independent CDF(16)=.972958, CDF(17)=.985722
    assert poisson_quantile(0,.975)==0
    assert poisson_quantile(2000,.99) is None
    r=controlled(quantity_nature='fracionavel',fractional_step='.1')
    assert rows(r,'additional')['poisson_unit']['raw_value'] is None


def test_unknown_quantity_keeps_raw_and_does_not_assume_material_unit():
    r=controlled(quantity_nature=None)
    assert rows(r,'safety_stock')['inverse_normal']['raw_value'] is not None
    assert r['maximum_stock'] is None and r['reason']=='quantity_quantum_missing'
    assert controlled(quantity_nature=None,declared_unit='UN')['quantity_policy']['quantum']=='1'



def test_fractional_windows_do_not_round_binary_residue_to_extra_lot():
    moves=[Row(occurred_on=date(2026,1,i+1),direction='OUT',quantity=Decimal(q)) for i,q in enumerate(('.1','.2','.1','.2'))]
    r=calculate_approved(moves,period_start=date(2026,1,1),as_of=date(2026,1,4),lead_time_days=2,
        review_period_days=2,service_level='.95',lead_time_std_dev=0,quantity_nature='fracionavel',fractional_step='.1')
    assert rows(r,'reorder_point')['engine']['raw_value']==.3
    assert r['reorder_point']==.3 and r['maximum_stock']==.6


def test_empty_unknown_source_is_not_zero_demand_but_declared_complete_can_be():
    kw=dict(period_start=date(2026,1,1),as_of=date(2026,1,12),official_stock=10,declared_average_price=2,
            lead_time_days=2,review_period_days=3,service_level='.95',quantity_nature='inteiro',lead_time_std_dev=0)
    a=calculate_approved([],**kw)
    assert a['average_daily_consumption'] is None and a['average_stock'] is None and a['stock_value']==20
    b=calculate_approved([],**kw,source_complete=True)
    assert b['average_daily_consumption']==0 and b['average_stock']==10
    assert b['source_completeness']=='customer_declared_not_independently_proven'
    assert rows(b,'additional')['poisson_unit']['value']==0


def test_short_history_and_review_window_are_distinct_guards():
    r=controlled(lead_time_days=13)
    assert r['reason']=='history_shorter_than_lead_time'
    r=controlled(review_period_days=13)
    assert rows(r,'maximum_stock')['engine']['value'] is None
    assert r['selected_sources']['maximum_stock']=='traditional'


def test_absent_review_preserves_only_methods_with_sufficient_inputs():
    r=controlled(review_period_days=None)
    assert r['reorder_point']==6
    assert rows(r,'maximum_stock')['traditional']['value']==8
    assert rows(r,'maximum_stock')['agro_mro']['reason']=='review_period_missing'
    assert all(not m['available'] and m['reason']=='review_period_missing' for m in r['additional_maximum_methods'])


@pytest.mark.parametrize('service', [-1,'.49',1,'NaN','Infinity',True])
def test_invalid_service_never_becomes_default(service):
    with pytest.raises(ValueError): controlled(service_level=service)

