"""Análise do material: Trilha (I05), projeção da ficha (I03) e os 4 perfis, sem banco.

Portados de testar_motor.py do Laboratório de Planejamento R01 SEM MUDAR VALOR ESPERADO, chamando
o motor direto (massa_lab.calcular repete lab._calculate). Ficaram de fora só os testes do próprio
laboratório: 05 (Comprabilidade não entra no cálculo do lab), 16 (contrato Pydantic de entrada),
19 (guarda de origem HTTP) e 20 (integridade dos arquivos do zip). Os esperados da matriz PAY por
perfil vêm do prompt da análise do material (30/11/2026), conferidos no motor portado.
"""
from datetime import date
from decimal import Decimal

import pytest

from app.motor import approved_material_sheet as sheet
from app.motor import lineage
from app.motor.approved_temporal import build_temporal
from tests.motor.massa_lab import calcular, politica

CENARIOS = ('engine', 'conservative', 'protection', 'risk')


def metodo(d, family, key):
    return next(row for row in d['raw']['calculation_methods'][family] if row['key'] == key)


# --- Perfis (cenários) -------------------------------------------------------------------------

def test_01_matriz_referencia():
    d = calcular()
    assert d['service']['effective_value'] == .839
    assert d['service']['case'] == 'PAY'
    assert politica(d) == (1, 7, 19)


def test_02_ns_95_exemplo_do_documento():
    d, ref = calcular(1, {'service_level': .95}, ns_mode='manual'), calcular()
    assert politica(d) == (2, 8, 20)
    assert politica(ref) == (1, 7, 19)
    assert {k: d['raw'][k] - ref['raw'][k] for k in ('safety_stock', 'reorder_point', 'maximum_stock')} == \
        {'safety_stock': 1, 'reorder_point': 1, 'maximum_stock': 1}


@pytest.mark.parametrize('scenario,values', [
    ('engine', (2, 8, 20)), ('conservative', (5, 10, 21)), ('protection', (8, 14, 30)), ('risk', (2, 8, 10))])
def test_03_quatro_perfis_ns_95(scenario, values):
    assert politica(calcular(1, {'service_level': .95, 'selected_scenario': scenario}, ns_mode='manual')) == values


@pytest.mark.parametrize('scenario,values', [
    ('engine', (1, 7, 19)), ('conservative', (4, 9, 19)), ('protection', (5, 11, 26)), ('risk', (1, 7, 8))])
def test_quatro_perfis_matriz_pay_839(scenario, values):
    d = calcular(1, {'selected_scenario': scenario})
    assert (d['service']['case'], d['service']['effective_value']) == ('PAY', .839)
    assert politica(d) == values


@pytest.mark.parametrize('xyz,ns', [('X', .707), ('Y', .839), ('Z', .840)])
def test_04_xyz_na_matriz_e_precedencia_do_manual(xyz, ns):
    assert calcular(xyz=xyz)['service']['effective_value'] == ns
    assert politica(calcular(1, {'service_level': .95}, xyz=xyz, ns_mode='manual')) == (2, 8, 20)


def test_06_zero_manual_explicito():
    d = calcular(1, {'manual_safety_stock': 0})
    assert d['raw']['safety_stock'] == 0
    assert metodo(d, 'safety_stock', 'client')['raw_value'] == 0
    assert d['raw']['selected_sources']['safety_stock'] == 'client'


def test_07_conflito_manual_mantem_valor():
    d = calcular(1, {'service_level': .95, 'manual_maximum_stock': 4}, ns_mode='manual')
    assert d['raw']['maximum_stock'] is None
    assert d['raw']['maximum_selected'] == 4
    assert metodo(d, 'maximum_stock', 'client')['value'] == 4
    assert d['raw']['manual_conflict'] is True


def test_08_sigma_ausente_nao_e_zero():
    d = calcular(1, {'lead_time_std_dev': None})
    assert metodo(d, 'safety_stock', 'root_traditional')['value'] is None
    assert metodo(d, 'safety_stock', 'tmea')['value'] is None
    assert metodo(d, 'safety_stock', 'factor_traditional')['value'] is not None
    assert d['used']['lead_time_std_dev'] is None


def test_09_sem_r_bloqueia_so_os_dependentes():
    d = calcular(1, {'service_level': .95, 'review_period_days': None}, ns_mode='manual')
    assert politica(d) == (2, 8, 10)
    assert metodo(d, 'maximum_stock', 'engine')['value'] is None
    assert metodo(d, 'maximum_stock', 'traditional')['value'] == 10


def test_10_sem_lt_so_fisica():
    d = calcular(1, {'lead_time_days': None})
    assert d['raw']['average_stock'] == 20.6
    assert d['raw']['safety_stock'] is None
    assert d['used']['lead_time_days'] is None
    assert d['raw']['reason'] == 'fundamental_parameters_missing'


def test_11_sem_quantum_mantem_bruto():
    d = calcular(1, {'service_level': .95, 'quantity_nature': 'fracionavel', 'fractional_step': None}, ns_mode='manual')
    row = metodo(d, 'safety_stock', 'engine')
    assert row['raw_value'] == 2
    assert row['value'] is None
    assert row['reason'] == 'quantity_quantum_missing'


def test_12_arredondamento_por_embalagem():
    d = calcular(1, {'service_level': .95, 'package_multiple': 5}, ns_mode='manual')
    assert politica(d) == (5, 10, 20)
    assert d['raw']['quantity_policy']['quantum'] == '5'


def test_13_ns_zero_preservado():
    d = calcular(1, {'service_level': 0}, ns_mode='manual')
    assert d['service']['effective_value'] == 0
    assert politica(d) == (None, None, None)
    assert d['raw']['service_factor'] is None


def test_17_linhas_do_cliente_e_maximo_do_md_separados():
    d = calcular()
    for family in ('safety_stock', 'reorder_point', 'maximum_stock'):
        assert metodo(d, family, 'client')['value'] is None


def test_18_maximos_extras_so_comparativos():
    d = calcular(1, {'service_level': .95, 'protection_safety_stock': 8, 'protection_horizon_days': 15,
                     'protection_reference': 'Hipótese sintética explícita'}, ns_mode='manual')
    rows = d['raw']['additional_maximum_methods']
    assert [r['value'] for r in rows] == [26, 30, 31, 25]
    assert all(r['selection_scope'] == 'comparison_only' for r in rows)
    assert politica(d) == (2, 8, 20)


def test_22_memoria_das_janelas():
    m = calcular(1, {'service_level': .95}, ns_mode='manual')['memory']
    assert (m['quantile_lt'], m['quantile_review']) == (8, 12)
    assert (m['windows_lt'], m['windows_review']) == (26, 21)
    assert m['positive_output_days'] == 12
    assert m['horizon_days'] == 15


# --- Trilha do estoque (I05) -----------------------------------------------------------------

def test_14_trilha_exata_e_ponto_final():
    days = calcular()['temporal']['daily']
    assert len(days) == 30
    assert (days[0]['stock'], days[-1]['stock']) == ('30', '10')
    assert sum(float(day['stock']) for day in days) / 30 == 20.6
    assert sum(day['official_stock'] is not None for day in days) == 1
    assert sum(float(day['entries']) for day in days) == 24
    assert sum(float(day['outputs']) for day in days) == 36


def test_15_mesmo_codigo_outro_local_saldo_negativo_preservado():
    a, b = calcular(), calcular(6)
    ia, ib = a['raw']['analysis_context']['identity'], b['raw']['analysis_context']['identity']
    assert ia['code'] == ib['code'] == '000100'
    assert ia['location'] != ib['location']
    assert b['raw']['stock_quantity'] == -2
    assert b['raw']['coverage_days'] == -1.7
    # Na trilha o negativo continua negativo e o oficial aparece só no último dia.
    daily = b['temporal']['daily']
    assert daily[-1]['stock'] == daily[-1]['official_stock'] == '-2'
    assert all(Decimal(d['stock']) == Decimal(d['opening_stock']) + Decimal(d['entries']) - Decimal(d['outputs'])
               for d in daily)


def test_21_leitura_sem_id_de_decisao():
    t = calcular()['temporal']
    assert t['memory']['analysis_id'] is None
    assert t['memory']['mode'] == 'read_only'
    assert t['visual_period']['kind'] == 'visual_filter_only'


def test_recorte_visual_filtra_depois_da_trajetoria_inteira():
    d = calcular()
    t = build_temporal(d['read'], visual_start=date(2026, 9, 10), visual_end=date(2026, 9, 20))
    assert [p['date'] for p in t['daily']][0::10] == ['2026-09-10', '2026-09-20']
    cheio = {p['date']: p for p in d['temporal']['daily']}
    assert all(p == cheio[p['date']] for p in t['daily'])
    with pytest.raises(ValueError):
        build_temporal(d['read'], visual_start=date(2026, 8, 31))


def test_digest_da_dependencia_usa_lineage():
    t = calcular()['temporal']
    assert t['memory']['dependency_fingerprint'] == lineage.hash_value(calcular()['read'].dependencies)


# --- Projeção da ficha (I03) -----------------------------------------------------------------

def test_campos_com_regra_origem_e_estado():
    f = calcular()['fields']
    assert (f['safety_stock']['value'], f['safety_stock']['rule'], f['safety_stock']['state']) == (1, 'R10–R14', 'available')
    assert f['stock_quantity']['source'] is not None
    sem_lt = calcular(1, {'lead_time_days': None})['fields']['safety_stock']
    assert (sem_lt['state'], sem_lt['reason']) == ('unavailable', 'fundamental_parameters_missing')


def test_regras_dos_metodos_r10_a_r23():
    assert sheet.METHOD_RULES['safety_stock']['engine'] == 'R14'
    assert sheet.METHOD_RULES['maximum_stock']['poisson_unit'] == 'R23'
    assert sheet.MAXIMUM_IDS['engine'] == 'EM-03'


@pytest.mark.parametrize('scenario', CENARIOS)
def test_cenario_nao_muda_fisica(scenario):
    base, d = calcular(), calcular(1, {'selected_scenario': scenario})
    for k in ('stock_quantity', 'average_stock', 'coverage_days', 'turnover', 'average_daily_consumption'):
        assert d['raw'][k] == base['raw'][k]
    assert d['temporal']['daily'] == base['temporal']['daily']
