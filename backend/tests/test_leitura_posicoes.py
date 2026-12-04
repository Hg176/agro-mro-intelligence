"""Leitura única por posição (app.services.leitura_posicoes) = números da ficha (RB-LEI-03).

Massa sintética importada pela própria API (tools/sintetico/gerar_planilhas.gerar), mais uma
posição sem MD (criada pelos movimentos).
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.services.analise_material import carregar_populacao, numero
from app.services.leitura_posicoes import ler_posicoes, sinais
from tests.importacao.planilhas import csv_bytes
from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_importacao_api import confirmar, preparar
from tools.sintetico.gerar_planilhas import gerar

CAMPOS = ("stock_quantity", "safety_stock", "reorder_point", "maximum_stock", "coverage_days", "turnover",
          "stock_value", "average_daily_consumption", "average_stock")


def _massa(client: TestClient, engine: Engine) -> int:
    with Session(engine) as db:
        ws = criar_espaco(db, "Leitura")
        db.commit()
    md, mov = gerar(15, 200, 600, com_erros=False)
    mov.append(["009999", "2001", "05/06/2026", "S", "1"])  # posição sem MD
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md))).status_code == 202
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(mov), "m.csv", "movements")).status_code == 202
    return ws


def test_leitura_igual_a_ficha_em_toda_posicao(client: TestClient, app_engine: Engine) -> None:
    ws = _massa(client, app_engine)
    with Session(app_engine) as db:
        leituras = ler_posicoes(carregar_populacao(db, ws))
    assert len(leituras) == 16
    disponiveis = 0
    for lp in leituras:
        f = client.get(f"/api/v1/materials/{lp.material_id}/sheet", headers=cabecalhos(ws)).json()
        assert (f["classes"]["abc"]["value"], f["classes"]["pqr_output"]["value"]) == (
            lp.classes["abc_consumption"], lp.classes["output_grade"])
        assert f["situation"] == lp.situacao
        if not lp.disponivel:
            assert f["availability"]["state"] == "unavailable"
            continue
        disponiveis += 1
        ficha = {**f["physical"], **f["thermometer"]["limits"], "stock_value": f["master_data"]["stock_value"]}
        for nome in CAMPOS:
            if nome not in ficha:
                continue
            assert ficha[nome]["value"] == numero(lp.fields[nome]["value"]), (lp.material.code, nome)
            assert ficha[nome]["state"] == lp.fields[nome]["state"]
        assert f["classes"]["xyz"]["value"] == lp.sheet["classification_view"]["effective"]["xyz"]
    assert disponiveis == 15


def test_sinais_predicados_do_prototipo() -> None:
    def campo(v: str | None) -> dict:
        return {"value": None if v is None else Decimal(v), "state": "unavailable" if v is None else "available"}

    def ativos(**valores: str | None) -> dict:
        base = dict.fromkeys(("stock_quantity", "reorder_point", "maximum_stock", "coverage_days", "turnover"))
        base.update(valores)
        return {s["code"]: s["active"] for s in sinais({k: campo(v) for k, v in base.items()}, None)}

    a = ativos(stock_quantity="-1")
    assert (a["AM-EST-001"], a["AM-REP-001"], a["AM-EST-002"]) == (True, False, None)
    a = ativos(stock_quantity="3", reorder_point="5", maximum_stock="9")
    assert (a["AM-EST-001"], a["AM-REP-001"], a["AM-EST-002"]) == (False, True, False)
    a = ativos(stock_quantity="3")  # sem PP: reposição não avaliada (não é "normal")
    assert a["AM-REP-001"] is None
    assert ativos(coverage_days="400")["AM-COB-001"] is True
    assert ativos(turnover="0")["AM-GIR-001"] is True
    assert ativos()["AM-DAD-001"] is None and ativos()["AM-PAR-001"] is None
    param = SimpleNamespace(manual_safety_stock=None, manual_reorder_point=Decimal(4), manual_maximum_stock=None)
    assert {s["code"]: s["active"] for s in sinais({k: campo(None) for k in (
        "stock_quantity", "reorder_point", "maximum_stock", "coverage_days", "turnover")}, param)}["AM-PAR-001"] is True
