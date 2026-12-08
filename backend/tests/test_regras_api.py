"""Regras e letras, só leitura (/api/v1/regras) no PostgreSQL. Massa: tests.test_visao_geral.semear."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.motor.classifications import DEFAULT_CLASSIFICATION_SETTINGS
from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_visao_geral import semear
from tests.test_visao_geral_api import pronta

URL = "/api/v1/regras"
CHAVES = {"conclusao", "origem", "versao", "cortes", "padrao", "posicoes", "paineis", "versao_classificacoes",
          "versao_alertas", "alertas_ativos"}
ABAS = {"abc", "pqr_saidas", "pqr_entradas", "xyz", "comprabilidade", "item_novo"}


def test_formato_e_cortes_do_motor(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    assert pronta(client, ws).status_code == 200
    r = client.get(URL, headers=cabecalhos(ws, "leitura"))
    assert r.status_code == 200, r.text
    g = r.json()
    assert set(g) == CHAVES and set(g["paineis"]) == ABAS
    assert all(set(p) == {"exemplo", "contagens", "barra"} for p in g["paineis"].values())
    assert (g["origem"], g["versao"], g["conclusao"]["tipo"]) == ("agro_mro", 0, "padrao_agro_mro")
    assert g["cortes"] == g["padrao"] == {
        "abc_a_percentual": "80", "abc_b_percentual": "95", "pqr_saidas_q": "3", "pqr_saidas_p": "12",
        "pqr_entradas_q": "3", "pqr_entradas_p": "12", "item_novo_dias": 180}
    assert DEFAULT_CLASSIFICATION_SETTINGS["abc_a"] == 0.80  # a tela mostra o que o motor usa
    assert g["paineis"]["abc"]["barra"] == [{"letra": "A", "inicio": "0", "fim": "0.8"},
                                            {"letra": "B", "inicio": "0.8", "fim": "0.95"},
                                            {"letra": "C", "inicio": "0.95", "fim": "1"}]
    assert g["paineis"]["pqr_saidas"]["barra"][2] == {"letra": "P", "inicio": "0.5", "fim": "1"}
    assert "12 é o corte de P, ela é P (popular)." in g["paineis"]["pqr_saidas"]["exemplo"]
    assert g["posicoes"] == 5


def test_contagens_batem_com_a_visao_geral(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    visao = pronta(client, ws).json()
    g = client.get(URL, headers=cabecalhos(ws)).json()
    matriz = visao["matriz_abc_pqr"]["celulas"]
    for letra in ("A", "B", "C", "D"):
        assert g["paineis"]["abc"]["contagens"][letra] == sum(c["posicoes"] for c in matriz if c["coluna"] == letra)
    for letra in ("P", "Q", "R", "S"):
        assert g["paineis"]["pqr_saidas"]["contagens"][letra] == sum(
            c["posicoes"] for c in matriz if c["linha"] == letra)
    assert g["paineis"]["item_novo"]["contagens"] == {"N": g["paineis"]["pqr_saidas"]["contagens"]["N"]}
    assert g["alertas_ativos"] >= 3  # negativo, abaixo do PP, acima do máximo


def test_enquanto_calcula_sem_contagens(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    g = client.get(URL, headers=cabecalhos(ws)).json()
    assert g["paineis"]["abc"]["contagens"] is None and g["posicoes"] == 5
    assert client.get(URL, headers=cabecalhos(ws)).json()["paineis"]["abc"]["contagens"] is not None


def test_acesso_cruzado(client: TestClient, app_engine: Engine) -> None:
    a, _ = semear(app_engine)
    with Session(app_engine) as db:
        b = criar_espaco(db, "Outro")
        db.commit()
    with app_engine.begin() as conn:
        conn.execute(text("INSERT INTO materials (workspace_id, code, location) VALUES (:w, '000777', '3001')"),
                     {"w": b})
    pronta(client, a)
    pronta(client, b)
    assert client.get(URL, headers=cabecalhos(a)).json()["posicoes"] == 5
    gb = client.get(URL, headers=cabecalhos(b)).json()
    assert gb["posicoes"] == 1 and sum(gb["paineis"]["abc"]["contagens"].values()) == 0


def test_escrita_ainda_nao_existe_e_sem_login(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    assert client.put(f"{URL}/cortes", json={}, headers=cabecalhos(ws)).status_code in (404, 405)
    assert client.get(URL).status_code == 401
