"""Planejamento (/api/v1/planejamento) no PostgreSQL. Massa: tests.test_visao_geral.semear.

Na massa, 000001 (saldo 1 < PP 2) é a única posição abaixo do PP; 000004 não tem unidade
(ES/PP/EM NC); 000009 não tem Dados Mestres (análise indisponível).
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
from tests.test_visao_geral_api import pronta

URL = "/api/v1/planejamento"
CHAVES = {"conclusao", "filtro", "resumo", "filtros", "casos", "exportaveis", "sugestoes"}
CHAVES_CASO = {"id", "material_id", "code", "location", "location_name", "short_description", "status", "reason",
               "stale", "motivo_desatualizado", "proposta", "validated_at", "exported_at", "export_batch_id",
               "applied_at", "external_reference", "entra_no_proximo_excel"}
JUSTIFICATIVA = "Seguirei com o perfil de risco neste item."


def _ler(client: TestClient, ws: int, filtro: str = "active", papel: str = "dono") -> dict:
    r = client.get(URL, params={"filtro": filtro}, headers=cabecalhos(ws, papel))
    assert r.status_code == 200, r.text
    return r.json()


def _simular(client: TestClient, ws: int, material_id: int, perfil: str = "risk", **extra):
    return client.post(f"{URL}/simulacoes", json={"material_id": material_id, "perfil": perfil, **extra},
                       headers=cabecalhos(ws))


def _parametros(engine: Engine, ws: int) -> list[tuple]:
    with engine.connect() as conn:
        return conn.execute(text("SELECT material_id, lead_time_days, service_level, service_level_source, "
                                 "selected_scenario, manual_safety_stock, manual_reorder_point, "
                                 "manual_maximum_stock, updated_at FROM planning_parameters "
                                 "WHERE workspace_id = :w ORDER BY material_id"), {"w": ws}).all()


def test_vazio_com_sugestoes(client: TestClient, app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    pronta(client, ws)
    g = _ler(client, ws, papel="leitura")
    assert set(g) == CHAVES
    assert g["conclusao"] == {"tipo": "nenhum_caso", "valores": {"posicoes_abaixo_pp": 1}}
    assert g["resumo"] == {"iniciados": 0, "validados": 0, "aplicados": 0, "dados_para_rever": 0,
                           "percentual_analise": None, "percentual_aplicacao": None}
    assert [s["material_id"] for s in g["sugestoes"]] == [ids["000001"]]
    assert g["sugestoes"][0] == {"material_id": ids["000001"], "code": "000001", "location": "1001",
                                 "location_name": "1001", "short_description": "Peça genérica 000001",
                                 "stock_quantity": "1", "reorder_point": "2"}
    assert [f["id"] for f in g["filtros"]] == ["active", "todo", "testing", "ready", "validated", "exported", "all"]


def test_ciclo_completo(client: TestClient, app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    pronta(client, ws)
    parametros_antes = _parametros(app_engine, ws)

    r = client.post(f"{URL}/casos", json={"material_id": ids["000001"]}, headers=cabecalhos(ws))
    assert r.status_code == 201, r.text
    caso = r.json()
    assert set(caso) == CHAVES_CASO
    assert (caso["status"], caso["proposta"], caso["entra_no_proximo_excel"]) == ("todo", None, False)
    assert client.post(f"{URL}/casos", json={"material_id": ids["000001"]}, headers=cabecalhos(ws)).status_code == 409
    g = _ler(client, ws)
    assert g["sugestoes"] == [] and g["resumo"]["iniciados"] == 1
    assert g["conclusao"] == {"tipo": "aguardando_validacao", "valores": {"casos_a_validar": 0}}

    # Validar antes de simular: 409.
    assert client.post(f"{URL}/casos/{caso['id']}/validacao", json={"justificativa": JUSTIFICATIVA},
                       headers=cabecalhos(ws)).status_code == 409

    r = _simular(client, ws, ids["000001"], "protection", service_level="0.95")
    assert r.status_code == 200, r.text
    caso = r.json()
    assert caso["status"] == "ready" and caso["id"] == g["casos"][0]["id"]
    p = caso["proposta"]
    assert set(p) == {"safety_stock", "reorder_point", "maximum_stock"}
    assert p["reorder_point"]["antes"] == "2"  # leitura atual (Motor, NS da matriz)
    assert all(v["depois"] is not None for v in p.values())

    # Justificativa curta: 422.
    assert client.post(f"{URL}/casos/{caso['id']}/validacao", json={"justificativa": "curta"},
                       headers=cabecalhos(ws)).status_code == 422
    r = client.post(f"{URL}/casos/{caso['id']}/validacao", json={"justificativa": JUSTIFICATIVA},
                    headers=cabecalhos(ws, "analista"))
    assert r.status_code == 200, r.text
    caso = r.json()
    assert caso["status"] == "validated" and caso["entra_no_proximo_excel"] and caso["validated_at"]
    g = _ler(client, ws)
    assert g["exportaveis"] == 1
    assert g["conclusao"] == {"tipo": "prontos_para_exportar",
                              "valores": {"casos_exportaveis": 1, "casos_com_dados_novos": 0}}
    assert g["resumo"]["percentual_analise"] == "100" and g["resumo"]["percentual_aplicacao"] == "0"

    r = client.post(f"{URL}/excel-de-mudancas", headers=cabecalhos(ws))
    assert r.status_code == 200, r.text
    lote = r.headers["X-Planning-Batch"]
    assert lote.endswith("-01") and lote in r.headers["Content-Disposition"]
    livro = load_workbook(io.BytesIO(r.content))
    assert livro.sheetnames == ["Mudanças", "Sobre este lote"]
    linhas = list(livro["Mudanças"].iter_rows(values_only=True))
    assert linhas[0][:4] == ("Código", "Local", "Descrição", "Unidade")
    assert len(linhas) == 2 and linhas[1][:2] == ("000001", "1001") and linhas[1][-1] == JUSTIFICATIVA
    assert linhas[1][6] == 2  # PP atual
    caso = _ler(client, ws, "exported")["casos"][0]
    assert (caso["status"], caso["export_batch_id"]) == ("exported", lote) and caso["exported_at"]
    # Nada mais para exportar; simular de novo um exportado: 409.
    assert client.post(f"{URL}/excel-de-mudancas", headers=cabecalhos(ws)).status_code == 409
    assert _simular(client, ws, ids["000001"]).status_code == 409

    r = client.post(f"{URL}/casos/{caso['id']}/aplicacao", json={"referencia_externa": " MM02-4471 "},
                    headers=cabecalhos(ws))
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["external_reference"]) == ("applied", "MM02-4471")
    assert client.post(f"{URL}/casos/{caso['id']}/aplicacao", json={"referencia_externa": None},
                       headers=cabecalhos(ws)).status_code == 409
    g = _ler(client, ws)
    assert g["resumo"]["aplicados"] == 1 and g["resumo"]["percentual_aplicacao"] == "100"

    # Simular, validar, exportar e aplicar NÃO mudam o parâmetro ativo (D-17).
    assert _parametros(app_engine, ws) == parametros_antes
    with app_engine.connect() as conn:
        acoes = conn.execute(text("SELECT acao FROM planning_events WHERE workspace_id = :w ORDER BY id"),
                             {"w": ws}).scalars().all()
    assert acoes == ["iniciar", "simular", "validar", "exportar", "aplicar"]


def test_simular_cria_o_caso_e_proposta_incompleta_fica_em_teste(client: TestClient, app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    r = _simular(client, ws, ids["000004"], "engine")  # sem unidade: ES/PP/EM NC
    assert r.status_code == 200, r.text
    caso = r.json()
    assert caso["status"] == "testing" and caso["reason"] == "Levado ao plano pela análise do material."
    assert caso["proposta"]["reorder_point"]["depois"] is None
    assert client.post(f"{URL}/casos/{caso['id']}/validacao", json={"justificativa": JUSTIFICATIVA},
                       headers=cabecalhos(ws)).status_code == 409
    # Sem Dados Mestres: análise indisponível (422), nenhum caso criado.
    assert _simular(client, ws, ids["000009"]).status_code == 422
    assert [c["code"] for c in _ler(client, ws, "all")["casos"]] == ["000004"]
    assert _simular(client, ws, ids["000001"], "qualquer").status_code == 422
    assert _simular(client, ws, ids["000001"], service_level="0.3").status_code == 422


def test_dados_novos_deixam_o_caso_desatualizado(client: TestClient, app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    caso = _simular(client, ws, ids["000001"]).json()
    # A matriz de NS do espaço muda: nova versão dos dados.
    assert client.put("/api/v1/nivel-servico/casos/PAX", json={"meta_percentual": "90", "versao": 0},
                      headers=cabecalhos(ws)).status_code == 200
    g = _ler(client, ws)
    c = g["casos"][0]
    assert c["stale"] and c["motivo_desatualizado"] and not c["entra_no_proximo_excel"]
    assert g["resumo"]["dados_para_rever"] == 1
    assert client.post(f"{URL}/casos/{caso['id']}/validacao", json={"justificativa": JUSTIFICATIVA},
                       headers=cabecalhos(ws)).status_code == 409
    # Simular de novo resolve.
    assert _simular(client, ws, ids["000001"]).json()["stale"] is False
    assert client.post(f"{URL}/casos/{caso['id']}/validacao", json={"justificativa": JUSTIFICATIVA},
                       headers=cabecalhos(ws)).status_code == 200


def test_papeis_e_plano(client: TestClient, app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    assert client.post(f"{URL}/casos", json={"material_id": ids["000001"]},
                       headers=cabecalhos(ws, "leitura")).status_code == 403
    assert client.post(f"{URL}/simulacoes", json={"material_id": ids["000001"], "perfil": "risk"},
                       headers=cabecalhos(ws, "leitura")).status_code == 403
    assert client.post(f"{URL}/excel-de-mudancas", headers=cabecalhos(ws, "leitura")).status_code == 403
    caso = _simular(client, ws, ids["000001"]).json()
    assert client.post(f"{URL}/casos/{caso['id']}/validacao", json={"justificativa": JUSTIFICATIVA},
                       headers=cabecalhos(ws, "leitura")).status_code == 403
    with Session(app_engine) as db:
        demo = criar_espaco(db, "Demo", plano="demonstracao")
        db.commit()
    assert client.post(f"{URL}/excel-de-mudancas", headers=cabecalhos(demo)).status_code == 403
    assert _ler(client, demo)["casos"] == []


def test_acesso_cruzado(client: TestClient, app_engine: Engine) -> None:
    a, ids = semear(app_engine)
    caso = _simular(client, a, ids["000001"]).json()
    client.post(f"{URL}/casos/{caso['id']}/validacao", json={"justificativa": JUSTIFICATIVA}, headers=cabecalhos(a))
    with Session(app_engine) as db:
        b = criar_espaco(db, "Outro")
        db.commit()
    hb = cabecalhos(b)
    gb = _ler(client, b)
    assert gb["casos"] == [] and gb["exportaveis"] == 0 and gb["sugestoes"] == []
    assert client.post(f"{URL}/casos", json={"material_id": ids["000001"]}, headers=hb).status_code == 404
    assert _simular(client, b, ids["000001"]).status_code == 404
    assert client.post(f"{URL}/casos/{caso['id']}/validacao", json={"justificativa": JUSTIFICATIVA},
                       headers=hb).status_code == 404
    assert client.post(f"{URL}/casos/{caso['id']}/aplicacao", json={"referencia_externa": None},
                       headers=hb).status_code == 404
    # O Excel de B não leva o caso validado de A.
    assert client.post(f"{URL}/excel-de-mudancas", headers=hb).status_code == 409
    assert _ler(client, a)["exportaveis"] == 1


def test_sem_login(client: TestClient) -> None:
    assert client.get(URL).status_code == 401
