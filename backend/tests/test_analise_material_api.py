"""POST /api/v1/materials/{id}/analysis no PostgreSQL, com a massa sintética do Laboratório R01.

Dados fictícios (tests/motor/massa_lab.py): nada de cliente. O workspace vem do cabeçalho
da sessão (cookie de uma sessão real criada no teste: tests/sessao_teste.cabecalhos).
"""

from __future__ import annotations

import os
import time
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.config import AppSettings
from app.main import create_app
from tests.motor import massa_lab as L
from tests.sessao_teste import cabecalhos

TABELAS = ("workspaces", "materials", "material_master_data", "movements", "planning_parameters")
MASTER_COLS = ("registered_on", "initial_stock", "initial_stock_date", "opening_balance_timing", "final_stock",
               "final_stock_date", "maximum_stock", "average_price", "customer_abc", "xyz_criticality", "xyz_source",
               "purchasability", "purchasability_source", "lead_time_days")
# service_level_source="default" como no lab.py: sem origem, o NS fica indisponível (protótipo).
PARAM_COLS = ("service_level_source", "lead_time_days", "review_period_days", "lead_time_std_dev", "package_multiple",
              "manual_safety_stock", "manual_reorder_point", "manual_maximum_stock")
MOVE_COLS = ("occurred_on", "direction", "quantity", "unit_price", "source", "external_system", "external_type",
             "mapping_version", "fingerprint")


def _workspace(conn, nome: str) -> int:
    return conn.execute(text("INSERT INTO workspaces (name, plan_state) VALUES (:n, 'ativo') RETURNING id"), {"n": nome}).scalar_one()


def _material(conn, ws: int, *, code: str, location: str, unit: str = "UN", description: str = "Item fictício") -> int:
    return conn.execute(text(
        "INSERT INTO materials (workspace_id, code, location, short_description, unit) "
        "VALUES (:ws, :c, :l, :d, :u) RETURNING id"),
        {"ws": ws, "c": code, "l": location, "d": description, "u": unit}).scalar_one()


def _master(conn, ws: int, mid: int, **valores) -> None:
    cols = ", ".join(valores)
    conn.execute(text(f"INSERT INTO material_master_data (workspace_id, material_id, {cols}) "
                      f"VALUES (:ws, :mid, {', '.join(':' + c for c in valores)})"),
                 {"ws": ws, "mid": mid, **valores})


def _parametros(conn, ws: int, mid: int, **valores) -> None:
    cols = ", ".join(valores)
    conn.execute(text(f"INSERT INTO planning_parameters (workspace_id, material_id, {cols}) "
                      f"VALUES (:ws, :mid, {', '.join(':' + c for c in valores)})"),
                 {"ws": ws, "mid": mid, **valores})


def _movimentos(conn, ws: int, mid: int, linhas: list[dict]) -> None:
    if linhas:
        conn.execute(text(
            f"INSERT INTO movements (workspace_id, material_id, {', '.join(MOVE_COLS)}) "
            f"VALUES (:ws, :mid, {', '.join(':' + c for c in MOVE_COLS)})"),
            [{"ws": ws, "mid": mid, **{c: linha.get(c) for c in MOVE_COLS}} for linha in linhas])


def semear_lab(conn) -> dict[int, int]:
    """Os 6 materiais do lab.py num workspace novo. Devolve {id do lab: id no banco}."""
    ws = _workspace(conn, "Laboratório sintético")
    ids = {}
    for m in L.MATERIALS:
        mid = _material(conn, ws, code=m.code, location=m.location, unit=m.unit, description=m.short_description)
        ids[m.id] = mid
        md = L.MASTERS[m.id]
        _master(conn, ws, mid, **{c: getattr(md, c) for c in MASTER_COLS})
        p = L.PARAMETERS[m.id]
        _parametros(conn, ws, mid, **{c: getattr(p, c) for c in PARAM_COLS})
        _movimentos(conn, ws, mid, [{c: getattr(mv, c) for c in MOVE_COLS} for mv in L.MOVEMENTS[m.id]])
    ids["workspace"] = ws
    return ids


@pytest.fixture
def lab(app_engine: Engine) -> dict[int, int]:
    with app_engine.begin() as conn:
        return semear_lab(conn)


def _post(client: TestClient, ws: int, mid: int, body: dict | None = None):
    return client.post(f"/api/v1/materials/{mid}/analysis", json=body or {}, headers=cabecalhos(ws))


def _politica(dados: dict, cenario: str) -> tuple:
    s = dados["scenarios"][cenario]
    return tuple(s[f]["value"] for f in ("safety_stock", "reorder_point", "maximum_stock"))


# --- números ------------------------------------------------------------------------------------

def test_quatro_perfis_na_matriz_pay(client: TestClient, lab: dict) -> None:
    r = _post(client, lab["workspace"], lab[1])
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["parameters"]["service_level"]["case"], d["parameters"]["service_level"]["value"]) == ("PAY", "0.839")
    assert {c: _politica(d, c) for c in d["scenarios"]} == {
        "engine": ("1", "7", "19"), "conservative": ("4", "9", "19"),
        "protection": ("5", "11", "26"), "risk": ("1", "7", "8")}
    assert d["identity"]["code"] == "000100" and d["identity"]["location"] == "ALMOX-01"
    assert d["identity"]["locations"] == [
        {"material_id": lab[1], "location": "ALMOX-01", "current": True},
        {"material_id": lab[6], "location": "ALMOX-02", "current": False}]
    assert d["mode"] == "read_only" and d["memory"]["analysis_id"] is None


def test_quatro_perfis_com_ns_simulado_95(client: TestClient, lab: dict) -> None:
    d = _post(client, lab["workspace"], lab[1], {"service_level": "0.95"}).json()
    assert {c: _politica(d, c) for c in d["scenarios"]} == {
        "engine": ("2", "8", "20"), "conservative": ("5", "10", "21"),
        "protection": ("8", "14", "30"), "risk": ("2", "8", "10")}
    assert d["parameters"]["service_level"]["simulated"] is True


def test_almox_02_saldo_e_cobertura_negativos_preservados(client: TestClient, lab: dict) -> None:
    d = _post(client, lab["workspace"], lab[6]).json()
    assert d["identity"]["code"] == "000100" and d["identity"]["location"] == "ALMOX-02"
    assert d["physical"]["stock_quantity"]["value"] == "-2"
    assert d["physical"]["coverage_days"]["value"] == "-1.7"
    assert d["trail"]["daily"][-1]["closing"] == d["trail"]["daily"][-1]["official"] == "-2"
    assert all(s["situation"]["code"] == "AM-EST-001" for s in d["scenarios"].values())


def test_trilha_diferencas_e_situacao(client: TestClient, lab: dict) -> None:
    d = _post(client, lab["workspace"], lab[1]).json()
    dias = d["trail"]["daily"]
    assert len(dias) == 30 and dias[0]["closing"] == "30" and dias[-1]["official"] == "10"
    assert sum(x["official"] is not None for x in dias) == 1
    assert d["scenarios"]["risk"]["difference_to_engine"]["maximum_stock"] == \
        {"delta": "-11", "state": "available", "reason": None}
    assert d["scenarios"]["engine"]["difference_to_engine"]["safety_stock"]["state"] == "zero"
    assert [d["scenarios"][c]["situation"]["code"] for c in ("engine", "conservative", "protection", "risk")] == \
        ["within_limits", "within_limits", "AM-REP-001", "AM-EST-002"]
    frase = "".join(t["text"] for t in d["scenarios"]["protection"]["summary_sentence"])
    assert frase == "No perfil Maior proteção, o saldo de 10 UN está abaixo do PP de 11 UN. Hora de repor."


def test_recorte_visual_nao_muda_os_numeros(client: TestClient, lab: dict) -> None:
    cheio = _post(client, lab["workspace"], lab[1]).json()
    d = _post(client, lab["workspace"], lab[1], {"visual_start": "2026-09-10", "visual_end": "2026-09-20"}).json()
    assert [x["date"] for x in d["trail"]["daily"]][::10] == ["2026-09-10", "2026-09-20"]
    assert d["scenarios"] == cheio["scenarios"] and d["physical"] == cheio["physical"]


# --- acesso e validação -------------------------------------------------------------------------

def test_acesso_cruzado_responde_404_igual_a_inexistente(client: TestClient, lab: dict, app_engine: Engine) -> None:
    with app_engine.begin() as conn:
        outro = _workspace(conn, "Outro espaço")
    cruzado = _post(client, outro, lab[1])
    inexistente = _post(client, outro, 999_999)
    assert cruzado.status_code == inexistente.status_code == 404
    assert cruzado.json() == inexistente.json()
    assert "000100" not in cruzado.text


def test_sem_sessao_401(client: TestClient, lab: dict) -> None:
    r = client.post(f"/api/v1/materials/{lab[1]}/analysis", json={}, headers={"X-Requested-With": "agro-mro"})
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "sessao_expirada"


@pytest.mark.parametrize("ns", [1, "1", 0.4, "0.49", True, "abc", "0.12345", -0.1])
def test_ns_invalido_422(client: TestClient, lab: dict, ns: object) -> None:
    assert _post(client, lab["workspace"], lab[1], {"service_level": ns}).status_code == 422


@pytest.mark.parametrize("body", [{"physical_only": True}, {"workspace_id": 1}, {"lead_time_days": 3}])
def test_campo_fora_do_contrato_422(client: TestClient, lab: dict, body: dict) -> None:
    assert _post(client, lab["workspace"], lab[1], body).status_code == 422


def test_ns_zero_e_valido_e_deixa_politica_nc(client: TestClient, lab: dict) -> None:
    d = _post(client, lab["workspace"], lab[1], {"service_level": "0"}).json()
    assert d["parameters"]["service_level"]["status"] == "zero"
    es = d["scenarios"]["engine"]["safety_stock"]
    assert es["value"] is None and es["state"] == "unavailable" and es["reason"]


def test_recorte_fora_do_periodo_md_422(client: TestClient, lab: dict) -> None:
    r = _post(client, lab["workspace"], lab[1], {"visual_start": "2026-08-31"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "temporal_projection_unavailable"


def test_em_producao_vale_a_mesma_sessao(lab: dict) -> None:
    settings = AppSettings(APP_ENV="prod", DATABASE_URL=os.environ["DATABASE_URL"])
    with TestClient(create_app(settings)) as prod:
        sem = prod.post(f"/api/v1/materials/{lab[1]}/analysis", json={}, headers={"X-Requested-With": "agro-mro"})
        com = _post(prod, lab["workspace"], lab[1])
    assert sem.status_code == 401 and sem.json()["detail"]["code"] == "sessao_expirada"
    assert com.status_code == 200


# --- estados ------------------------------------------------------------------------------------

def test_sem_datas_md_bloqueado_com_motivo(client: TestClient, app_engine: Engine) -> None:
    with app_engine.begin() as conn:
        ws = _workspace(conn, "Sem datas")
        mid = _material(conn, ws, code="000777", location="ALMOX-01")
        _master(conn, ws, mid, final_stock=Decimal(5))
    r = _post(client, ws, mid)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "analysis_unavailable"
    assert {i["code"] for i in detail["issues"]} == {"missing_date"}
    assert all(i["message"] for i in detail["issues"])


def test_historico_menor_que_lt_fisica_disponivel_politica_nc(client: TestClient, app_engine: Engine) -> None:
    inicio = date(2026, 9, 1)
    with app_engine.begin() as conn:
        ws = _workspace(conn, "Histórico curto")
        mid = _material(conn, ws, code="000888", location="ALMOX-01")
        _master(conn, ws, mid, initial_stock=Decimal(10), final_stock=Decimal(7), initial_stock_date=inicio,
                final_stock_date=inicio + timedelta(days=2), average_price=Decimal(2),
                opening_balance_timing="before_movements", xyz_criticality="Y", xyz_source="customer")
        _parametros(conn, ws, mid, service_level_source="default", lead_time_days=5, review_period_days=10)
        _movimentos(conn, ws, mid, [{"occurred_on": inicio + timedelta(days=i), "direction": "OUT",
                                     "quantity": Decimal(1), "source": "synthetic_test"} for i in range(3)])
    d = _post(client, ws, mid).json()
    assert d["physical"]["stock_quantity"]["value"] == "7"
    assert d["physical"]["average_daily_consumption"]["state"] == "available"
    for s in d["scenarios"].values():
        assert s["safety_stock"]["value"] is None and s["safety_stock"]["reason"]
    assert len(d["trail"]["daily"]) == 3


def test_sem_parametros_leitura_so_fisica(client: TestClient, app_engine: Engine) -> None:
    inicio = date(2026, 9, 1)
    with app_engine.begin() as conn:
        ws = _workspace(conn, "Sem parâmetros")
        mid = _material(conn, ws, code="000999", location="ALMOX-01")
        _master(conn, ws, mid, initial_stock=Decimal(10), final_stock=Decimal(8), initial_stock_date=inicio,
                final_stock_date=inicio + timedelta(days=9), average_price=Decimal(2),
                opening_balance_timing="before_movements")
        _movimentos(conn, ws, mid, [{"occurred_on": inicio + timedelta(days=4), "direction": "OUT",
                                     "quantity": Decimal(2), "source": "synthetic_test"}])
    d = _post(client, ws, mid).json()
    assert d["parameters"]["physical_only"] is True
    assert d["parameters"]["lead_time_days"]["availability"] == "not_declared"
    assert d["scenarios"]["engine"]["reorder_point"]["reason"] == "fundamental_parameters_missing"
    frase = "".join(t["text"] for t in d["scenarios"]["engine"]["summary_sentence"])
    assert "falta o prazo de reposição (LT)" in frase


def test_ns_sem_origem_fica_indisponivel_e_nao_cai_na_matriz(client: TestClient, app_engine: Engine) -> None:
    """Como no protótipo (decisão do Hugo, 30/11): sem origem gravada, NS indisponível com motivo."""
    with app_engine.begin() as conn:
        ids = semear_lab(conn)
        conn.execute(text("UPDATE planning_parameters SET service_level = NULL, service_level_source = NULL "
                          "WHERE workspace_id = :ws AND material_id = :mid"), {"ws": ids["workspace"], "mid": ids[1]})
    d = _post(client, ids["workspace"], ids[1]).json()
    ns = d["parameters"]["service_level"]
    assert (ns["value"], ns["status"], ns["case"], ns["reason"]) ==         (None, "unavailable", None, "service_origin_unconfirmed")
    for cenario in d["scenarios"].values():
        for familia in ("safety_stock", "reorder_point", "maximum_stock"):
            assert cenario[familia]["value"] is None
            assert cenario[familia]["reason"] == "service_level_unresolved"
        assert cenario["situation"] == {"code": "not_evaluated", "reason": "service_level_unresolved"}
    assert d["physical"]["stock_quantity"]["value"] == "10"
    frase = "".join(t["text"] for t in d["scenarios"]["engine"]["summary_sentence"])
    assert "o nível de serviço está indisponível" in frase
    # Simular um NS continua possível (origem customer): a política volta a ser calculada.
    simulado = _post(client, ids["workspace"], ids[1], {"service_level": "0.95"}).json()
    assert _politica(simulado, "engine") == ("2", "8", "20")


def test_leitura_nao_grava_nada(client: TestClient, lab: dict, owner_engine: Engine) -> None:
    def contagem() -> dict:
        with owner_engine.connect() as conn:
            return {t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in TABELAS}
    antes = contagem()
    for body in ({}, {"service_level": "0.95"}):
        assert _post(client, lab["workspace"], lab[1], body).status_code == 200
    assert contagem() == antes


def test_tempo_com_365_dias(client: TestClient, app_engine: Engine, capsys: pytest.CaptureFixture) -> None:
    inicio = date(2025, 10, 1)
    with app_engine.begin() as conn:
        ws = _workspace(conn, "Um ano")
        mid = _material(conn, ws, code="000365", location="ALMOX-01")
        _master(conn, ws, mid, initial_stock=Decimal(200), final_stock=Decimal(120), initial_stock_date=inicio,
                final_stock_date=inicio + timedelta(days=364), average_price=Decimal(3),
                opening_balance_timing="before_movements", xyz_criticality="Z", xyz_source="customer")
        _parametros(conn, ws, mid, service_level_source="default", lead_time_days=15, review_period_days=30,
                    lead_time_std_dev=Decimal(3))
        linhas = [{"occurred_on": inicio + timedelta(days=i), "direction": "OUT",
                   "quantity": Decimal(1 + i % 4), "source": "synthetic_test"} for i in range(365) if i % 3]
        linhas += [{"occurred_on": inicio + timedelta(days=i), "direction": "IN", "quantity": Decimal(60),
                    "unit_price": Decimal(3), "source": "synthetic_test"} for i in range(0, 365, 30)]
        _movimentos(conn, ws, mid, linhas)
    _post(client, ws, mid)  # aquece a conexão
    t0 = time.perf_counter()
    r = _post(client, ws, mid)
    ms = (time.perf_counter() - t0) * 1000
    assert r.status_code == 200, r.text
    assert len(r.json()["trail"]["daily"]) == 365
    with capsys.disabled():
        print(f"\n[analise-material] 365 dias, {len(linhas)} movimentos: {ms:.0f} ms")
    assert ms < 3000
