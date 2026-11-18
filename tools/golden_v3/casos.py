"""Casos do Golden Master V3 e serialização sem perda.

Este arquivo roda em DOIS lugares, com o MESMO código:
  1. tools/golden_v3/gerar.py, num processo isolado, contra o código ORIGINAL do protótipo
     (6b83059) -> grava backend/tests/fixtures/golden_master_v3.json;
  2. backend/tests/motor/test_golden_master_v3.py, contra o app.motor portado.
Por isso só importa a biblioteca padrão e recebe as funções do motor por parâmetro
(``executar(caso, motor)``), sem importar nenhum pacote "app".

Regras dos casos:
- Só dados sintéticos (os 42 do E41 e os montados aqui). Nenhum dado de cliente.
- Toda chamada passa TODOS os argumentos explícitos (``_conferir_explicitos``), inclusive
  lead_time_days, para o resultado não depender de padrão de assinatura.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace as Row

ROOT = Path(__file__).resolve().parents[2]
E41 = ROOT / "backend" / "tests" / "fixtures" / "p3_controlled_e41.json"
WS = 920001  # workspace sintético

# Assinatura de calculate_approved no 6b83059 (sem "movements").
CALC_KWARGS = (
    "period_start", "as_of", "opening_stock", "official_stock", "declared_average_price", "lead_time_days",
    "service_level", "service_level_resolution", "review_period_days", "package_multiple",
    "lead_time_std_dev", "selected_scenario", "manual_safety_stock", "manual_reorder_point",
    "manual_maximum_stock", "quantity_nature", "fractional_step", "declared_unit",
    "protection_safety_stock", "protection_horizon_days", "protection_reference", "source_complete",
    "physical_only",
)
SERVICE_KWARGS = ("stored_value", "stored_source", "pqr", "abc", "xyz", "private_matrix", "matrix_version")
QUANTITY_KWARGS = ("nature", "fractional_step", "package_multiple", "declared_unit")


def _conferir_explicitos(kwargs: dict, esperado: tuple, onde: str) -> None:
    if set(kwargs) != set(esperado):
        faltam, sobram = set(esperado) - set(kwargs), set(kwargs) - set(esperado)
        raise AssertionError(f"{onde}: argumentos não explícitos; faltam={sorted(faltam)} sobram={sorted(sobram)}")


# ---------------------------------------------------------------------------------------
# Serialização sem perda: Decimal {"d": str}, float {"f": hex}, tupla {"t": [...]},
# dict com chave não-texto {"m": [[k, v], ...]}, data {"date": iso}. O resto é JSON normal.
# ---------------------------------------------------------------------------------------
def serializar(v):
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return {"f": v.hex()}
    if isinstance(v, D):
        return {"d": str(v)}
    if isinstance(v, datetime):
        return {"datetime": v.isoformat()}
    if isinstance(v, date):
        return {"date": v.isoformat()}
    if isinstance(v, tuple):
        return {"t": [serializar(x) for x in v]}
    if isinstance(v, list):
        return [serializar(x) for x in v]
    if isinstance(v, dict):
        if all(isinstance(k, str) for k in v):
            return {k: serializar(x) for k, x in v.items()}
        return {"m": [[serializar(k), serializar(x)] for k, x in v.items()]}
    raise TypeError(f"tipo sem serialização definida: {type(v).__name__}")


def _chamar(fn, *args, **kwargs):
    try:
        return {"ok": serializar(fn(*args, **kwargs))}
    except Exception as exc:  # o erro (tipo + mensagem) também é resultado do oráculo
        return {"erro": type(exc).__name__, "msg": str(exc)}


# ---------------------------------------------------------------------------------------
# Construtores de entrada (todos os campos explícitos)
# ---------------------------------------------------------------------------------------
def material(i, code, location="SINT", unit="UN", ws=WS):
    return {"id": i, "workspace_id": ws, "code": code, "location": location, "unit": unit}


def master(i, start, end, *, initial=D("0"), final=D("10"), price=D("2"), registered=date(2020, 1, 1),
           xyz="X", xyz_source="customer", purch=1, purch_source="customer", customer_abc=None,
           timing="before_first_day", ws=WS):
    return {"material_id": i, "workspace_id": ws, "initial_stock_date": start, "final_stock_date": end,
            "initial_stock": initial, "final_stock": final, "average_price": price, "registered_on": registered,
            "xyz_criticality": xyz, "xyz_source": xyz_source, "purchasability": purch,
            "purchasability_source": purch_source, "customer_abc": customer_abc,
            "opening_balance_timing": timing, "lead_time_days": None, "maximum_stock": None}


def mov(mid, i, day, direction, qty, *, ws=WS, source="synthetic_B2", system="standard"):
    return {"id": mid, "material_id": i, "workspace_id": ws, "occurred_on": day, "direction": direction,
            "quantity": D(qty), "unit_price": None, "source": source, "external_system": system,
            "external_type": direction, "mapping_version": 1, "fingerprint": f"sint-{i}-{mid}"}


def calc(**over):
    """kwargs de calculate_approved com TODOS os parâmetros (menos período/saldos, que vêm do MD)."""
    base = {"lead_time_days": 2, "service_level": D(".95"), "service_level_resolution": None,
            "review_period_days": 3, "package_multiple": None, "lead_time_std_dev": D("1"),
            "selected_scenario": "engine", "manual_safety_stock": None, "manual_reorder_point": None,
            "manual_maximum_stock": None, "quantity_nature": "inteiro", "fractional_step": None,
            "declared_unit": None, "protection_safety_stock": None, "protection_horizon_days": None,
            "protection_reference": None, "source_complete": False, "physical_only": False}
    unknown = set(over) - set(base)
    if unknown:
        raise AssertionError(f"parâmetro desconhecido: {unknown}")
    base.update(over)
    return base


def servico(**over):
    base = {"stored_value": None, "stored_source": "default", "pqr": None, "abc": None, "xyz": None,
            "private_matrix": None, "matrix_version": None}
    base.update(over)
    return base


def serie_saidas(i, start, quantidades, *, first_id=1):
    """Uma saída por dia com quantidade > 0 (dias com 0 ficam sem movimento)."""
    out, mid = [], first_id
    for n, q in enumerate(quantidades):
        if D(str(q)) > 0:
            out.append(mov(mid, i, start + timedelta(days=n), "OUT", str(q)))
            mid += 1
    return out


# ---------------------------------------------------------------------------------------
# Tipos de caso
# ---------------------------------------------------------------------------------------
def caso_pipeline(nome, posicoes, *, settings=None, historico=None, usar_ns_resolvido=False):
    """posicoes: lista de {material, master, movimentos, calculo, servico}. Roda
    prepare_analysis -> classify_approved (coorte inteira) -> resolve_approved_service
    -> calculate_approved, como a ficha faz."""
    return {"nome": nome, "tipo": "pipeline", "posicoes": posicoes, "settings": settings,
            "historico": historico, "usar_ns_resolvido": usar_ns_resolvido}


def posicao(mat, md, movimentos, calculo, serv=None):
    return {"material": mat, "master": md, "movimentos": movimentos, "calculo": calculo,
            "servico": serv or servico()}


def caso_calculo(nome, movimentos, kwargs):
    return {"nome": nome, "tipo": "calculo", "movimentos": movimentos, "kwargs": kwargs}


# controlled() de test_approved_math_p3.py (6b83059), com TODOS os argumentos explícitos.
_P3_START = date(2026, 1, 1)


def _p3_movs():
    out = [{"occurred_on": _P3_START + timedelta(days=i), "direction": "OUT", "quantity": D(q), "unit_price": 99}
           for i, q in enumerate((2, 0, 4, 0, 6, 0, 2, 0, 4, 0, 6, 0)) if q]
    out.append({"occurred_on": _P3_START, "direction": "IN", "quantity": D(3), "unit_price": 999})
    return out


def _p3_kwargs(**over):
    kw = {"period_start": _P3_START, "as_of": date(2026, 1, 12), "opening_stock": 120, "official_stock": 100,
          "declared_average_price": D("1.25"), "lead_time_days": 2, "service_level": D(".975"),
          "service_level_resolution": None, "review_period_days": 3, "package_multiple": None,
          "lead_time_std_dev": 1, "selected_scenario": "engine", "manual_safety_stock": None,
          "manual_reorder_point": None, "manual_maximum_stock": None, "quantity_nature": "inteiro",
          "fractional_step": None, "declared_unit": None, "protection_safety_stock": 7,
          "protection_horizon_days": 5, "protection_reference": "Fictitious H=5 oracle",
          "source_complete": False, "physical_only": False}
    unknown = set(over) - set(kw)
    if unknown:
        raise AssertionError(f"parâmetro desconhecido: {unknown}")
    kw.update(over)
    return kw


def _casos_e41():
    mass = json.loads(E41.read_text(encoding="utf8"))
    out = []
    for c in mass["cases"]:
        m = c["master"]
        mat = {"id": 1, "workspace_id": 910041, "code": c["id"], "location": c["location"], "unit": m["unit"]}
        md = {"material_id": 1, "workspace_id": 910041, "initial_stock_date": date.fromisoformat(c["start"]),
              "final_stock_date": date.fromisoformat(c["end"]), "initial_stock": m["initial_stock"],
              "final_stock": m["final_stock"], "average_price": m["average_price"],
              "registered_on": date(2020, 1, 1), "xyz_criticality": "X", "xyz_source": None,
              "purchasability": None, "purchasability_source": None, "customer_abc": None,
              "opening_balance_timing": "before_first_day", "lead_time_days": None, "maximum_stock": None}
        movs = [{"id": i, "material_id": 1, "workspace_id": 910041, "occurred_on": date.fromisoformat(x["date"]),
                 "direction": x["direction"], "quantity": D(x["quantity"]), "unit_price": x["unit_price"],
                 "source": "synthetic_E41", "external_system": "standard"} for i, x in enumerate(c["movements"], 1)]
        # Parâmetros do fixture + os que o fixture não declara, explícitos com o valor
        # que o teste original usava (padrão da assinatura, exceto lead_time_days que vem do fixture).
        kw = calc(**{k: v for k, v in c["parameters"].items()})
        kw.update(declared_unit=None, service_level_resolution=None, physical_only=False)
        out.append(caso_pipeline("e41_" + c["name"], [posicao(mat, md, movs, kw, servico(xyz="X"))]))
    return out


def _casos_p3():
    k = _p3_kwargs
    return [
        caso_calculo("p3_controlado", _p3_movs(), k()),
        caso_calculo("p3_r_ausente", _p3_movs(), k(review_period_days=None)),
        caso_calculo("p3_r_13", _p3_movs(), k(review_period_days=13)),
        caso_calculo("p3_lt_13_historico_menor_que_lt", _p3_movs(), k(lead_time_days=13)),
        caso_calculo("p3_lt_1", _p3_movs(), k(lead_time_days=1)),
        caso_calculo("p3_sigma_lt_ausente", _p3_movs(), k(lead_time_std_dev=None)),
        caso_calculo("p3_sigma_lt_zero_ns_meio", _p3_movs(), k(lead_time_std_dev=0, service_level=".5")),
        caso_calculo("p3_sigma_lt_2_5", _p3_movs(), k(lead_time_std_dev=D("2.5"))),
        caso_calculo("p3_ns_zero_manuais_zero", _p3_movs(),
                     k(service_level=0, manual_safety_stock=0, manual_reorder_point=0, manual_maximum_stock=0)),
        caso_calculo("p3_ns_0_9999", _p3_movs(), k(service_level=".9999")),
        caso_calculo("p3_ns_invalido_0_49", _p3_movs(), k(service_level=".49")),
        caso_calculo("p3_ns_invalido_1", _p3_movs(), k(service_level=1)),
        caso_calculo("p3_ns_ausente", _p3_movs(), k(service_level=None)),
        caso_calculo("p3_manual_em_abaixo_do_pp_conservador", _p3_movs(),
                     k(manual_maximum_stock=D("1.25"), selected_scenario="conservative")),
        caso_calculo("p3_manual_pp_100", _p3_movs(), k(manual_reorder_point=D("100"))),
        caso_calculo("p3_manual_es_3", _p3_movs(), k(manual_safety_stock=D("3"))),
        caso_calculo("p3_manual_es_pp_em", _p3_movs(),
                     k(manual_safety_stock=D("1"), manual_reorder_point=D("5"), manual_maximum_stock=D("9"))),
        caso_calculo("p3_cenario_conservador", _p3_movs(), k(selected_scenario="conservative")),
        caso_calculo("p3_cenario_protecao", _p3_movs(), k(selected_scenario="protection")),
        caso_calculo("p3_cenario_risco", _p3_movs(), k(selected_scenario="risk")),
        caso_calculo("p3_cenario_invalido", _p3_movs(), k(selected_scenario="sem_risco")),
        caso_calculo("p3_quantum_fracionavel_0_1", _p3_movs(), k(quantity_nature="fracionavel", fractional_step=".1")),
        caso_calculo("p3_quantum_fracionavel_0_25", _p3_movs(), k(quantity_nature="fracionavel", fractional_step=".25")),
        caso_calculo("p3_quantum_fracionavel_sem_passo", _p3_movs(), k(quantity_nature="fracionavel")),
        caso_calculo("p3_quantum_multiplo_embalagem_2_5", _p3_movs(), k(package_multiple="2.5")),
        caso_calculo("p3_quantum_multiplo_embalagem_12", _p3_movs(), k(package_multiple=12)),
        caso_calculo("p3_sem_unidade_sem_natureza", _p3_movs(), k(quantity_nature=None, declared_unit=None)),
        caso_calculo("p3_unidade_un_declarada", _p3_movs(), k(quantity_nature=None, declared_unit="UN")),
        caso_calculo("p3_unidade_kg_declarada", _p3_movs(), k(quantity_nature=None, declared_unit="KG")),
        caso_calculo("p3_protecao_horizonte_diferente", _p3_movs(), k(protection_horizon_days=6)),
        caso_calculo("p3_protecao_sem_referencia", _p3_movs(), k(protection_reference=None)),
        caso_calculo("p3_saldo_final_ausente", _p3_movs(), k(official_stock=None)),
        caso_calculo("p3_preco_ausente", _p3_movs(), k(declared_average_price=None)),
        caso_calculo("p3_physical_only", _p3_movs(),
                     k(physical_only=True, lead_time_days=None, service_level=None, selected_scenario=None)),
        caso_calculo("p3_lead_time_invalido_0", _p3_movs(), k(lead_time_days=0)),
        caso_calculo("p3_review_invalido_366", _p3_movs(), k(review_period_days=366)),
    ]


def _casos_vazios_e_fracionados():
    kw = {"period_start": date(2026, 1, 1), "as_of": date(2026, 1, 12), "opening_stock": None, "official_stock": 10,
          "declared_average_price": 2, "lead_time_days": 2, "service_level": ".95", "service_level_resolution": None,
          "review_period_days": 3, "package_multiple": None, "lead_time_std_dev": 0, "selected_scenario": "engine",
          "manual_safety_stock": None, "manual_reorder_point": None, "manual_maximum_stock": None,
          "quantity_nature": "inteiro", "fractional_step": None, "declared_unit": None,
          "protection_safety_stock": None, "protection_horizon_days": None, "protection_reference": None,
          "source_complete": False, "physical_only": False}
    frac = [{"occurred_on": date(2026, 1, i + 1), "direction": "OUT", "quantity": D(q)}
            for i, q in enumerate((".1", ".2", ".1", ".2"))]
    kwf = dict(kw, as_of=date(2026, 1, 4), review_period_days=2, quantity_nature="fracionavel",
               fractional_step=".1", official_stock=None, declared_average_price=None)
    return [
        caso_calculo("vazio_fonte_nao_declarada_completa", [], kw),
        caso_calculo("vazio_fonte_declarada_completa", [], dict(kw, source_complete=True)),
        caso_calculo("fracionado_sem_residuo_binario", frac, kwf),
    ]


def _casos_pipeline_proprios():
    s, e = date(2025, 1, 1), date(2025, 12, 31)
    out = []
    # Coorte ABC completa (A/B/C/D) e NS pela matriz V3 a partir das classes calculadas.
    pos = []
    for i, (total, n_saidas) in enumerate(((80, 12), (15, 3), (5, 2), (0, 0)), 1):
        movs = ([mov(i * 100 + j, i, s + timedelta(days=j * 30), "OUT", str(total - n_saidas + 1 if j == 0 else 1))
                 for j in range(n_saidas)] if n_saidas else [mov(i * 100, i, s, "IN", "1")])
        pos.append(posicao(material(i, f"ABC{i:03}"), master(i, s, e, price=D("1")), movs,
                           calc(lead_time_days=15, review_period_days=30), servico()))
    out.append(caso_pipeline("pipe_coorte_abc_completa_ns_matriz", pos, usar_ns_resolvido=True))
    # Mesma coorte com um item sem preço: a coorte inteira fica sem ABC.
    pos2 = [dict(p) for p in pos]
    pos2[0] = dict(pos2[0], master=dict(pos2[0]["master"], average_price=None))
    out.append(caso_pipeline("pipe_coorte_com_item_sem_preco", pos2, usar_ns_resolvido=True))
    # Item N: cadastro recente, sem saída comprovada.
    reg = e - timedelta(days=30)
    out.append(caso_pipeline("pipe_item_n_sem_saida", [posicao(
        material(1, "NOVO1"), master(1, s, e, registered=reg), [mov(1, 1, s, "IN", "5")], calc(), servico())],
        usar_ns_resolvido=True))
    # Item N liberado por saída.
    out.append(caso_pipeline("pipe_item_n_liberado_por_saida", [posicao(
        material(1, "NOVO2"), master(1, s, e, registered=reg), [mov(1, 1, s, "IN", "5"), mov(2, 1, e, "OUT", "1")],
        calc(), servico())], usar_ns_resolvido=True))
    # N liberado por consumo preservado (historical_consumption).
    out.append(caso_pipeline("pipe_item_n_consumo_preservado", [posicao(
        material(1, "NOVO3"), master(1, s, e, registered=reg), [mov(1, 1, s, "IN", "5")], calc(), servico())],
        historico={1: ["preservado-1"]}, usar_ns_resolvido=True))
    # XYZ ausente: NS usa X efetivo com aviso.
    out.append(caso_pipeline("pipe_xyz_ausente", [posicao(
        material(1, "XYZ0"), master(1, s, e, xyz=None, xyz_source=None),
        serie_saidas(1, s, [1, 0, 2] * 120), calc(lead_time_days=10, review_period_days=15), servico(xyz=None))],
        usar_ns_resolvido=True))
    # NS manual do cliente (customer) e NS 0 do cliente.
    for nome, valor in (("pipe_ns_manual_cliente_0_9", ".9"), ("pipe_ns_cliente_zero", "0"), ("pipe_ns_cliente_meio", ".5")):
        out.append(caso_pipeline(nome, [posicao(
            material(1, "NSM"), master(1, s, e), serie_saidas(1, s, [0, 3, 0, 1] * 90),
            calc(lead_time_days=7, review_period_days=14), servico(stored_value=valor, stored_source="customer", xyz="Y"))],
            usar_ns_resolvido=True))
    # NS legado sem origem: não confirmado, sem valor.
    out.append(caso_pipeline("pipe_ns_legado_sem_origem", [posicao(
        material(1, "LEG"), master(1, s, e), serie_saidas(1, s, [2] * 365),
        calc(), servico(stored_value=".95", stored_source=None, xyz="Z"))], usar_ns_resolvido=True))
    # Matriz privada sem a chave: NC, sem fallback.
    out.append(caso_pipeline("pipe_matriz_privada_sem_chave", [posicao(
        material(1, "PRIV"), master(1, s, e), serie_saidas(1, s, [1] * 365),
        calc(), servico(private_matrix={"QAX": ".9"}, matrix_version="privada-1", xyz="X"))], usar_ns_resolvido=True))
    # Histórico menor que o LT.
    s2, e2 = date(2026, 1, 1), date(2026, 1, 5)
    out.append(caso_pipeline("pipe_historico_menor_que_lt", [posicao(
        material(1, "CURTO"), master(1, s2, e2), serie_saidas(1, s2, [1, 1, 1, 1, 1]),
        calc(lead_time_days=10, review_period_days=5), servico())], usar_ns_resolvido=True))
    # Datas do MD ausentes / invertidas / período de 1 dia.
    out.append(caso_pipeline("pipe_md_sem_data_inicial", [posicao(
        material(1, "SEMDATA"), master(1, None, e), [mov(1, 1, s, "OUT", "1")], calc(), servico())]))
    out.append(caso_pipeline("pipe_md_datas_invertidas", [posicao(
        material(1, "INV"), master(1, e, s), [mov(1, 1, s, "OUT", "1")], calc(), servico())]))
    out.append(caso_pipeline("pipe_md_data_texto", [posicao(
        material(1, "TXT"), master(1, "2025-01-01", e), [mov(1, 1, s, "OUT", "1")], calc(), servico())]))
    d1 = date(2026, 1, 15)
    out.append(caso_pipeline("pipe_periodo_de_um_dia_sem_movimento", [posicao(
        material(1, "UMDIA"), master(1, d1, d1), [mov(1, 1, date(2026, 1, 1), "OUT", "1")],
        calc(lead_time_days=1, review_period_days=None), servico())]))
    # Bordas inclusivas, antes/depois do período, abertura sintética, identidade alheia, ERP não homologado.
    movs = [mov(1, 1, s - timedelta(days=1), "OUT", "100"), mov(2, 1, s, "OUT", "2"), mov(3, 1, e, "OUT", "3"),
            mov(4, 1, e + timedelta(days=1), "OUT", "200"),
            mov(5, 1, s, "IN", "999", source="homologation_initial_stock"),
            mov(6, 2, s, "OUT", "7"), mov(7, 1, s, "OUT", "4", ws=WS + 1)]
    out.append(caso_pipeline("pipe_bordas_e_exclusoes", [posicao(
        material(1, "BORDA"), master(1, s, e), movs, calc(lead_time_days=5, review_period_days=10), servico())],
        usar_ns_resolvido=True))
    out.append(caso_pipeline("pipe_erp_nao_homologado", [posicao(
        material(1, "ERP"), master(1, s, e), [mov(1, 1, s, "OUT", "1", system="sap")], calc(), servico())]))
    # Cortes configuráveis do cliente (settings) numa coorte de 2.
    st = {"abc_a": 0.6, "abc_b": 0.8, "pqr_output_q": 4.0, "pqr_output_p": 5.0, "pqr_entry_q": 6.0,
          "pqr_entry_p": 20.0, "new_item_days": 30}
    pos3 = [posicao(material(i, f"CUT{i}"), master(i, s, e, price=D("1")),
                    serie_saidas(i, s, ([q] + [0] * 72) * 5, first_id=i * 100), calc(), servico())
            for i, q in ((1, 14), (2, 6))]
    out.append(caso_pipeline("pipe_cortes_do_cliente", pos3, settings=st, usar_ns_resolvido=True))
    # Demanda diária longa, NS pela matriz, LT/R grandes, Poisson.
    out.append(caso_pipeline("pipe_365_dias_lt_30_r_60", [posicao(
        material(1, "LONGO"), master(1, s, e, final=D("40"), price=D("12.5")),
        serie_saidas(1, s, [0, 0, 1, 0, 2, 0, 0, 3] * 45 + [1, 1, 1, 1, 1]),
        calc(lead_time_days=30, review_period_days=60, lead_time_std_dev=D("4")), servico(xyz="Y"))],
        usar_ns_resolvido=True))
    return out


def _casos_servico():
    out = []
    for nome, kw in (
        ("ns_matriz_pax", servico(pqr="P", abc="A", xyz="X")),
        ("ns_matriz_scz", servico(pqr="S", abc="C", xyz="Z")),
        ("ns_matriz_nnn_xyz_ausente", servico(pqr="N", abc="N", xyz=None)),
        ("ns_classificacao_invalida", servico(pqr="T", abc="A", xyz="X")),
        ("ns_cliente_0", servico(stored_value="0", stored_source="customer")),
        ("ns_cliente_0_5", servico(stored_value=".5", stored_source="customer")),
        ("ns_cliente_0_4999", servico(stored_value=".4999", stored_source="customer")),
        ("ns_cliente_1", servico(stored_value="1", stored_source="customer")),
        ("ns_cliente_texto", servico(stored_value="abc", stored_source="customer")),
        ("ns_legado_sem_origem", servico(stored_value=".95", stored_source=None)),
        ("ns_privada_com_chave", servico(pqr="P", abc="A", xyz="X", private_matrix={"PAX": ".97"}, matrix_version="p1")),
        ("ns_privada_sem_chave", servico(pqr="P", abc="A", xyz="X", private_matrix={"PAY": ".99"}, matrix_version="p1")),
    ):
        out.append({"nome": nome, "tipo": "servico", "kwargs": kw})
    return out


def _casos_quantidade():
    out = []
    for nome, kw, brutos, manuais in (
        ("q_inteiro", {"nature": "inteiro", "fractional_step": None, "package_multiple": None, "declared_unit": None},
         ["2.01", "0", "-1", "7", None, "abc"], ["2", "2.5", None, "0"]),
        ("q_fracionavel_0_25", {"nature": "fracionavel", "fractional_step": ".25", "package_multiple": None, "declared_unit": None},
         ["2.01", "0.24", "1e-9"], ["0.5", "0.3"]),
        ("q_multiplo_2_5", {"nature": "inteiro", "fractional_step": None, "package_multiple": "2.5", "declared_unit": None},
         ["2.01", "5", "5.0001"], ["5", "6"]),
        ("q_unidade_pc", {"nature": None, "fractional_step": None, "package_multiple": None, "declared_unit": "pc"},
         ["0.5"], ["1"]),
        ("q_sem_unidade", {"nature": None, "fractional_step": None, "package_multiple": None, "declared_unit": None},
         ["2.01"], ["1"]),
        ("q_multiplo_zero_e_passo_negativo", {"nature": "fracionavel", "fractional_step": "-1", "package_multiple": "0", "declared_unit": None},
         ["2.01"], ["1"]),
    ):
        out.append({"nome": nome, "tipo": "quantidade", "kwargs": kw, "brutos": brutos, "manuais": manuais})
    return out


def _casos_funcoes():
    return [
        {"nome": "f_poisson", "tipo": "poisson", "pares": [[10, .975], [0, .975], [2000, .99], [0.5, .5], [3.25, .9]]},
        {"nome": "f_window_quantile", "tipo": "janela",
         "serie": ["2", "0", "4", "0", "6", "0", "2", "0", "4", "0", "6", "0"],
         "pares": [[1, ".5"], [2, ".975"], [3, ".975"], [5, ".5"], [12, ".99"], [13, ".5"]]},
        {"nome": "f_classificacao_legada_abc", "tipo": "abc_legado"},
        {"nome": "f_classificacao_legada_pqr", "tipo": "pqr_legado"},
        {"nome": "matriz_v3_padrao", "tipo": "matriz"},
    ]


def todos_os_casos() -> list[dict]:
    casos = _casos_e41() + _casos_p3() + _casos_vazios_e_fracionados() + _casos_pipeline_proprios() \
        + _casos_servico() + _casos_quantidade() + _casos_funcoes()
    nomes = [c["nome"] for c in casos]
    if len(nomes) != len(set(nomes)):
        raise AssertionError("nome de caso repetido")
    return casos


# ---------------------------------------------------------------------------------------
# Execução (as funções do motor chegam em "m": original ou portado)
# ---------------------------------------------------------------------------------------
def executar(caso: dict, m: dict) -> dict:
    tipo = caso["tipo"]
    if tipo == "pipeline":
        return _pipeline(caso, m)
    if tipo == "calculo":
        kw = dict(caso["kwargs"])
        _conferir_explicitos(kw, CALC_KWARGS, caso["nome"])
        movs = [Row(**x) for x in caso["movimentos"]]
        return {"calculo": _chamar(m["calculate_approved"], movs, **kw)}
    if tipo == "servico":
        _conferir_explicitos(caso["kwargs"], SERVICE_KWARGS, caso["nome"])
        return {"servico": _chamar(m["resolve_approved_service"], **caso["kwargs"])}
    if tipo == "quantidade":
        _conferir_explicitos(caso["kwargs"], QUANTITY_KWARGS, caso["nome"])
        politica = m["quantity_policy"](**caso["kwargs"])
        return {"politica": serializar(politica),
                "aplicado": [_chamar(m["apply_quantity"], b, politica) for b in caso["brutos"]],
                "manual": [_chamar(m["manual_warning"], x, politica) for x in caso["manuais"]],
                "decimal_value": [_chamar(m["decimal_value"], b) for b in caso["brutos"]]}
    if tipo == "poisson":
        return {"poisson": [_chamar(m["poisson_quantile"], mu, p) for mu, p in caso["pares"]]}
    if tipo == "janela":
        serie = [D(x) for x in caso["serie"]]
        return {"janela": [_chamar(m["window_quantile"], serie, w, D(p)) for w, p in caso["pares"]]}
    if tipo == "abc_legado":
        rows = [{"material_id": i, "code": f"{i:03}", "location": "A", "outgoing_quantity": q, "unit_cost": c,
                 "registered_on": r} for i, (q, c, r) in enumerate(
                     ((70, 1, None), (20, 1, None), (10, 1, None), (0, 1, None), (0, 1, date(2026, 9, 1)),
                      (33, D("1.5"), None)), 1)]
        return {"abc": _chamar(m["abc_consumption"], rows, as_of=date(2026, 10, 4), window_days=10, cut_a=0.80,
                               cut_b=0.95, new_item_days=180)}
    if tipo == "pqr_legado":
        return {"pqr": [_chamar(m["pqr_frequency"], entries=n, outputs=n, window_days=365, registered_on=r,
                                as_of=date(2026, 10, 4), entry_q=3.0, entry_p=12.0, output_q=3.0, output_p=12.0,
                                new_item_days=180)
                        for n, r in ((0, None), (2, None), (3, None), (12, None), (50, date(2026, 9, 1)))]}
    if tipo == "matriz":
        return {"matriz": _chamar(m["standard_matrix"])}
    raise AssertionError(f"tipo de caso desconhecido: {tipo}")


def _pipeline(caso: dict, m: dict) -> dict:
    mats = [Row(**p["material"]) for p in caso["posicoes"]]
    mds = {p["material"]["id"]: Row(**p["master"]) for p in caso["posicoes"]}
    movs = {p["material"]["id"]: [Row(**x) for x in p["movimentos"]] for p in caso["posicoes"]}
    out = {"contexto": {}, "servico": {}, "calculo": {}}
    contextos = {}
    for mat in mats:
        ctx = m["prepare_analysis"](mat, mds[mat.id], movs[mat.id], None, require_parameters=False)
        contextos[mat.id] = ctx
        out["contexto"][str(mat.id)] = {"available": serializar(ctx.available), "metadata": serializar(ctx.metadata()),
                                        "movements": [x.id for x in ctx.movements]}
    out["classificacao"] = _chamar(m["classify_approved"], mats, mds, movs, caso["settings"],
                                   historical_consumption=caso["historico"])
    try:
        classes = m["classify_approved"](mats, mds, movs, caso["settings"], historical_consumption=caso["historico"])
    except Exception:
        classes = {}
    for p, mat in zip(caso["posicoes"], mats):
        c = classes.get(mat.id, {})
        serv = dict(p["servico"])
        if serv["stored_source"] != "customer" and serv["stored_source"] is not None:
            serv.update(pqr=c.get("output_grade"), abc=c.get("abc_consumption"))
        _conferir_explicitos(serv, SERVICE_KWARGS, caso["nome"])
        try:
            res = m["resolve_approved_service"](**serv)
        except Exception as exc:
            res = None
            out["servico"][str(mat.id)] = {"erro": type(exc).__name__, "msg": str(exc)}
        else:
            out["servico"][str(mat.id)] = {"ok": serializar(res)}
        ctx, md = contextos[mat.id], mds[mat.id]
        if not ctx.available or ctx.period is None:
            out["calculo"][str(mat.id)] = {"nao_calculado": "contexto_indisponivel"}
            continue
        kw = dict(p["calculo"])
        kw.update(period_start=date.fromisoformat(ctx.period["start"]), as_of=date.fromisoformat(ctx.period["end"]),
                  opening_stock=md.initial_stock, official_stock=md.final_stock,
                  declared_average_price=md.average_price)
        if caso["usar_ns_resolvido"]:
            kw.update(service_level=(res or {}).get("effective_value"), service_level_resolution=res)
        _conferir_explicitos(kw, CALC_KWARGS, caso["nome"])
        out["calculo"][str(mat.id)] = _chamar(m["calculate_approved"], ctx.movements, **kw)
    return out


def funcoes(mods: dict) -> dict:
    """Monta o dicionário de funções a partir dos seis módulos (original ou portado)."""
    q, ctx, cl, acl, sv, inv = (mods[k] for k in ("approved_quantity", "analysis_context", "classifications",
                                                   "approved_classifications", "approved_service", "approved_inventory"))
    return {"decimal_value": q.decimal_value, "quantity_policy": q.quantity_policy, "apply_quantity": q.apply_quantity,
            "manual_warning": q.manual_warning, "prepare_analysis": ctx.prepare_analysis,
            "abc_consumption": cl.abc_consumption, "pqr_frequency": cl.pqr_frequency,
            "classify_approved": acl.classify_approved, "resolve_approved_service": sv.resolve_approved_service,
            "standard_matrix": sv.standard_matrix, "calculate_approved": inv.calculate_approved,
            "poisson_quantile": inv.poisson_quantile, "window_quantile": inv.window_quantile}


def rodar_todos(mods: dict) -> dict:
    m = funcoes(mods)
    return {c["nome"]: executar(c, m) for c in todos_os_casos()}
