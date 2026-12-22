"""Regras do produto sobre o V3 (decisões do Sander, 22/12/2026; app/services/regras_produto.py).

Cenário da 1ª bateria humana (TOP10), com massa SINTÉTICA: 10 posições com o mesmo período, uma
sem movimento, uma sem preço e outra com preço zero, MD sem Data inicial do saldo e sem σLT/R.
Antes dessas regras, nada calculava (período NC sem a data inicial; com ela, a ABC das 10 travada
pela posição sem movimento).
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.motor.approved_classifications import classify_approved
from app.motor.classifications import DEFAULT_CLASSIFICATION_SETTINGS
from app.services import regras_produto
from app.services.analise_material import carregar_populacao
from tests.importacao.planilhas import csv_bytes
from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_importacao_api import confirmar, enviar, mapeamento_auto, previa
from tests.test_visao_geral_api import pronta

CAB = ["Código", "Local", "Descrição", "Unidade", "Data inicial do saldo", "Data final do saldo", "Saldo final",
       "Preço médio", "Lead time (dias)", "Variação do prazo (σLT, dias)", "Revisão (R, dias)"]
PARADO, SEM_PRECO, PRECO_ZERO, COM_SIGMA = "000007", "000003", "000004", "000009"


def _md(*, inicio: str = "") -> list[list[Any]]:
    linhas: list[list[Any]] = [CAB]
    for i in range(1, 11):
        code = f"{i:06d}"
        preco = "" if code == SEM_PRECO else "0" if code == PRECO_ZERO else str(10 * i)
        sigma, revisao = ("2", "15") if code == COM_SIGMA else ("", "")
        linhas.append([code, "1001", f"Peça genérica {i}", "UN", inicio, "30/06/2026", "20", preco, "10",
                       sigma, revisao])
    return linhas


def _movimentos() -> list[list[Any]]:
    """Uma entrada em 05/01 e saídas a cada 4 dias até junho, em todas menos a PARADO."""
    linhas: list[list[Any]] = [["Código", "Local", "Data", "Tipo movimento", "Quantidade"]]
    for i in range(1, 11):
        code = f"{i:06d}"
        if code == PARADO:
            continue
        linhas.append([code, "1001", "05/01/2026", "E", "100"])
        for d in range(6, 180, 4):
            linhas.append([code, "1001", (date(2026, 1, 1) + timedelta(days=d)).strftime("%d/%m/%Y"), "S", str(i)])
    return linhas


def _carregar(client: TestClient, ws: int, conteudo: bytes, dataset: str) -> dict:
    r = enviar(client, ws, conteudo, f"{dataset}.csv", dataset)
    assert r.status_code == 201, r.text
    aid = r.json()["arquivo_id"]
    p = previa(client, ws, aid, mapeamento_auto(client, ws, aid))
    assert p.status_code == 200, p.text
    assert confirmar(client, ws, aid).status_code == 202
    return p.json()


def _espaco(app_engine: Engine, nome: str = "Regras") -> int:
    with Session(app_engine) as db:
        ws = criar_espaco(db, nome)
        db.commit()
    return ws


def _ids(app_engine: Engine, ws: int) -> dict[str, int]:
    with app_engine.connect() as conn:
        return dict(conn.execute(text("SELECT code, id FROM materials WHERE workspace_id = :w"), {"w": ws}).all())


def test_bateria_top10_calcula_com_as_regras_do_produto(client: TestClient, app_engine: Engine) -> None:
    ws = _espaco(app_engine)
    p = _carregar(client, ws, csv_bytes(_md()), "master_data")
    assert (p["prontas"], p["com_erro"], p["sem_data_inicial"]) == (10, 0, 10)  # aviso na prévia
    _carregar(client, ws, csv_bytes(_movimentos()), "movements")

    v = pronta(client, ws).json()
    etapas = {e["id"]: e["concluida"] for e in v["implantacao"]["etapas"]}
    assert etapas["nivel_servico"] is True
    # Período: do movimento mais antigo do espaço (05/01) à data final do MD.
    assert v["contexto"]["periodo"] == {"inicio": "2026-01-05", "fim": "2026-06-30"}
    assert v["kpis"]["movimento"]["estado"] == "disponivel"

    ids = _ids(app_engine, ws)
    with Session(app_engine) as db:
        pop = carregar_populacao(db, ws)
    classes = {code: pop.classes[mid] for code, mid in ids.items()}
    assert all(c["status"] == "available" and c["reason"] is None for c in classes.values())
    # Sem movimento: D e PQR S, sem travar as outras.
    assert (classes[PARADO]["abc_consumption"], classes[PARADO]["output_grade"]) == ("D", "S")
    assert classes[PARADO]["product_rule"] == "no_movement_class_d"
    # Preço vazio ou zero: R$ 0,01 só na ABC (origem marcada); o MD continua como veio.
    for code in (SEM_PRECO, PRECO_ZERO):
        assert classes[code]["cost_source"] == "system_default"
        assert classes[code]["abc_consumption"] in ("A", "B", "C")
    assert classes["000001"]["cost_source"] == "master_accounting"
    with app_engine.connect() as conn:
        precos = dict(conn.execute(text(
            "SELECT m.code, d.average_price FROM material_master_data d JOIN materials m ON m.id = d.material_id "
            "WHERE d.workspace_id = :w AND m.code IN (:a, :b)"), {"w": ws, "a": SEM_PRECO, "b": PRECO_ZERO}).all())
        datas = conn.execute(text("SELECT count(*) FROM material_master_data WHERE workspace_id = :w "
                                  "AND initial_stock_date IS NULL"), {"w": ws}).scalar_one()
    assert precos == {SEM_PRECO: None, PRECO_ZERO: Decimal(0)} and datas == 10  # nada gravado

    # Saúde dos dados avisa o que foi assumido.
    saude = {x["causa"]: x for x in client.get("/api/v1/saude-dados", headers=cabecalhos(ws)).json()["pendencias"]}
    assert saude["sem_preco"]["posicoes"] == 2 and saude["data_inicial_assumida"]["posicoes"] == 10
    assert saude["data_inicial_assumida"]["tipo"] == "informativa"
    assert saude["sem_movimento"]["posicoes"] == 1 and saude["sem_movimento"]["travam_abc"] is None


def test_pareto_das_outras_igual_ao_v3_sem_a_posicao_parada(client: TestClient, app_engine: Engine) -> None:
    """Item de valor zero não muda o Pareto: as classes das outras são as do motor V3 rodado só com
    elas (com a data e o preço já preenchidos)."""
    ws = _espaco(app_engine)
    md = _md(inicio="05/01/2026")
    for linha in md[1:]:
        if linha[0] in (SEM_PRECO, PRECO_ZERO):
            linha[7] = "0,01"
    _carregar(client, ws, csv_bytes(md), "master_data")
    _carregar(client, ws, csv_bytes(_movimentos()), "movements")
    with Session(app_engine) as db:
        pop = carregar_populacao(db, ws)
        outras = [m for m in pop.materials if m.code != PARADO]
        v3 = classify_approved(outras, pop.masters, pop.grouped, DEFAULT_CLASSIFICATION_SETTINGS)
    for m in outras:
        assert pop.classes[m.id]["abc_consumption"] == v3[m.id]["abc_consumption"], m.code
        assert pop.classes[m.id]["output_grade"] == v3[m.id]["output_grade"], m.code


def test_sigma_lt_e_revisao_do_md_e_padrao(client: TestClient, app_engine: Engine) -> None:
    ws = _espaco(app_engine)
    _carregar(client, ws, csv_bytes(_md()), "master_data")
    _carregar(client, ws, csv_bytes(_movimentos()), "movements")
    ids = _ids(app_engine, ws)
    with app_engine.connect() as conn:
        p = conn.execute(text("SELECT lead_time_std_dev, review_period_days FROM planning_parameters "
                              "WHERE material_id = :m"), {"m": ids[COM_SIGMA]}).one()
        vazio = conn.execute(text("SELECT lead_time_std_dev, review_period_days FROM planning_parameters "
                                  "WHERE material_id = :m"), {"m": ids["000001"]}).one()
    assert (p[0], p[1]) == (Decimal(2), 15) and (vazio[0], vazio[1]) == (None, None)
    pronta(client, ws)

    def md(code: str) -> dict:
        r = client.get(f"/api/v1/materials/{ids[code]}/sheet", headers=cabecalhos(ws))
        assert r.status_code == 200, r.text
        return r.json()["master_data"]

    padrao = md("000001")
    assert (padrao["lead_time_std_dev"]["value"], padrao["lead_time_std_dev"]["source"]) == ("0.5", "agro_mro_default")
    assert (padrao["review_period_days"]["value"], padrao["review_period_days"]["source"]) == (30, "agro_mro_default")
    assert padrao["initial_stock_date"] == {"value": "2026-01-05", "state": "available",
                                            "source": "oldest_movement", "reason": None}
    informado = md(COM_SIGMA)
    assert Decimal(informado["lead_time_std_dev"]["value"]) == 2
    assert informado["lead_time_std_dev"]["source"] == "planning_parameter"
    assert informado["review_period_days"]["value"] == 15
    assert informado["review_period_days"]["source"] != "agro_mro_default"

    # Com σLT, TMEA e Raiz tradicional deixam de ser NC; com R, o EM do motor sai.
    a = client.post(f"/api/v1/materials/{ids['000001']}/analysis", headers=cabecalhos(ws), json={})
    assert a.status_code == 200, a.text
    corpo = a.json()
    assert corpo["parameters"]["lead_time_std_dev"]["source"] == "agro_mro_default"
    metodos = {m["key"]: m for m in corpo["scenarios"]["engine"]["calculation_methods"]["safety_stock"]["rows"]}
    assert metodos["tmea"]["value"] is not None and metodos["root_traditional"]["value"] is not None
    assert corpo["scenarios"]["engine"]["maximum_stock"]["state"] == "available"


def test_revisao_fora_da_faixa_e_sigma_negativo_sao_erro(client: TestClient, app_engine: Engine) -> None:
    ws = _espaco(app_engine)
    linhas = _md(inicio="05/01/2026")[:3]
    linhas[1][9], linhas[2][10] = "-1", "400"
    aid = enviar(client, ws, csv_bytes(linhas), "md.csv").json()["arquivo_id"]
    p = previa(client, ws, aid).json()
    assert p["com_erro"] == 2 and {e["campo"] for e in p["erros"]} == {"lead_time_std_dev", "review_period_days"}


def test_data_mais_antiga_e_so_do_proprio_espaco(client: TestClient, app_engine: Engine) -> None:
    outro = _espaco(app_engine, "Outro")
    antigo = [["Código", "Local", "Data", "Tipo movimento", "Quantidade"], ["000001", "1001", "02/01/2025", "E", "1"]]
    _carregar(client, outro, csv_bytes(_md(inicio="01/01/2025")), "master_data")
    _carregar(client, outro, csv_bytes(antigo), "movements")
    ws = _espaco(app_engine)
    _carregar(client, ws, csv_bytes(_md()), "master_data")
    _carregar(client, ws, csv_bytes(_movimentos()), "movements")
    assert pronta(client, ws).json()["contexto"]["periodo"]["inicio"] == "2026-01-05"


def test_sem_nenhum_movimento_a_data_continua_nc(client: TestClient, app_engine: Engine) -> None:
    ws = _espaco(app_engine)
    _carregar(client, ws, csv_bytes(_md()), "master_data")
    v = pronta(client, ws).json()
    assert v["contexto"]["periodo"] is None
    assert regras_produto.com_datas_assumidas({1: None}, None) == {1: None}
