"""Casos de controle (/api/v1/casos-controle) no PostgreSQL. Massa: tests.test_visao_geral.semear."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_visao_geral import semear
from tests.test_visao_geral_api import pronta

URL = "/api/v1/casos-controle"
CHAVES = {"casos", "posicoes", "casos_com_posicoes", "personalizados"}
CHAVES_CASO = {"codigo", "gravidade", "nome", "descricao", "acao_padrao", "acao", "observacao", "origem",
               "alterado_em", "sinal", "filtro", "posicoes", "motivo"}
ORDEM = ["AM-EST-001", "AM-REP-001", "AM-EST-002", "AM-DAD-001", "AM-DAD-002", "AM-COB-001", "AM-GIR-001",
         "AM-PAR-001"]


def _caso(corpo: dict, codigo: str) -> dict:
    return next(c for c in corpo["casos"] if c["codigo"] == codigo)


def test_formato_e_padrao(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    pronta(client, ws)
    r = client.get(URL, headers=cabecalhos(ws, "leitura"))
    assert r.status_code == 200, r.text
    g = r.json()
    assert set(g) == CHAVES and all(set(c) == CHAVES_CASO for c in g["casos"])
    assert [c["codigo"] for c in g["casos"]] == ORDEM
    assert g["personalizados"] == 0 and g["posicoes"] == 5
    neg = _caso(g, "AM-EST-001")
    assert (neg["gravidade"], neg["nome"], neg["origem"], neg["observacao"]) == (
        "critico", "Saldo negativo", "padrao", None)
    assert neg["acao"] == neg["acao_padrao"] == "Revise o saldo inicial e as movimentações deste item."
    assert (neg["sinal"], neg["filtro"]) == ("saldo_negativo", "saldo_negativo")
    assert _caso(g, "AM-COB-001")["sinal"] is None  # sem sinal na Visão geral nem filtro em Materiais
    assert _caso(g, "AM-PAR-001")["gravidade"] == "informativo"


def test_contagens_batem_com_a_visao_geral(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    visao = pronta(client, ws).json()
    g = client.get(URL, headers=cabecalhos(ws)).json()
    for s in visao["sinais"]:
        caso = next(c for c in g["casos"] if c["sinal"] == s["codigo"])
        assert caso["posicoes"] == s["posicoes"], s["codigo"]
    # Regra pendente no protótipo: nunca vira zero.
    for codigo in ("AM-DAD-001", "AM-DAD-002"):
        assert _caso(g, codigo)["posicoes"] is None and "Regra em definição" in _caso(g, codigo)["motivo"]
    assert _caso(g, "AM-EST-001")["posicoes"] >= 1
    regras = client.get("/api/v1/regras", headers=cabecalhos(ws)).json()
    assert regras["alertas_ativos"] == sum(c["posicoes"] or 0 for c in g["casos"])
    assert g["casos_com_posicoes"] == sum(1 for c in g["casos"] if c["posicoes"])


def test_enquanto_calcula_contagens_null(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    g = client.get(URL, headers=cabecalhos(ws)).json()
    assert g["posicoes"] is None and g["casos_com_posicoes"] is None
    assert all(c["posicoes"] is None and c["motivo"] for c in g["casos"])
    assert _caso(g, "AM-EST-001")["motivo"].startswith("As contagens estão sendo calculadas")
    assert client.get(URL, headers=cabecalhos(ws)).json()["posicoes"] == 5


def test_espaco_vazio_sem_dados(client: TestClient, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        ws = criar_espaco(db, "Vazio")
        db.commit()
    pronta(client, ws)
    g = client.get(URL, headers=cabecalhos(ws)).json()
    assert g["posicoes"] == 0
    assert _caso(g, "AM-EST-001")["posicoes"] is None and _caso(g, "AM-EST-001")["motivo"] == "Nenhum dado importado ainda"


def test_salvar_e_voltar_ao_padrao(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    h = cabecalhos(ws, "analista")
    r = client.put(f"{URL}/AM-EST-001", json={"acao": "  Chamar o almoxarife e recontar.  ",
                                              "observacao": "Conferir com o turno da noite"}, headers=h)
    assert r.status_code == 200, r.text
    caso = _caso(r.json(), "AM-EST-001")
    assert (caso["acao"], caso["observacao"], caso["origem"]) == (
        "Chamar o almoxarife e recontar.", "Conferir com o turno da noite", "cliente")
    assert caso["alterado_em"].endswith("Z") and r.json()["personalizados"] == 1
    # Só a observação, com a ação padrão: continua do cliente.
    padrao = caso["acao_padrao"]
    r = client.put(f"{URL}/AM-EST-001", json={"acao": padrao, "observacao": "Só nota"}, headers=h)
    assert (_caso(r.json(), "AM-EST-001")["origem"], _caso(r.json(), "AM-EST-001")["observacao"]) == (
        "cliente", "Só nota")
    # Ação igual ao padrão e observação vazia: volta ao padrão (não guarda cópia).
    r = client.put(f"{URL}/AM-EST-001", json={"acao": padrao, "observacao": "   "}, headers=h)
    assert _caso(r.json(), "AM-EST-001")["origem"] == "padrao" and r.json()["personalizados"] == 0
    client.put(f"{URL}/AM-GIR-001", json={"acao": "Avaliar alienação."}, headers=h)
    r = client.delete(f"{URL}/AM-GIR-001", headers=h)
    assert r.status_code == 200
    gir = _caso(r.json(), "AM-GIR-001")
    assert (gir["origem"], gir["acao"], gir["observacao"], gir["alterado_em"]) == (
        "padrao", gir["acao_padrao"], None, None)


def test_nao_muda_o_calculo(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    pronta(client, ws)
    with app_engine.connect() as conn:
        antes = conn.execute(text("SELECT data_version FROM workspaces WHERE id = :w"), {"w": ws}).scalar_one()
    client.put(f"{URL}/AM-EST-001", json={"acao": "Outra ação"}, headers=cabecalhos(ws))
    with app_engine.connect() as conn:
        depois = conn.execute(text("SELECT data_version FROM workspaces WHERE id = :w"), {"w": ws}).scalar_one()
    assert antes == depois
    assert client.get("/api/v1/visao-geral", headers=cabecalhos(ws)).status_code == 200  # cache segue valendo


def test_validacoes(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    h = cabecalhos(ws)
    assert client.put(f"{URL}/AM-XXX-999", json={"acao": "x"}, headers=h).status_code == 404
    assert client.delete(f"{URL}/AM-XXX-999", headers=h).status_code == 404
    vazio = client.put(f"{URL}/AM-EST-001", json={"acao": "   "}, headers=h)
    assert vazio.status_code == 422 and vazio.json()["detail"]["code"] == "texto_invalido"
    assert client.put(f"{URL}/AM-EST-001", json={"acao": "a" * 301}, headers=h).status_code == 422
    assert client.put(f"{URL}/AM-EST-001", json={"acao": "a" * 300}, headers=h).status_code == 200
    assert client.put(f"{URL}/AM-EST-001", json={"acao": "a", "observacao": "o" * 501}, headers=h).status_code == 422
    assert client.put(f"{URL}/AM-EST-001", json={"acao": "a", "extra": 1}, headers=h).status_code == 422
    # Texto fica como digitado (o front mostra como texto, nunca como HTML).
    r = client.put(f"{URL}/AM-EST-001", json={"acao": "<b>=SOMA(A1)</b>"}, headers=h)
    assert _caso(r.json(), "AM-EST-001")["acao"] == "<b>=SOMA(A1)</b>"


def test_permissoes(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    corpo = {"acao": "Nova ação"}
    assert client.get(URL).status_code == 401
    assert client.put(f"{URL}/AM-EST-001", json=corpo, headers=cabecalhos(ws, "leitura")).status_code == 403
    assert client.delete(f"{URL}/AM-EST-001", headers=cabecalhos(ws, "leitura")).status_code == 403
    assert client.get(URL, headers=cabecalhos(ws, "leitura")).status_code == 200
    with Session(app_engine) as db:
        so_leitura = criar_espaco(db, "Vencido", plano="somente_leitura")
        db.commit()
    assert client.put(f"{URL}/AM-EST-001", json=corpo, headers=cabecalhos(so_leitura)).status_code == 403
    assert client.get(URL, headers=cabecalhos(so_leitura)).status_code == 200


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
    client.put(f"{URL}/AM-EST-001", json={"acao": "Só do espaço A", "observacao": "nota A"}, headers=cabecalhos(a))
    gb = client.get(URL, headers=cabecalhos(b)).json()
    neg_b = _caso(gb, "AM-EST-001")
    assert (neg_b["origem"], neg_b["observacao"], gb["personalizados"], gb["posicoes"]) == ("padrao", None, 0, 1)
    assert _caso(client.get(URL, headers=cabecalhos(a)).json(), "AM-EST-001")["acao"] == "Só do espaço A"
    # B não apaga nem muda a ação de A (cada um escreve só no próprio espaço).
    client.delete(f"{URL}/AM-EST-001", headers=cabecalhos(b))
    client.put(f"{URL}/AM-EST-001", json={"acao": "Do B"}, headers=cabecalhos(b))
    ga = client.get(URL, headers=cabecalhos(a)).json()
    assert _caso(ga, "AM-EST-001")["acao"] == "Só do espaço A"
    with app_engine.connect() as conn:
        linhas = conn.execute(text("SELECT workspace_id, action FROM control_case_preferences ORDER BY workspace_id")).all()
    assert [tuple(r) for r in linhas] == [(a, "Só do espaço A"), (b, "Do B")]
