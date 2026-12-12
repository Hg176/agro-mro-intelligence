"""Nível de serviço (/api/v1/nivel-servico) no PostgreSQL. Massa: tests.test_visao_geral.semear."""

from __future__ import annotations

from decimal import Decimal
from statistics import NormalDist

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.motor.approved_service import standard_matrix
from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_visao_geral import semear
from tests.test_visao_geral_api import pronta

URL = "/api/v1/nivel-servico"
CHAVES = {"conclusao", "origem", "versao", "referencia", "casos_declarados", "casos", "posicoes_por_linha"}
CHAVES_CASO = {"case", "pqr", "abc", "xyz", "service_level", "fator_z", "faixa", "origem", "referencia_v3",
               "diferente_da_v3", "versao", "fracao_barra_z"}
V3 = {r["case"]: r["service_level"] for r in standard_matrix()["rows"]}


def _caso(g: dict, codigo: str) -> dict:
    return next(c for c in g["casos"] if c["case"] == codigo)


def _versao_dados(engine: Engine, ws: int) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT data_version FROM workspaces WHERE id = :w"), {"w": ws}).scalar_one()


def _ns_da_posicao(client: TestClient, ws: int, material_id: int) -> dict:
    r = client.post(f"/api/v1/materials/{material_id}/analysis", headers=cabecalhos(ws))
    assert r.status_code == 200, r.text
    return r.json()["parameters"]["service_level"]


def test_formato_e_referencia_v3(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    pronta(client, ws)
    r = client.get(URL, headers=cabecalhos(ws, "leitura"))
    assert r.status_code == 200, r.text
    g = r.json()
    assert set(g) == CHAVES and len(g["casos"]) == 75
    assert all(set(c) == CHAVES_CASO for c in g["casos"])
    assert (g["origem"], g["versao"], g["casos_declarados"]) == ("v3", 0, 0)
    assert g["referencia"] == standard_matrix()["version"]
    assert g["conclusao"]["tipo"] == "referencia_v3"
    pax = _caso(g, "PAX")
    z = Decimal(repr(NormalDist().inv_cdf(0.707))).quantize(Decimal("0.01"))
    assert pax == {"case": "PAX", "pqr": "P", "abc": "A", "xyz": "X", "service_level": "0.707",
                   "fator_z": str(z), "faixa": 1, "origem": "v3", "referencia_v3": "0.707",
                   "diferente_da_v3": False, "versao": None, "fracao_barra_z": "0.18"}
    assert all(c["service_level"] == str(Decimal(V3[c["case"]]).normalize()) or
               Decimal(c["service_level"]) == Decimal(V3[c["case"]]) for c in g["casos"])
    # Contagens da leitura da Visão geral (4 posições com MD e classes).
    assert sum(g["posicoes_por_linha"].values()) >= 1


def test_impacto_e_validacao_da_meta(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    r = client.get(f"{URL}/impacto", params={"caso": "PAX", "meta": "97.5"}, headers=cabecalhos(ws, "leitura"))
    assert r.status_code == 200, r.text
    i = r.json()
    assert i["fator_z_novo"] == "1.96" and i["fator_z_atual"] == "0.54"
    assert i["variacao_percentual"] == str(round((Decimal("1.96") / Decimal("0.54") - 1) * 100))
    assert i["fracao_barra_nova"] == "0.6533"
    for meta in ("40", "100", "97.555", "abc", ""):
        assert client.get(f"{URL}/impacto", params={"caso": "PAX", "meta": meta},
                          headers=cabecalhos(ws)).status_code == 422
    assert client.get(f"{URL}/impacto", params={"caso": "XXX", "meta": "90"}, headers=cabecalhos(ws)).status_code == 404
    zero = client.get(f"{URL}/impacto", params={"caso": "PAX", "meta": "0"}, headers=cabecalhos(ws)).json()
    assert zero["fator_z_novo"] is None and zero["variacao_percentual"] is None


def test_primeira_meta_copia_a_v3_e_so_muda_o_caso(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    antes = _versao_dados(app_engine, ws)
    r = client.put(f"{URL}/casos/PAX", json={"meta_percentual": "97.5", "versao": 0}, headers=cabecalhos(ws))
    assert r.status_code == 200, r.text
    g = r.json()
    assert (g["origem"], g["versao"], g["casos_declarados"]) == ("propria", 1, 75)
    assert g["conclusao"] == {"tipo": "matriz_propria_completa", "valores": {"casos_declarados": 75}}
    pax = _caso(g, "PAX")
    assert (pax["service_level"], pax["origem"], pax["diferente_da_v3"], pax["faixa"]) == ("0.975", "cliente", True, 3)
    outros = [c for c in g["casos"] if c["case"] != "PAX"]
    assert all(c["origem"] == "v3_adotada" and not c["diferente_da_v3"] for c in outros)
    assert _versao_dados(app_engine, ws) == antes + 1  # Visão geral e casos leem a matriz nova
    # Versão velha: 409, nada muda.
    r = client.put(f"{URL}/casos/PAY", json={"meta_percentual": "90", "versao": 0}, headers=cabecalhos(ws))
    assert r.status_code == 409
    assert _caso(client.get(URL, headers=cabecalhos(ws)).json(), "PAY")["origem"] == "v3_adotada"
    # Meta inválida: 422; caso inexistente: 404.
    assert client.put(f"{URL}/casos/PAY", json={"meta_percentual": "45", "versao": 1},
                      headers=cabecalhos(ws)).status_code == 422
    assert client.put(f"{URL}/casos/ZZZ", json={"meta_percentual": "90", "versao": 1},
                      headers=cabecalhos(ws)).status_code == 404
    with app_engine.connect() as conn:
        mudancas = conn.execute(text("SELECT acao, case_code, antes, depois FROM service_level_changes "
                                     "WHERE workspace_id = :w"), {"w": ws}).all()
    assert [(a, c, d) for a, c, _, d in mudancas] == [("salvar", "PAX", Decimal("0.975"))]
    assert mudancas[0][2] == Decimal(V3["PAX"])


def test_remover_deixa_nc_e_adotar_v3_volta(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    client.put(f"{URL}/casos/PAX", json={"meta_percentual": "90", "versao": 0}, headers=cabecalhos(ws))
    r = client.delete(f"{URL}/casos/QBY", params={"versao": 1}, headers=cabecalhos(ws))
    assert r.status_code == 200, r.text
    g = r.json()
    assert _caso(g, "QBY")["service_level"] is None and _caso(g, "QBY")["origem"] is None
    assert g["conclusao"] == {"tipo": "matriz_propria_com_nc", "valores": {"casos_declarados": 74, "casos_nc": 1}}
    previa = client.get(f"{URL}/adocao-v3", headers=cabecalhos(ws)).json()
    assert previa == {"casos_a_incluir": 1, "configuracoes_a_substituir": 74, "valores_diferentes": 2,
                      "niveis_manuais_preservados": 0}
    assert client.post(f"{URL}/adocao-v3", json={"versao": 1}, headers=cabecalhos(ws)).status_code == 409
    g = client.post(f"{URL}/adocao-v3", json={"versao": 2}, headers=cabecalhos(ws)).json()
    assert g["versao"] == 3 and g["casos_declarados"] == 75
    assert all(c["origem"] == "v3_adotada" and not c["diferente_da_v3"] for c in g["casos"])


def test_o_motor_usa_a_matriz_do_espaco(client: TestClient, app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    ns = _ns_da_posicao(client, ws, ids["000001"])
    assert ns["source"] == "agro_mro_v3" and ns["case"] in V3
    caso = ns["case"]
    client.put(f"{URL}/casos/{caso}", json={"meta_percentual": "99", "versao": 0}, headers=cabecalhos(ws))
    ns = _ns_da_posicao(client, ws, ids["000001"])
    assert (ns["value"], ns["source"], ns["status"]) == ("0.99", "customer_matrix", "matrix")
    assert ns["matrix_version"] == f"agro-mro-ns-espaco-{ws}-v1"
    client.delete(f"{URL}/casos/{caso}", params={"versao": 1}, headers=cabecalhos(ws))
    ns = _ns_da_posicao(client, ws, ids["000001"])
    assert (ns["value"], ns["reason"]) == (None, "matrix_key_missing")


def test_papeis_e_plano(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    corpo = {"meta_percentual": "90", "versao": 0}
    assert client.put(f"{URL}/casos/PAX", json=corpo, headers=cabecalhos(ws, "leitura")).status_code == 403
    assert client.post(f"{URL}/adocao-v3", json={"versao": 0}, headers=cabecalhos(ws, "leitura")).status_code == 403
    assert client.delete(f"{URL}/casos/PAX", params={"versao": 0},
                         headers=cabecalhos(ws, "leitura")).status_code == 403
    assert client.put(f"{URL}/casos/PAX", json=corpo, headers=cabecalhos(ws, "analista")).status_code == 200
    with Session(app_engine) as db:
        so_leitura = criar_espaco(db, "Vencido", plano="somente_leitura")
        db.commit()
    assert client.put(f"{URL}/casos/PAX", json=corpo, headers=cabecalhos(so_leitura)).status_code == 403
    assert client.get(URL, headers=cabecalhos(so_leitura)).status_code == 200


def test_acesso_cruzado(client: TestClient, app_engine: Engine) -> None:
    a, ids = semear(app_engine)
    with Session(app_engine) as db:
        b = criar_espaco(db, "Outro")
        db.commit()
    client.put(f"{URL}/casos/PAX", json={"meta_percentual": "90", "versao": 0}, headers=cabecalhos(a))
    gb = client.get(URL, headers=cabecalhos(b)).json()
    assert (gb["origem"], gb["versao"]) == ("v3", 0) and _caso(gb, "PAX")["service_level"] == "0.707"
    assert gb["posicoes_por_linha"] == {}
    # B mexe na própria matriz sem tocar na de A.
    client.put(f"{URL}/casos/PAX", json={"meta_percentual": "60", "versao": 0}, headers=cabecalhos(b))
    assert _caso(client.get(URL, headers=cabecalhos(a)).json(), "PAX")["service_level"] == "0.9"
    assert _caso(client.get(URL, headers=cabecalhos(b)).json(), "PAX")["service_level"] == "0.6"
    # A análise de uma posição de A, pedida por B, continua 404.
    assert client.post(f"/api/v1/materials/{ids['000001']}/analysis", headers=cabecalhos(b)).status_code == 404


def test_sem_login(client: TestClient) -> None:
    assert client.get(URL).status_code == 401
    assert client.put(f"{URL}/casos/PAX", json={"meta_percentual": "90", "versao": 0},
                      headers={"X-Requested-With": "fetch"}).status_code in (401, 403)
