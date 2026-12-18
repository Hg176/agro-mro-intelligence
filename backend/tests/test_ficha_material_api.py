"""GET /api/v1/materials/{id}/sheet no PostgreSQL, com a massa sintética do Laboratório R01.

Oráculos do laboratório (tests/motor/massa_lab.py, posição 000100 · ALMOX-01): saldo 10,
consumo médio 1,2 UN/dia, TMEA 2,5 dias, giro 21,26. Termômetro no perfil salvo: Motor 1/7/19 e
Maior proteção 5/11/26 (os mesmos números da análise do material).
"""

from __future__ import annotations

import io
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.engine import Engine

from tests.sessao_teste import cabecalhos
from tests.test_analise_material_api import _master, _material, _workspace, semear_lab

CHAVES = {"version", "mode", "identity", "catalog", "catalog_reason", "saved_profile", "images", "pending_orders",
          "pending_orders_reason", "data_health", "availability", "period", "classes", "service_level", "master_data",
          "thermometer", "monthly", "physical", "situation", "summary_sentence"}


@pytest.fixture
def lab(app_engine: Engine) -> dict[int, int]:
    with app_engine.begin() as conn:
        return semear_lab(conn)


def _get(client: TestClient, ws: int, mid: int):
    return client.get(f"/api/v1/materials/{mid}/sheet", headers=cabecalhos(ws))


def _frase(d: dict) -> str:
    return "".join(t["text"] for t in d["summary_sentence"])


def test_oraculos_do_laboratorio(client: TestClient, lab: dict) -> None:
    r = _get(client, lab["workspace"], lab[1])
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == CHAVES
    assert d["mode"] == "read_only"
    f = d["physical"]
    assert f["stock_quantity"]["value"] == "10"
    assert f["average_daily_consumption"]["value"] == "1.2"
    assert f["tmea_days"]["value"] == "2.5"
    assert f["turnover"]["value"] == "21.26"
    assert {k: v["state"] for k, v in f.items()} == dict.fromkeys(f, "available")
    assert d["identity"] == {
        "id": lab[1], "code": "000100", "location": "ALMOX-01", "unit": "UN",
        "short_description": d["identity"]["short_description"],
        # Massa do laboratório grava a unidade direto, sem origem (anterior à importação).
        "unit_source": "legacy_unconfirmed",
        "locations": [{"material_id": lab[1], "location": "ALMOX-01", "current": True},
                      {"material_id": lab[6], "location": "ALMOX-02", "current": False}],
    }
    assert d["classes"]["abc"]["value"] == "A"
    assert (d["classes"]["pqr_output"]["value"], d["classes"]["pqr_entry"]["value"]) == ("P", "p")
    assert d["classes"]["xyz"] == {"value": "Y", "source": "customer", "declared": "Y"}
    assert d["service_level"]["value"] == "0.839" and d["service_level"]["source"] == "agro_mro_v3"


def test_termometro_no_perfil_salvo_e_padrao_de_leitura(client: TestClient, lab: dict, app_engine: Engine) -> None:
    d = _get(client, lab["workspace"], lab[1]).json()
    lim = d["thermometer"]["limits"]
    assert d["saved_profile"]["value"] == "engine"
    assert [lim[k]["value"] for k in ("safety_stock", "reorder_point", "maximum_stock")] == ["1", "7", "19"]
    assert d["thermometer"]["state"] == "available" and d["thermometer"]["missing"] == []
    assert d["situation"] == {"code": "within_limits", "reason": None}

    with app_engine.begin() as conn:
        conn.execute(text("UPDATE planning_parameters SET selected_scenario = 'protection' WHERE material_id = :m"),
                     {"m": lab[1]})
    d = _get(client, lab["workspace"], lab[1]).json()
    lim = d["thermometer"]["limits"]
    assert d["saved_profile"] == {"value": "protection", "name": "Maior proteção", "source": "planning_parameter",
                                  "reason": None}
    assert [lim[k]["value"] for k in ("safety_stock", "reorder_point", "maximum_stock")] == ["5", "11", "26"]
    assert d["situation"]["code"] == "AM-REP-001"
    assert _frase(d) == ("No perfil salvo (Maior proteção), o saldo de 10 UN está abaixo do PP de 11 UN. "
                         "Consumo médio de 1,2 UN/dia cobre 8,3 dias.")
    escala = d["thermometer"]["scale"]
    assert [m["key"] for m in escala["marks"]] == ["safety_stock", "reorder_point", "maximum_stock"]
    assert [b["kind"] for b in escala["bands"]] == ["below_safety", "below_reorder", "within_limits", "above_maximum"]
    assert Decimal(escala["stock_percent"]) < Decimal(escala["marks"][1]["percent"])  # saldo antes do PP

    # Sem perfil salvo: Motor, com a origem dizendo que é o padrão de leitura.
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE planning_parameters SET selected_scenario = NULL WHERE material_id = :m"),
                     {"m": lab[1]})
    d = _get(client, lab["workspace"], lab[1]).json()
    assert d["saved_profile"] == {"value": "engine", "name": "Motor Agro MRO", "source": "reading_default",
                                  "reason": "saved_profile_missing"}
    assert _frase(d).startswith("Sem perfil salvo, lido no Motor Agro MRO: o saldo de 10 UN está acima do PP de 7 UN.")


def test_termometro_parcial_mostra_o_que_falta(client: TestClient, lab: dict, app_engine: Engine) -> None:
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE planning_parameters SET lead_time_days = NULL WHERE material_id = :m"),
                     {"m": lab[1]})
        conn.execute(text("UPDATE material_master_data SET lead_time_days = NULL WHERE material_id = :m"),
                     {"m": lab[1]})
    d = _get(client, lab["workspace"], lab[1]).json()
    t = d["thermometer"]
    assert t["state"] == "partial"
    assert set(t["missing"]) == {"safety_stock", "reorder_point", "maximum_stock"}
    assert all(t["limits"][k]["value"] is None and t["limits"][k]["reason"] for k in t["missing"])
    assert t["scale"]["bands"] == [] and t["scale"]["stock_percent"] is not None
    assert d["physical"]["stock_quantity"]["value"] == "10"  # física continua
    assert d["availability"]["physical_only"] is True
    assert d["master_data"]["lead_time_days"]["value"] is None
    assert d["master_data"]["lead_time_days"]["source"] == "not_declared"


def test_saldo_negativo_almox_02(client: TestClient, lab: dict) -> None:
    d = _get(client, lab["workspace"], lab[6]).json()
    assert d["physical"]["stock_quantity"]["value"] == "-2"
    assert d["situation"]["code"] == "AM-EST-001"
    # No laboratório o ALMOX-02 não tem perfil salvo: lido no Motor.
    assert _frase(d) == "Sem perfil salvo, lido no Motor Agro MRO: o saldo de -2 UN está negativo."
    assert Decimal(d["thermometer"]["scale"]["min"]) < 0


def test_dados_mestres_com_origem_e_nd(client: TestClient, lab: dict) -> None:
    md = _get(client, lab["workspace"], lab[1]).json()["master_data"]
    assert md["final_stock"] == {"value": "10", "state": "available", "source": "customer", "reason": None}
    assert md["accounting_price"]["value"] == "25"
    assert md["stock_value"]["value"] == "250"
    assert md["lead_time_days"]["value"] == 5 and md["lead_time_days"]["source"] == "planning_parameter"
    # ND: ausente não é zero.
    assert md["package_multiple"] == {"value": None, "state": "not_declared", "source": "not_declared",
                                      "reason": "not_declared"}
    assert md["quantity_policy"]["quantum"] == "1"
    assert md["period"]["start"] == "2026-09-01" and md["period"]["end"] == "2026-09-30"


def test_mensal_da_trilha(client: TestClient, lab: dict) -> None:
    m = _get(client, lab["workspace"], lab[1]).json()["monthly"]
    assert m["status"] == "available"
    assert m["rows"] == [{"period": "2026-09", "start": "2026-09-01", "end": "2026-09-30", "days": 30,
                          "partial_month": False, "entries": "24", "outputs": "36", "closing": "10",
                          "official": "10", "state": "available", "reason": None}]


def test_catalogo_e_pedidos_ainda_nao_importados(client: TestClient, lab: dict) -> None:
    d = _get(client, lab["workspace"], lab[1]).json()
    assert d["catalog"] is None and d["catalog_reason"] == "catalog_fields_not_imported"
    assert d["pending_orders"] is None and d["pending_orders_reason"] == "not_imported"


def test_fotos_entram_na_ficha(client: TestClient, lab: dict) -> None:
    saida = io.BytesIO()
    Image.new("RGB", (40, 30)).save(saida, format="PNG")
    r = client.post(f"/api/v1/materials/{lab[1]}/images", headers=cabecalhos(lab["workspace"]),
                    files={"file": ("capa.png", saida.getvalue(), "image/png")})
    assert r.status_code == 201
    d = _get(client, lab["workspace"], lab[1]).json()
    assert d["images"] == [r.json()]


def test_sem_datas_md_abre_com_fisica_indisponivel(client: TestClient, app_engine: Engine) -> None:
    with app_engine.begin() as conn:
        ws = _workspace(conn, "Sem datas")
        mid = _material(conn, ws, code="000777", location="ALMOX-01", description="Item sem datas")
        _master(conn, ws, mid, final_stock=Decimal(5))
    r = _get(client, ws, mid)
    assert r.status_code == 200
    d = r.json()
    assert d["availability"]["state"] == "unavailable"
    assert {i["code"] for i in d["availability"]["issues"]} == {"missing_date"}
    assert all(v["value"] is None and v["state"] == "unavailable" and v["reason"] for v in d["physical"].values())
    assert d["thermometer"]["state"] == "unavailable"
    assert d["situation"] == {"code": "not_evaluated", "reason": "analysis_unavailable"}
    assert d["identity"]["short_description"] == "Item sem datas"
    assert d["images"] == []
    assert d["master_data"]["final_stock"]["value"] == "5"
    assert d["master_data"]["initial_stock"]["state"] == "not_declared"


def test_acesso_cruzado_404_igual_a_inexistente(client: TestClient, lab: dict, app_engine: Engine) -> None:
    with app_engine.begin() as conn:
        outro = _workspace(conn, "Outro")
    for ws, mid in ((outro, lab[1]), (lab["workspace"], 999_999)):
        r = _get(client, ws, mid)
        assert r.status_code == 404
        assert r.json()["detail"]["code"] == "material_not_found"


def test_sem_sessao_401(client: TestClient, lab: dict) -> None:
    assert client.get(f"/api/v1/materials/{lab[1]}/sheet").status_code == 401


def test_leitura_nao_grava_nada(client: TestClient, lab: dict, owner_engine: Engine) -> None:
    def contagens() -> dict:
        with owner_engine.connect() as conn:
            return {t: conn.execute(text(f"SELECT count(*), max(updated_at) FROM {t}")).one()
                    for t in ("materials", "material_master_data", "movements", "planning_parameters",
                              "material_images")}
    antes = contagens()
    for mid in (lab[1], lab[6]):
        assert _get(client, lab["workspace"], mid).status_code == 200
    assert contagens() == antes


def test_posicao_sem_unidade_e_sem_descricao_abre_com_origem(client: TestClient, app_engine: Engine) -> None:
    """Desde a 0005, posição criada por movimento (sem MD) não tem descrição nem unidade."""
    from sqlalchemy.orm import Session

    from app.models import Material
    from tests.sessao_teste import criar_espaco

    with Session(app_engine) as db:
        ws = criar_espaco(db)
        m = Material(workspace_id=ws, code="000777", location="1001", short_description=None, unit=None)
        db.add(m)
        db.commit()
        mid = m.id
    r = _get(client, ws, mid)
    assert r.status_code == 200, r.text
    ident = r.json()["identity"]
    assert (ident["unit"], ident["unit_source"], ident["short_description"]) == (None, "not_declared", None)
    assert r.json()["availability"]["state"] == "unavailable"
