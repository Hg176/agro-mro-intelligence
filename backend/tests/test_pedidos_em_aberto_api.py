"""Pedidos em aberto (dataset "pipeline"): importação, regra da demonstração e aviso na ficha.

Toda planilha é SINTÉTICA, gerada aqui. Pedido NÃO entra no saldo nem no cálculo (CONTEXTO §9.4):
os testes conferem que os movimentos e a versão dos dados não mudam.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.importacao.normalizar import normalizar
from app.services import importacao as servico
from app.services import importacao_carga
from tests.importacao.planilhas import csv_bytes
from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_importacao_api import (
    URL,
    _espaco_demo,
    confirmar,
    contagens,
    enviar,
    md_linhas,
    preparar,
)
from tests.test_visao_geral_api import pronta

CAB = ["Código", "Local", "Entrega prevista", "Quantidade em aberto", "Número do pedido", "Fornecedor",
       "Valor do pedido"]


def pedidos(*linhas: list[Any]) -> bytes:
    return csv_bytes([CAB, *linhas])


def pedidos_gravados(engine: Engine, wid: int) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text(
            "SELECT m.code, m.location, p.expected_on, p.quantity, p.reference, p.supplier, p.supply_value "
            "FROM pipeline_orders p JOIN materials m ON m.workspace_id = p.workspace_id AND m.id = p.material_id "
            "WHERE p.workspace_id = :w ORDER BY m.code, p.expected_on, p.reference"), {"w": wid})]


def material_id(engine: Engine, wid: int, code: str, location: str = "1001") -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT id FROM materials WHERE workspace_id = :w AND code = :c AND location = :l"),
                            {"w": wid, "c": code, "l": location}).scalar_one()


def recibo(client: TestClient, wid: int, r: Any) -> dict[str, Any]:
    assert r.status_code == 202, r.text
    return client.get(f"{URL}/cargas/{r.json()['carga_id']}", headers=cabecalhos(wid)).json()


@pytest.fixture(autouse=True)
def _cache_limpo() -> None:
    servico.CACHE.limpar()


@pytest.fixture
def ws(app_engine: Engine) -> int:
    with Session(app_engine) as db:
        wid = criar_espaco(db, "Espaço A")
        db.commit()
    return wid


@pytest.fixture
def outro(app_engine: Engine) -> int:
    with Session(app_engine) as db:
        wid = criar_espaco(db, "Espaço B")
        db.commit()
    return wid


# --- normalização ---------------------------------------------------------------------------------

def test_normalizacao_do_pedido() -> None:
    ok, sem_data, zero, negativo, longo = normalizar("pipeline", [
        (2, {"code": "00150", "location": "1001", "expected_on": "20/12/2026", "quantity": "1.234,5",
             "reference": " 4500001 ", "supplier": "Fornecedor X", "supply_value": "99,90"}),
        (3, {"code": "1", "location": "1001", "expected_on": "", "quantity": "2"}),
        (4, {"code": "1", "location": "1001", "expected_on": "2026-12-20", "quantity": "0"}),
        (5, {"code": "1", "location": "1001", "expected_on": "2026-12-20", "quantity": "1", "supply_value": "-1"}),
        (6, {"code": "1", "location": "1001", "expected_on": "2026-12-20", "quantity": "1", "supplier": "x" * 161}),
    ])
    assert ok.ok and ok.valores["code"] == "00150" and ok.valores["reference"] == "4500001"
    assert ok.valores["expected_on"] == date(2026, 12, 20) and str(ok.valores["quantity"]) == "1234.5"
    assert ok.valores["supply_value"] is not None and str(ok.valores["supply_value"]) == "99.90"
    assert [e.campo for e in sem_data.erros] == ["expected_on"]
    assert [e.campo for e in zero.erros] == ["quantity"]
    assert [e.campo for e in negativo.erros] == ["supply_value"]
    assert [e.campo for e in longo.erros] == ["supplier"]


def test_colunas_reconhecidas(client: TestClient, ws: int) -> None:
    r = enviar(client, ws, pedidos(["000001", "1001", "20/12/2026", "5", "P-1", "Fornecedor A", "100"]),
               "pedidos.csv", "pipeline")
    assert r.status_code == 201, r.text
    campos = client.get(f"{URL}/arquivos/{r.json()['arquivo_id']}/colunas", headers=cabecalhos(ws)).json()["campos"]
    assert {c["campo"]: c["coluna"] for c in campos} == {
        "code": "Código", "location": "Local", "expected_on": "Entrega prevista",
        "quantity": "Quantidade em aberto", "reference": "Número do pedido", "supplier": "Fornecedor",
        "supply_value": "Valor do pedido"}
    assert next(c for c in campos if c["campo"] == "expected_on")["exemplo"] == "20/12/2026"


# --- confirmar ------------------------------------------------------------------------------------

def test_acrescentar_reimportar_e_atualizar(client: TestClient, ws: int, app_engine: Engine) -> None:
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(2)))).status_code == 202
    antes = contagens(app_engine, ws)
    arquivo = pedidos(["000001", "1001", "20/12/2026", "5", "P-1", "Fornecedor A", "100"],
                      ["000001", "1001", "10/01/2027", "3", "P-2", "", ""],
                      ["000002", "1001", "01/12/2026", "1", "", "Fornecedor B", "10,5"],
                      ["000002", "1001", "01/12/2026", "1", "", "", ""])  # repetido no arquivo
    rec = recibo(client, ws, confirmar(client, ws, preparar(client, ws, arquivo, "p.csv", "pipeline")))
    assert rec["estado"] == "concluida"
    assert rec["resumo"]["pedidos"] == 3 and rec["resumo"]["posicoes"] == 2
    assert rec["resumo"]["valor_pedidos"] == "110.5" and rec["resumo"]["pedidos_sem_valor"] == 1
    depois = contagens(app_engine, ws)
    # Não entra no saldo nem no cálculo: movimentos e versão dos dados iguais.
    assert depois == antes
    assert len(pedidos_gravados(app_engine, ws)) == 3

    # Mesma planilha de novo: nada duplica. Valor novo atualiza o pedido existente.
    arquivo2 = pedidos(["000001", "1001", "20/12/2026", "5", "P-1", "Fornecedor A", "120"],
                       ["000001", "1001", "10/01/2027", "3", "P-2", "", ""])
    r = confirmar(client, ws, preparar(client, ws, arquivo2, "p2.csv", "pipeline"))
    assert r.status_code == 202
    with app_engine.connect() as conn:
        carga = conn.execute(text("SELECT inseridas, atualizadas, duplicadas, data_version_antes, data_version_depois "
                                  "FROM import_loads WHERE public_id = :p"), {"p": r.json()["carga_id"]}).one()
    assert tuple(carga[:3]) == (0, 1, 1) and carga.data_version_antes == carga.data_version_depois
    gravados = pedidos_gravados(app_engine, ws)
    assert len(gravados) == 3
    assert str(next(p for p in gravados if p["reference"] == "P-1")["supply_value"]) == "120.0000"


def test_substituir_tudo_troca_a_lista(client: TestClient, ws: int, app_engine: Engine) -> None:
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(2)))).status_code == 202
    primeira = pedidos(["000001", "1001", "20/12/2026", "5", "P-1", "", ""],
                       ["000002", "1001", "20/12/2026", "5", "P-2", "", ""])
    assert confirmar(client, ws, preparar(client, ws, primeira, "p.csv", "pipeline")).status_code == 202
    segunda = pedidos(["000002", "1001", "05/01/2027", "2", "P-3", "", ""])
    assert confirmar(client, ws, preparar(client, ws, segunda, "p2.csv", "pipeline"), modo="replace").status_code == 202
    assert [p["reference"] for p in pedidos_gravados(app_engine, ws)] == ["P-3"]


def test_pedido_de_item_fora_do_md_e_ignorado(client: TestClient, ws: int, app_engine: Engine) -> None:
    """Decisão do Hugo (15/12/2026): posição só com pedido não tem cálculo; o pedido espera o MD."""
    fora = pedidos(["000777", "2001", "20/12/2026", "1", "", "", ""])
    # Sem MD no espaço: bloqueada, nada gravado.
    r = confirmar(client, ws, preparar(client, ws, fora, "p.csv", "pipeline"))
    assert r.status_code == 422 and "Importe primeiro os dados mestres" in r.json()["detail"]["message"]
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(1)))).status_code == 202
    antes = contagens(app_engine, ws)
    # Só linhas de fora do MD: bloqueada; e no "substituir tudo" nada é apagado.
    assert confirmar(client, ws, preparar(client, ws, pedidos(["000001", "1001", "20/12/2026", "1", "P-1", "", ""]),
                                          "p.csv", "pipeline")).status_code == 202
    r = confirmar(client, ws, preparar(client, ws, fora, "p2.csv", "pipeline"), modo="replace")
    assert r.status_code == 422 and r.json()["detail"]["message"].startswith("Nenhuma linha deste arquivo")
    assert [p["reference"] for p in pedidos_gravados(app_engine, ws)] == ["P-1"]
    # Misturado: as de fora são ignoradas e contadas; nenhuma posição nasce, a versão não muda.
    misto = pedidos(["000001", "1001", "21/12/2026", "2", "P-2", "", ""], ["000777", "2001", "20/12/2026", "1", "", "", ""],
                    ["000001", "2001", "20/12/2026", "1", "", "", ""])
    rec = recibo(client, ws, confirmar(client, ws, preparar(client, ws, misto, "p3.csv", "pipeline")))
    assert rec["resumo"]["ignoradas_sem_md"] == 2 and "ignoradas_demonstracao" not in rec["resumo"]
    assert contagens(app_engine, ws) == antes
    assert sorted(p["reference"] for p in pedidos_gravados(app_engine, ws)) == ["P-1", "P-2"]


def test_linha_com_erro_bloqueia_tudo(client: TestClient, ws: int, app_engine: Engine) -> None:
    arquivo = pedidos(["000001", "1001", "20/12/2026", "5", "P-1", "", ""],
                      ["000002", "1001", "20/12/2026", "0", "P-2", "", ""])
    r = confirmar(client, ws, preparar(client, ws, arquivo, "p.csv", "pipeline"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "carga_bloqueada"
    assert pedidos_gravados(app_engine, ws) == []
    assert contagens(app_engine, ws)["materials"] == 0


def test_falha_no_meio_nao_grava_nada(client: TestClient, ws: int, app_engine: Engine,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*_a: Any, **_k: Any) -> dict:
        raise RuntimeError("falha simulada")

    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(1)))).status_code == 202
    aid = preparar(client, ws, pedidos(["000001", "1001", "20/12/2026", "5", "P-1", "", ""]), "p.csv", "pipeline")
    monkeypatch.setattr(importacao_carga, "resumo_pedidos", explode)
    r = confirmar(client, ws, aid)
    assert r.status_code == 500 and r.json()["detail"]["code"] == "carga_falhou"
    assert pedidos_gravados(app_engine, ws) == [] and contagens(app_engine, ws)["materials"] == 1


def test_demonstracao_so_pedidos_dos_itens_do_md(client: TestClient, app_engine: Engine) -> None:
    wid = _espaco_demo(app_engine)
    arquivo = pedidos(["000001", "1001", "20/12/2026", "5", "P-1", "", ""],
                      ["000099", "1001", "20/12/2026", "5", "P-9", "", ""])
    r = confirmar(client, wid, preparar(client, wid, arquivo, "p.csv", "pipeline"))
    assert r.status_code == 422 and "Importe primeiro os dados mestres" in r.json()["detail"]["message"]
    assert confirmar(client, wid, preparar(client, wid, csv_bytes(md_linhas(2)))).status_code == 202
    rec = recibo(client, wid, confirmar(client, wid, preparar(client, wid, arquivo, "p.csv", "pipeline")))
    assert rec["resumo"]["ignoradas_sem_md"] == 1
    assert [p["code"] for p in pedidos_gravados(app_engine, wid)] == ["000001"]
    assert contagens(app_engine, wid)["materials"] == 2


def test_papel_leitura_nao_importa_pedidos(client: TestClient, ws: int) -> None:
    r = enviar(client, ws, pedidos(["000001", "1001", "20/12/2026", "5", "", "", ""]), "p.csv", "pipeline",
               papel="leitura")
    assert r.status_code == 403


# --- ficha e visão geral --------------------------------------------------------------------------

def ficha(client: TestClient, wid: int, mid: int) -> dict[str, Any]:
    r = client.get(f"/api/v1/materials/{mid}/sheet", headers=cabecalhos(wid))
    assert r.status_code == 200, r.text
    return r.json()


def test_ficha_mostra_os_pedidos_como_aviso(client: TestClient, ws: int, app_engine: Engine) -> None:
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(2)))).status_code == 202
    mid = material_id(app_engine, ws, "000001")
    vazia = ficha(client, ws, mid)
    assert vazia["pending_orders"] is None and vazia["pending_orders_reason"] == "not_imported"

    arquivo = pedidos(["000001", "1001", "02/01/2020", "5", "P-1", "Fornecedor A", "100"],
                      ["000001", "1001", "10/01/2099", "3", "P-2", "", ""])
    assert confirmar(client, ws, preparar(client, ws, arquivo, "p.csv", "pipeline")).status_code == 202
    f = ficha(client, ws, mid)
    assert f["pending_orders_reason"] is None
    po = f["pending_orders"]
    assert po["count"] == 2 and po["total_quantity"] == "8" and po["total_value"] == "100"
    assert po["without_value"] == 1 and po["overdue"] == 1
    assert [(p["expected_on"], p["reference"], p["overdue"]) for p in po["orders"]] == [
        ("2020-01-02", "P-1", True), ("2099-01-10", "P-2", False)]
    # O saldo da ficha não muda com o pedido (10 no MD).
    assert f["thermometer"]["stock"]["value"] == "10"

    # Outra posição do mesmo espaço: lista vazia, não "não importado".
    outra = ficha(client, ws, material_id(app_engine, ws, "000002"))["pending_orders"]
    assert outra == {"count": 0, "total_quantity": None, "total_value": None, "without_value": 0, "overdue": 0,
                     "orders": []}


def test_pedidos_de_outro_espaco_nao_aparecem(client: TestClient, ws: int, outro: int, app_engine: Engine) -> None:
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(1)))).status_code == 202
    assert confirmar(client, outro, preparar(client, outro, csv_bytes(md_linhas(1)))).status_code == 202
    arquivo = pedidos(["000001", "1001", "20/12/2026", "5", "P-1", "", ""])
    assert confirmar(client, ws, preparar(client, ws, arquivo, "p.csv", "pipeline")).status_code == 202
    mid_outro = material_id(app_engine, outro, "000001")
    assert ficha(client, outro, mid_outro)["pending_orders"] is None
    # A ficha de uma posição de outro espaço responde 404.
    mid = material_id(app_engine, ws, "000001")
    assert client.get(f"/api/v1/materials/{mid}/sheet", headers=cabecalhos(outro)).status_code == 404
    assert pedidos_gravados(app_engine, outro) == []


def test_visao_geral_marca_a_etapa_de_pedidos(client: TestClient, ws: int, app_engine: Engine) -> None:
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(2)))).status_code == 202

    def etapa() -> bool:
        r = pronta(client, ws)
        assert r.status_code == 200, r.text
        return next(e["concluida"] for e in r.json()["implantacao"]["etapas"] if e["id"] == "pedidos_em_aberto")

    assert etapa() is False
    arquivo = pedidos(["000001", "1001", "20/12/2026", "5", "P-1", "", ""])
    assert confirmar(client, ws, preparar(client, ws, arquivo, "p.csv", "pipeline")).status_code == 202
    assert etapa() is True
