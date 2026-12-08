"""Materiais e busca global (/api/v1/materiais, /materiais/excel, /busca) no PostgreSQL.

Massa: tests.test_visao_geral.semear (000001 abaixo do PP, 000002 saldo negativo, 000003 acima do
máximo, 000004 sem unidade, 000009 sem dados mestres).
"""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_visao_geral import semear
from tests.test_visao_geral_api import CHAVES_POSICAO, pronta

URL = "/api/v1/materiais"
CHAVES = {"conclusao", "filtros", "itens", "total", "total_catalogo", "pagina", "paginas", "limite", "metricas"}


def _pronto(client: TestClient, ws: int, papel: str = "dono") -> None:
    assert pronta(client, ws, papel).status_code == 200


def _codigos(resposta) -> list[str]:
    return [i["code"] for i in resposta.json()["itens"]]


def test_formato_e_numeros_iguais_aos_da_visao_geral(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _pronto(client, ws)
    visao = client.get("/api/v1/visao-geral", headers=cabecalhos(ws)).json()
    r = client.get(URL, headers=cabecalhos(ws))
    assert r.status_code == 200, r.text
    p = r.json()
    assert set(p) == CHAVES
    assert all(set(i) == CHAVES_POSICAO for i in p["itens"])
    assert p["metricas"] == {"estado": "disponivel", "motivo": None}
    assert (p["total"], p["total_catalogo"], p["pagina"], p["paginas"], p["limite"]) == (5, 5, 1, 1, 100)
    assert _codigos(r) == ["000001", "000002", "000003", "000004", "000009"]  # zeros à esquerda
    assert p["conclusao"] == {"tipo": "catalogo_com_posicoes", "valores": {
        "posicoes": 5, "locais": 2, "pedem_reposicao": visao["kpis"]["abaixo_pp"]["valores"]["posicoes"],
        "sem_giro_180_dias": None}}
    contagens = {f["id"]: f["contagem"] for f in p["filtros"]}
    assert contagens["abaixo_pp"] == visao["kpis"]["abaixo_pp"]["valores"]["posicoes"] == 1
    assert contagens["saldo_negativo"] == visao["kpis"]["saldo_negativo"]["valores"]["posicoes"] == 1
    negativo = next(i for i in p["itens"] if i["code"] == "000002")
    assert negativo["stock_quantity"] == "-3" and negativo["situacao"] == "ruptura"
    sem_md = next(i for i in p["itens"] if i["code"] == "000009")
    assert sem_md["stock_quantity"] is None and sem_md["situacao"] == "sem_calculo"  # ausente ≠ zero


def test_filtros_busca_e_pagina(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _pronto(client, ws)
    h = cabecalhos(ws)
    assert _codigos(client.get(URL, params={"filtro": "abaixo_pp"}, headers=h)) == ["000001"]
    assert _codigos(client.get(URL, params={"filtro": "saldo_negativo"}, headers=h)) == ["000002"]
    assert _codigos(client.get(URL, params={"sinal": "acima_maximo"}, headers=h)) == ["000003"]
    assert _codigos(client.get(URL, params={"sinal": "preco_ausente"}, headers=h)) == []  # regra pendente
    assert "000009" in _codigos(client.get(URL, params={"filtro": "sem_calculo"}, headers=h))
    assert _codigos(client.get(URL, params={"q": "0000 02"}, headers=h)) == ["000002"]  # com espaços
    assert _codigos(client.get(URL, params={"q": "peça genérica 000003"}, headers=h)) == ["000003"]
    # valor fora da lista é ignorado
    assert client.get(URL, params={"filtro": "xyz", "abc": "Z"}, headers=h).json()["total"] == 5
    vazia = client.get(URL, params={"pagina": 2}, headers=h).json()
    assert vazia["itens"] == [] and vazia["paginas"] == 1
    assert client.get(URL, params={"pagina": 0}, headers=h).status_code == 422


def test_catalogo_continua_enquanto_calcula(client: TestClient, app_engine: Engine) -> None:
    """RB-LEI-04: sem a leitura pronta, o catálogo vem do banco, sem métricas e sem zero."""
    ws, _ = semear(app_engine)
    r = client.get(URL, params={"q": "000001"}, headers=cabecalhos(ws))
    assert r.status_code == 200
    p = r.json()
    assert p["metricas"]["estado"] == "indisponivel" and p["metricas"]["motivo"]
    assert _codigos(r) == ["000001"] and p["itens"][0]["stock_quantity"] is None
    assert all(f["contagem"] is None for f in p["filtros"])
    # o cálculo foi agendado: a consulta seguinte já tem as métricas
    assert client.get(URL, headers=cabecalhos(ws)).json()["metricas"]["estado"] == "disponivel"


def test_espaco_vazio(client: TestClient, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        ws = criar_espaco(db, "Vazio")
        db.commit()
    p = client.get(URL, headers=cabecalhos(ws)).json()
    assert p["conclusao"] == {"tipo": "catalogo_vazio", "valores": {}} and p["itens"] == [] and p["paginas"] == 0


def test_cache_de_formato_antigo_e_recalculado(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _pronto(client, ws)
    with app_engine.begin() as conn:  # leitura gravada antes de Materiais existir (sem "posicoes")
        conn.execute(text("UPDATE visao_geral_leituras SET payload = payload - 'formato' - 'posicoes' "
                          "WHERE workspace_id = :w"), {"w": ws})
    assert client.get("/api/v1/visao-geral", headers=cabecalhos(ws)).status_code == 202
    assert client.get(URL, headers=cabecalhos(ws)).json()["metricas"]["estado"] == "disponivel"


def test_busca(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _pronto(client, ws)
    h = cabecalhos(ws)
    sem_texto = client.get("/api/v1/busca", headers=h).json()
    assert sem_texto["posicoes"] == [] and [a["filtro"] for a in sem_texto["atalhos"]] == [
        "abaixo_pp", "saldo_negativo", "parados"]
    assert sem_texto["atalhos"][1]["posicoes"] == 1
    r = client.get("/api/v1/busca", params={"q": "000002"}, headers=h).json()
    assert r["atalhos"] is None and r["posicoes"][0]["code"] == "000002"
    assert set(r["posicoes"][0]) == {"material_id", "code", "short_description", "location_name", "situacao",
                                     "classe"}
    todos = client.get("/api/v1/busca", params={"q": "peça"}, headers=h).json()
    assert todos["total"] == 4 and len(todos["posicoes"]) == 4  # 000009 não tem descrição


def test_excel_do_conjunto_filtrado(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _pronto(client, ws)
    r = client.get(f"{URL}/excel", params={"filtro": "saldo_negativo"}, headers=cabecalhos(ws))
    assert r.status_code == 200
    assert r.headers["content-disposition"].startswith('attachment; filename="materiais-')
    linhas = list(load_workbook(io.BytesIO(r.content))["Posições"].iter_rows(values_only=True))
    assert [l[0] for l in linhas[1:]] == ["000002"]
    assert client.get(f"{URL}/excel", headers=cabecalhos(ws, "leitura")).status_code == 403
    assert client.get(URL, headers=cabecalhos(ws, "leitura")).status_code == 200


def test_acesso_cruzado(client: TestClient, app_engine: Engine) -> None:
    a, _ = semear(app_engine)
    with Session(app_engine) as db:
        b = criar_espaco(db, "Outro")
        db.commit()
    with app_engine.begin() as conn:
        conn.execute(text("INSERT INTO materials (workspace_id, code, location) VALUES (:w, '000777', '3001')"),
                     {"w": b})
    _pronto(client, a)
    _pronto(client, b)
    hb = cabecalhos(b)
    assert _codigos(client.get(URL, headers=hb)) == ["000777"]
    assert client.get(URL, params={"q": "000002"}, headers=hb).json()["total"] == 0
    assert client.get("/api/v1/busca", params={"q": "000002"}, headers=hb).json()["total"] == 0
    xb = load_workbook(io.BytesIO(client.get(f"{URL}/excel", headers=hb).content))
    assert [r[0] for r in xb["Posições"].iter_rows(min_row=2, values_only=True)] == ["000777"]
    assert _codigos(client.get(URL, params={"q": "000777"}, headers=cabecalhos(a))) == []


def test_sem_login(client: TestClient) -> None:
    for caminho in (URL, f"{URL}/excel", "/api/v1/busca"):
        assert client.get(caminho).status_code == 401
