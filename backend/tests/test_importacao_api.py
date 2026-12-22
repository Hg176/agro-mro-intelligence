"""Importar dados (/api/v1/importacao...) no PostgreSQL.

Toda planilha é SINTÉTICA, gerada aqui (códigos como "000123", locais "1001"/"2001", descrições
genéricas). UPLOAD_DIR é a pasta temporária da sessão (conftest). O workspace vem da sessão.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.services import importacao as servico
from tests.importacao.planilhas import csv_bytes, xlsx
from tests.sessao_teste import cabecalhos, criar_espaco

URL = "/api/v1/importacao"

CAB_MD = ["Código", "Local", "Descrição", "Unidade", "Data inicial do saldo", "Data final do saldo",
          "Saldo final", "Preço médio", "Criticidade (XYZ)", "Comprabilidade", "Lead time (dias)"]


def md_linhas(n: int = 3, *, inicio: int = 1) -> list[list[Any]]:
    linhas: list[list[Any]] = [CAB_MD]
    for i in range(inicio, inicio + n):
        linhas.append([f"{i:06d}", "1001", f"Peça genérica {i}", "UN", "01/01/2026", "31/03/2026", "10",
                       "12,50", "", "", "15"])
    return linhas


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


def enviar(client: TestClient, wid: int, conteudo: bytes, nome: str = "md.csv", dataset: str = "master_data",
           erp: str = "outro", papel: str = "dono"):
    return client.post(f"{URL}/arquivos", headers=cabecalhos(wid, papel),
                       files={"arquivo": (nome, conteudo, "application/octet-stream")},
                       data={"dataset": dataset, "erp": erp})


def mapeamento_auto(client: TestClient, wid: int, arquivo_id: str) -> dict[str, str | None]:
    r = client.get(f"{URL}/arquivos/{arquivo_id}/colunas", headers=cabecalhos(wid))
    assert r.status_code == 200, r.text
    return {c["campo"]: c["coluna"] for c in r.json()["campos"]}


def previa(client: TestClient, wid: int, arquivo_id: str, mapeamento: dict | None = None, lembrar: bool = False,
           papel: str = "dono"):
    mapeamento = mapeamento if mapeamento is not None else mapeamento_auto(client, wid, arquivo_id)
    return client.post(f"{URL}/arquivos/{arquivo_id}/previa", headers=cabecalhos(wid, papel),
                       json={"mapeamento": mapeamento, "lembrar": lembrar})


# --- painel ---------------------------------------------------------------------------------------

def test_painel_vazio(client: TestClient, ws: int) -> None:
    r = client.get(URL, headers=cabecalhos(ws))
    assert r.status_code == 200, r.text
    assert r.json() == {
        "conclusao": {"tipo": "comecar_pelos_dados_mestres", "valores": {"minutos_estimados": None}},
        "abas": [{"dataset": "master_data", "disponivel": True}, {"dataset": "movements", "disponivel": True},
                 {"dataset": "pipeline", "disponivel": True}],
        "posicoes_atuais": None,
        "historico": [],
    }


def test_leitura_ve_o_painel(client: TestClient, ws: int) -> None:
    assert client.get(URL, headers=cabecalhos(ws, "leitura")).status_code == 200


# --- enviar ---------------------------------------------------------------------------------------

def test_enviar_xlsx_guarda_o_original(client: TestClient, ws: int, app_engine: Engine) -> None:
    conteudo = xlsx(md_linhas(2), formatos={(2, 1): "000000"})
    r = enviar(client, ws, conteudo, "materiais.xlsx")
    assert r.status_code == 201, r.text
    d = r.json()
    assert set(d) == {"arquivo_id", "nome", "tamanho_bytes", "linhas", "abas"}
    assert (d["nome"], d["tamanho_bytes"], d["linhas"], d["abas"]) == ("materiais.xlsx", len(conteudo), 2, ["Dados"])
    with app_engine.connect() as conn:
        chave, estado = conn.execute(text("SELECT storage_key, estado FROM import_files WHERE public_id = :p"),
                                     {"p": d["arquivo_id"]}).one()
    assert estado == "lido"
    assert chave.startswith(f"importacoes/{ws}/") and "materiais" not in chave
    assert (Path(os.environ["UPLOAD_DIR"]) / chave).read_bytes() == conteudo
    assert "storage_key" not in r.text and "importacoes/" not in r.text


def test_arquivo_recusado_fica_guardado(client: TestClient, ws: int, app_engine: Engine) -> None:
    r = enviar(client, ws, b"conteudo qualquer", "antigo.xls")
    assert r.status_code == 422
    det = r.json()["detail"]
    assert det["code"] == "arquivo_recusado" and ".xlsx ou .csv" in det["message"]
    with app_engine.connect() as conn:
        chave, estado, motivo = conn.execute(text(
            "SELECT storage_key, estado, motivo_recusa FROM import_files WHERE public_id = :p"),
            {"p": det["arquivo_id"]}).one()
    assert estado == "recusado" and motivo == det["message"]
    assert (Path(os.environ["UPLOAD_DIR"]) / chave).read_bytes() == b"conteudo qualquer"
    # Prévia e colunas de arquivo recusado: 409.
    assert previa(client, ws, det["arquivo_id"], {}).status_code == 409
    assert client.get(f"{URL}/arquivos/{det['arquivo_id']}/colunas", headers=cabecalhos(ws)).status_code == 409


def test_acima_de_15_mib_responde_413_sem_guardar(client: TestClient, ws: int, app_engine: Engine) -> None:
    r = enviar(client, ws, b"a" * (15 * 1024 * 1024 + 1), "grande.csv")
    assert r.status_code == 413
    assert r.json()["detail"]["code"] == "arquivo_grande"
    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM import_files")).scalar_one() == 0


@pytest.mark.parametrize(("dataset", "erp", "code"), [("estoque", "sap", "dataset_invalido"),
                                                      ("master_data", "oracle", "erp_invalido")])
def test_dataset_e_erp_validados(client: TestClient, ws: int, dataset: str, erp: str, code: str) -> None:
    r = enviar(client, ws, csv_bytes(md_linhas(1)), dataset=dataset, erp=erp)
    assert r.status_code == 422 and r.json()["detail"]["code"] == code


def test_sem_arquivo_422(client: TestClient, ws: int) -> None:
    r = client.post(f"{URL}/arquivos", headers=cabecalhos(ws), data={"dataset": "master_data", "erp": "sap"})
    assert r.status_code == 422


# --- colunas, prévia e correções ------------------------------------------------------------------

def test_colunas_reconhecimento_e_exemplo(client: TestClient, ws: int) -> None:
    linhas = md_linhas(1)
    linhas[0][1] = "LOCAL"  # média: bate sem caixa
    linhas[0].append("Coluna extra")
    linhas[1].append("x")
    aid = enviar(client, ws, csv_bytes(linhas)).json()["arquivo_id"]
    d = client.get(f"{URL}/arquivos/{aid}/colunas", headers=cabecalhos(ws)).json()
    por = {c["campo"]: c for c in d["campos"]}
    assert por["code"] | {} == {"campo": "code", "nome": "Código", "obrigatorio": True, "detalhe": None,
                                "coluna": "Código", "exemplo": "000001", "confianca": "alta"}
    assert (por["location"]["coluna"], por["location"]["confianca"]) == ("LOCAL", "media")
    assert por["average_price"]["exemplo"] == "12,5"
    assert por["initial_stock_date"]["exemplo"] == "01/01/2026"
    assert por["xyz_criticality"]["exemplo"] is None  # vazio no arquivo; o padrão X não é exemplo
    assert (por["maximum_stock"]["coluna"], por["maximum_stock"]["confianca"]) == (None, "nenhuma")
    assert d["lembrado"] is None
    assert d["total_campos"] == 18 and d["campos_ligados"] == 11  # + σLT e R (22/12/2026)
    assert d["colunas_do_arquivo"][-1] == "Coluna extra"


def test_previa_com_erro_correcao_e_previa_limpa(client: TestClient, ws: int, app_engine: Engine) -> None:
    linhas = md_linhas(3)
    linhas[2][7] = "12,50,00"  # linha 3 da planilha
    linhas[3][0] = ""  # linha 4: código vazio
    aid = enviar(client, ws, csv_bytes(linhas)).json()["arquivo_id"]
    r = previa(client, ws, aid)
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["linhas_lidas"], p["prontas"], p["com_erro"]) == (3, 1, 2)
    assert p["erros"] == [
        {"linha": 3, "campo": "average_price", "coluna": "Preço médio", "valor": "12,50,00",
         "motivo": "Número com duas vírgulas. Use 12,50 ou 1250,00.", "corrigido": False},
        {"linha": 4, "campo": "code", "coluna": "Código", "valor": None,
         "motivo": "Código vazio. Toda posição precisa de um código.", "corrigido": False},
    ]
    r = client.put(f"{URL}/arquivos/{aid}/correcoes", headers=cabecalhos(ws),
                   json={"linha": 3, "campo": "average_price", "valor": "12,50"})
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["prontas"], p["com_erro"]) == (2, 1)
    assert p["erros"][0] == {"linha": 3, "campo": "average_price", "coluna": "Preço médio", "valor": "12,50",
                             "motivo": "Número com duas vírgulas. Use 12,50 ou 1250,00.", "corrigido": True}
    r = client.put(f"{URL}/arquivos/{aid}/correcoes", headers=cabecalhos(ws),
                   json={"linha": 4, "campo": "code", "valor": "000099"})
    p = r.json()
    assert (p["prontas"], p["com_erro"]) == (3, 0)
    assert all(e["corrigido"] for e in p["erros"])
    # A prévia de novo (com as correções salvas) continua limpa; nada foi para materials.
    assert previa(client, ws, aid).json()["com_erro"] == 0
    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM materials")).scalar_one() == 0


def test_mapeamento_invalido(client: TestClient, ws: int) -> None:
    aid = enviar(client, ws, csv_bytes(md_linhas(1))).json()["arquivo_id"]
    m = mapeamento_auto(client, ws, aid)
    r = previa(client, ws, aid, {**m, "location": None})
    assert r.status_code == 422
    assert r.json()["detail"] | {} == {"code": "campo_obrigatorio_sem_coluna",
                                       "message": "Ligue uma coluna ao campo Local (obrigatório).", "campo": "location"}
    r = previa(client, ws, aid, {**m, "unit": "Não existe"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "coluna_inexistente"
    r = previa(client, ws, aid, {**m, "inventado": "Código"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "campo_desconhecido"


def test_correcao_fora_do_arquivo_422(client: TestClient, ws: int) -> None:
    aid = enviar(client, ws, csv_bytes(md_linhas(2))).json()["arquivo_id"]
    put = lambda corpo: client.put(f"{URL}/arquivos/{aid}/correcoes", headers=cabecalhos(ws), json=corpo)  # noqa: E731
    assert put({"linha": 2, "campo": "code", "valor": "1"}).status_code == 409  # sem prévia ainda
    assert previa(client, ws, aid).status_code == 200
    assert put({"linha": 99, "campo": "code", "valor": "1"}).json()["detail"]["code"] == "linha_inexistente"
    assert put({"linha": 1, "campo": "code", "valor": "1"}).status_code == 422  # o cabeçalho não é linha de dado
    assert put({"linha": 2, "campo": "inventado", "valor": "1"}).json()["detail"]["code"] == "campo_inexistente"


def test_mapeamento_lembrado_por_erp(client: TestClient, ws: int) -> None:
    linhas = [["COD", "LOC", "DESC"], ["000001", "1001", "Peça genérica"]]
    aid = enviar(client, ws, csv_bytes(linhas), erp="sap").json()["arquivo_id"]
    m = {"code": "COD", "location": "LOC", "short_description": "DESC"}
    assert previa(client, ws, aid, m, lembrar=True).status_code == 200
    aid2 = enviar(client, ws, csv_bytes(linhas), erp="sap").json()["arquivo_id"]
    d = client.get(f"{URL}/arquivos/{aid2}/colunas", headers=cabecalhos(ws)).json()
    assert d["lembrado"]["erp"] == "sap" and d["lembrado"]["carga_em"].endswith("Z")
    assert {c["campo"]: c["coluna"] for c in d["campos"] if c["coluna"]} == m
    aid3 = enviar(client, ws, csv_bytes(linhas), erp="totvs").json()["arquivo_id"]
    d = client.get(f"{URL}/arquivos/{aid3}/colunas", headers=cabecalhos(ws)).json()
    assert d["lembrado"] is None
    assert all(c["coluna"] is None for c in d["campos"])


def test_modelo(client: TestClient, ws: int) -> None:
    r = client.get(f"{URL}/modelo", params={"dataset": "master_data"}, headers=cabecalhos(ws))
    assert r.status_code == 200
    assert 'filename="modelo-dados-mestres.xlsx"' in r.headers["content-disposition"]
    livro = load_workbook(io.BytesIO(r.content))
    assert livro.sheetnames == ["Dados mestres", "Como preencher"]
    dados = list(livro["Dados mestres"].values)
    assert len(dados) == 1 and dados[0][:3] == ("Código", "Local", "Descrição")
    guia = list(livro["Como preencher"].values)
    assert guia[0] == ("Campo", "Obrigatório", "Formato") and len(guia) == 19  # + σLT e R (22/12/2026)
    # O cabeçalho do modelo é reconhecido com confiança alta.
    aid = enviar(client, ws, r.content, "modelo.xlsx").json()
    assert aid["linhas"] == 0
    r = client.get(f"{URL}/modelo", params={"dataset": "movements"}, headers=cabecalhos(ws))
    assert list(load_workbook(io.BytesIO(r.content))["Movimentos"].values)[0][:3] == ("Código", "Local", "Data")
    r = client.get(f"{URL}/modelo", params={"dataset": "pipeline"}, headers=cabecalhos(ws))
    assert 'filename="modelo-pedidos-em-aberto.xlsx"' in r.headers["content-disposition"]
    assert list(load_workbook(io.BytesIO(r.content))["Pedidos em aberto"].values)[0][:4] == (
        "Código", "Local", "Entrega prevista", "Quantidade em aberto")
    assert client.get(f"{URL}/modelo", params={"dataset": "estoque"}, headers=cabecalhos(ws)).status_code == 422


# --- permissões e acesso cruzado ----------------------------------------------------------------

def test_papel_leitura_nao_envia_nem_previa(client: TestClient, ws: int) -> None:
    assert enviar(client, ws, csv_bytes(md_linhas(1)), papel="leitura").status_code == 403
    aid = enviar(client, ws, csv_bytes(md_linhas(1))).json()["arquivo_id"]
    assert previa(client, ws, aid, mapeamento_auto(client, ws, aid), papel="leitura").status_code == 403
    r = client.put(f"{URL}/arquivos/{aid}/correcoes", headers=cabecalhos(ws, "leitura"),
                   json={"linha": 2, "campo": "code", "valor": "1"})
    assert r.status_code == 403


def test_plano_somente_leitura_nao_envia(client: TestClient, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        wid = criar_espaco(db, "Vencido", plano="somente_leitura")
        db.commit()
    assert enviar(client, wid, csv_bytes(md_linhas(1))).status_code == 403
    assert client.get(URL, headers=cabecalhos(wid)).status_code == 200


def test_arquivo_de_outro_espaco_404(client: TestClient, ws: int, outro: int) -> None:
    aid = enviar(client, ws, csv_bytes(md_linhas(1))).json()["arquivo_id"]
    m = mapeamento_auto(client, ws, aid)
    respostas = [
        client.get(f"{URL}/arquivos/{aid}/colunas", headers=cabecalhos(outro)),
        previa(client, outro, aid, m),
        client.put(f"{URL}/arquivos/{aid}/correcoes", headers=cabecalhos(outro),
                   json={"linha": 2, "campo": "code", "valor": "1"}),
    ]
    for r in respostas:
        assert r.status_code == 404, r.text
        assert r.json()["detail"]["code"] == "arquivo_nao_encontrado"
    inexistente = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"{URL}/arquivos/{inexistente}/colunas", headers=cabecalhos(ws)).status_code == 404
    assert client.get(f"{URL}/arquivos/nao-e-uuid/colunas", headers=cabecalhos(ws)).status_code == 404


# --- confirmar (tudo ou nada) -------------------------------------------------------------------

def preparar(client: TestClient, wid: int, conteudo: bytes, nome: str = "md.csv", dataset: str = "master_data",
             erp: str = "outro", mapeamento: dict | None = None) -> str:
    r = enviar(client, wid, conteudo, nome, dataset, erp)
    assert r.status_code == 201, r.text
    aid = r.json()["arquivo_id"]
    assert previa(client, wid, aid, mapeamento).status_code == 200
    return aid


def confirmar(client: TestClient, wid: int, aid: str, modo: str = "append", papel: str = "dono"):
    return client.post(f"{URL}/arquivos/{aid}/confirmar", headers=cabecalhos(wid, papel), json={"modo": modo})


def contagens(engine: Engine, wid: int) -> dict[str, int]:
    with engine.connect() as conn:
        out = {t: conn.execute(text(f"SELECT count(*) FROM {t} WHERE workspace_id = :w"), {"w": wid}).scalar_one()
               for t in ("materials", "material_master_data", "planning_parameters", "movements")}
        out["data_version"] = conn.execute(text("SELECT data_version FROM workspaces WHERE id = :w"),
                                           {"w": wid}).scalar_one()
    return out


def _explode(*_a: Any, **_k: Any) -> dict:
    raise RuntimeError("falha simulada")


def test_confirmar_md_grava_e_le_o_recibo(client: TestClient, ws: int, app_engine: Engine) -> None:
    aid = preparar(client, ws, csv_bytes(md_linhas(3)))
    r = confirmar(client, ws, aid)
    assert r.status_code == 202, r.text
    carga_id = r.json()["carga_id"]
    p = client.get(f"{URL}/cargas/{carga_id}", headers=cabecalhos(ws)).json()
    assert p == {"carga_id": carga_id, "estado": "concluida", "gravadas": 3, "total": 3, "percentual": "100",
                 "resumo": {"posicoes": 3, "locais": 1, "nomes_locais": ["1001"], "valor_estoque": "375",
                            "sem_preco": 0},
                 "motivo": None}
    assert contagens(app_engine, ws) == {"materials": 3, "material_master_data": 3, "planning_parameters": 3,
                                         "movements": 0, "data_version": 1}
    with app_engine.connect() as conn:
        rec = conn.execute(text("SELECT estado, inseridas, atualizadas, duplicadas, recusadas, linhas_recebidas, "
                                "data_version_antes, data_version_depois FROM import_loads")).one()
        assert tuple(rec) == ("completed", 3, 0, 0, 0, 3, 0, 1)
        assert conn.execute(text("SELECT estado FROM import_files")).scalar_one() == "confirmado"
    painel = client.get(URL, headers=cabecalhos(ws)).json()
    assert painel["conclusao"] is None and painel["posicoes_atuais"] == 3
    h = painel["historico"][0]
    assert (h["id"], h["dataset"], h["arquivo"], h["modo"], h["status"], h["linhas"]) == (
        carga_id, "master_data", "md.csv", "append", "completed", 3)
    assert h["por"] == "Pessoa T." and h["recebida_em"].endswith("Z")


def test_confirmar_duas_vezes_409_com_a_mesma_carga(client: TestClient, ws: int, app_engine: Engine) -> None:
    aid = preparar(client, ws, csv_bytes(md_linhas(2)))
    primeira = confirmar(client, ws, aid).json()["carga_id"]
    r = confirmar(client, ws, aid)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "arquivo_ja_confirmado" and r.json()["detail"]["carga_id"] == primeira
    assert contagens(app_engine, ws)["data_version"] == 1
    assert previa(client, ws, aid).status_code == 409


def test_replace_em_dados_mestres_422(client: TestClient, ws: int) -> None:
    aid = preparar(client, ws, csv_bytes(md_linhas(1)))
    r = confirmar(client, ws, aid, "replace")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "modo_invalido"


def test_confirmar_sem_previa_409(client: TestClient, ws: int) -> None:
    aid = enviar(client, ws, csv_bytes(md_linhas(1))).json()["arquivo_id"]
    assert confirmar(client, ws, aid).json()["detail"]["code"] == "previa_ausente"


def test_tudo_ou_nada_uma_linha_ruim_em_mil(client: TestClient, ws: int, app_engine: Engine) -> None:
    linhas = md_linhas(1000)
    linhas[500][7] = "-3"  # preço negativo, linha 501 da planilha
    aid = preparar(client, ws, csv_bytes(linhas))
    antes = contagens(app_engine, ws)
    r = confirmar(client, ws, aid)
    assert r.status_code == 422
    det = r.json()["detail"]
    assert det["code"] == "carga_bloqueada" and len(det["erros"]) == 1
    assert det["erros"][0]["linha"] == 501 and det["erros"][0]["campo"] == "average_price"
    assert contagens(app_engine, ws) == antes
    p = client.get(f"{URL}/cargas/{det['carga_id']}", headers=cabecalhos(ws)).json()
    assert p["estado"] == "falhou" and "nenhuma foi aplicada" in p["motivo"]
    with app_engine.connect() as conn:
        assert tuple(conn.execute(text("SELECT estado, recusadas FROM import_loads")).one()) == ("blocked", 1)
        assert conn.execute(text("SELECT estado FROM import_files")).scalar_one() == "lido"
    # Corrigida a linha, o mesmo arquivo entra.
    client.put(f"{URL}/arquivos/{aid}/correcoes", headers=cabecalhos(ws),
               json={"linha": 501, "campo": "average_price", "valor": "3"})
    assert confirmar(client, ws, aid).status_code == 202
    assert contagens(app_engine, ws)["materials"] == 1000


def test_falha_injetada_depois_do_insert_nao_grava_nada(client: TestClient, ws: int, app_engine: Engine,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import importacao_carga

    aid = preparar(client, ws, csv_bytes(md_linhas(5)))
    monkeypatch.setattr(importacao_carga, "resumo", _explode)
    r = confirmar(client, ws, aid)
    assert r.status_code == 500
    det = r.json()["detail"]
    assert det["code"] == "carga_falhou" and "falha simulada" not in r.text and "Traceback" not in r.text
    assert contagens(app_engine, ws) == {"materials": 0, "material_master_data": 0, "planning_parameters": 0,
                                         "movements": 0, "data_version": 0}
    with app_engine.connect() as conn:
        rec = conn.execute(text("SELECT public_id, estado, motivo FROM import_loads")).one()
        assert rec.public_id == det["carga_id"] and rec.estado == "failed" and "RuntimeError" in rec.motivo
        assert conn.execute(text("SELECT estado FROM import_files")).scalar_one() == "lido"
    p = client.get(f"{URL}/cargas/{det['carga_id']}", headers=cabecalhos(ws)).json()
    assert p["estado"] == "falhou"


def test_falha_sem_conseguir_registrar(client: TestClient, ws: int, app_engine: Engine,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import importacao_carga

    class SemBanco:
        def __enter__(self) -> None:
            raise RuntimeError("banco fora")

        def __exit__(self, *_a: Any) -> None:
            return None

    real = importacao_carga.confirmar

    def sem_registro(db: Any, _novo_db: Any, *resto: Any) -> str:
        return real(db, SemBanco, *resto)

    aid = preparar(client, ws, csv_bytes(md_linhas(2)))
    monkeypatch.setattr(importacao_carga, "resumo", _explode)
    monkeypatch.setattr(importacao_carga, "confirmar", sem_registro)
    r = confirmar(client, ws, aid)
    assert r.status_code == 500
    assert r.json()["detail"]["code"] == "carga_nao_registrada"
    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM import_loads")).scalar_one() == 0
    assert contagens(app_engine, ws)["materials"] == 0


def _espaco_demo(app_engine: Engine) -> int:
    with Session(app_engine) as db:
        wid = criar_espaco(db, "Demo", plano="demonstracao")
        db.commit()
    return wid


def test_demonstracao_md_acima_de_10_linhas_bloqueada(client: TestClient, app_engine: Engine) -> None:
    wid = _espaco_demo(app_engine)
    aid = preparar(client, wid, csv_bytes(md_linhas(11)))
    r = confirmar(client, wid, aid)
    assert r.status_code == 422
    det = r.json()["detail"]
    assert det["code"] == "carga_bloqueada"
    assert det["message"].startswith("A demonstração aceita até 10 linhas no MD (item + local)")
    assert contagens(app_engine, wid)["materials"] == 0
    aid = preparar(client, wid, csv_bytes(md_linhas(10)))
    assert confirmar(client, wid, aid).status_code == 202


def test_demonstracao_conta_item_mais_local(client: TestClient, app_engine: Engine) -> None:
    """Mesmo código em dois locais são duas linhas do MD (regra do Sander, 10/12/2026)."""
    wid = _espaco_demo(app_engine)
    linhas = md_linhas(6)
    linhas += [[c[0], "2001", *c[2:]] for c in md_linhas(5)[1:]]  # 5 códigos repetidos no local 2001
    r = confirmar(client, wid, preparar(client, wid, csv_bytes(linhas)))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "carga_bloqueada"
    # Reimportar as mesmas 10 posições não conta duas vezes.
    assert confirmar(client, wid, preparar(client, wid, csv_bytes(md_linhas(10)))).status_code == 202
    assert confirmar(client, wid, preparar(client, wid, csv_bytes(md_linhas(10)))).status_code == 202
    r = confirmar(client, wid, preparar(client, wid, csv_bytes(md_linhas(1, inicio=11))))
    assert r.status_code == 422


def test_demonstracao_movimentos_so_dos_itens_do_md(client: TestClient, app_engine: Engine) -> None:
    wid = _espaco_demo(app_engine)
    # Sem MD: bloqueia e não grava nada.
    mov = preparar(client, wid, csv_bytes(mov_linhas([("000001", "1001")], range(1, 4))), "mov.csv", "movements")
    r = confirmar(client, wid, mov)
    assert r.status_code == 422 and "importe primeiro o MD" in r.json()["detail"]["message"]
    assert confirmar(client, wid, preparar(client, wid, csv_bytes(md_linhas(2)))).status_code == 202

    # Linhas de itens fora do MD (outro código, ou mesmo código em outro local) são ignoradas.
    posicoes = [("000001", "1001"), ("000002", "1001"), ("000001", "2001"), ("000099", "1001")]
    mov = preparar(client, wid, csv_bytes(mov_linhas(posicoes, range(1, 4))), "mov.csv", "movements")
    r = confirmar(client, wid, mov)
    assert r.status_code == 202, r.text
    recibo = client.get(f"{URL}/cargas/{r.json()['carga_id']}", headers=cabecalhos(wid)).json()
    assert recibo["resumo"]["ignoradas_demonstracao"] == 8  # 2 posições x (1 entrada + 3 saídas)
    c = contagens(app_engine, wid)
    assert c["movements"] == 8 and c["materials"] == 2  # nenhuma posição nova nasce dos movimentos
    # O arquivo original da demonstração é apagado depois da carga gravada; o recibo fica.
    with app_engine.connect() as conn:
        chaves = conn.execute(text("SELECT storage_key, estado FROM import_files WHERE workspace_id = :w"),
                              {"w": wid}).all()
    pasta = Path(os.environ["UPLOAD_DIR"])
    assert all(not (pasta / k).exists() for k, e in chaves if e == "confirmado")
    assert any((pasta / k).exists() for k, e in chaves if e != "confirmado")  # o bloqueado sem MD

    # Nenhuma linha do MD: bloqueia, e no "substituir tudo" nada é apagado.
    fora = preparar(client, wid, csv_bytes(mov_linhas([("000099", "1001")], range(1, 4))), "mov.csv", "movements")
    r = confirmar(client, wid, fora, modo="replace")
    assert r.status_code == 422 and r.json()["detail"]["message"].startswith("Nenhuma linha deste arquivo")
    assert contagens(app_engine, wid)["movements"] == 8


def test_plano_ativo_nao_filtra_movimentos(client: TestClient, ws: int, app_engine: Engine) -> None:
    mov = preparar(client, ws, csv_bytes(mov_linhas([("000001", "1001")], range(1, 4))), "mov.csv", "movements")
    r = confirmar(client, ws, mov)
    assert r.status_code == 202
    recibo = client.get(f"{URL}/cargas/{r.json()['carga_id']}", headers=cabecalhos(ws)).json()
    assert "ignoradas_demonstracao" not in recibo["resumo"]
    assert contagens(app_engine, ws)["movements"] == 4


def test_carga_e_confirmacao_de_outro_espaco_404(client: TestClient, ws: int, outro: int) -> None:
    aid = preparar(client, ws, csv_bytes(md_linhas(1)))
    r = confirmar(client, outro, aid)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "arquivo_nao_encontrado"
    carga_id = confirmar(client, ws, aid).json()["carga_id"]
    r = client.get(f"{URL}/cargas/{carga_id}", headers=cabecalhos(outro))
    assert r.status_code == 404 and r.json()["detail"]["code"] == "carga_nao_encontrada"
    assert client.get(f"{URL}/cargas/xyz", headers=cabecalhos(ws)).status_code == 404
    assert client.get(URL, headers=cabecalhos(outro)).json()["historico"] == []
    assert len(client.get(URL, headers=cabecalhos(ws)).json()["historico"]) == 1


def test_leitura_e_somente_leitura_nao_confirmam(client: TestClient, ws: int, app_engine: Engine) -> None:
    aid = preparar(client, ws, csv_bytes(md_linhas(1)))
    assert confirmar(client, ws, aid, papel="leitura").status_code == 403
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE workspaces SET plan_state = 'somente_leitura' WHERE id = :w"), {"w": ws})
    assert confirmar(client, ws, aid).status_code == 403
    assert client.get(URL, headers=cabecalhos(ws, "leitura")).status_code == 200


# --- fluxo completo: MD + movimentos + análise ----------------------------------------------------

CAB_MOV = ["Código", "Local", "Data", "Tipo movimento", "Quantidade"]


def mov_linhas(codigos: list[tuple[str, str]], dias: range = range(1, 90, 3)) -> list[list[Any]]:
    """Uma saída de 1 a cada 3 dias (01/01 a 30/03/2026) por posição, mais uma entrada no dia 1."""
    from datetime import date, timedelta

    linhas: list[list[Any]] = [CAB_MOV]
    for code, local in codigos:
        linhas.append([code, local, "01/01/2026", "E", "5"])
        for d in dias:
            linhas.append([code, local, (date(2026, 1, 1) + timedelta(days=d)).strftime("%d/%m/%Y"), "S", "1"])
    return linhas


def _md_fluxo() -> list[list[Any]]:
    linhas = md_linhas(3)
    linhas[2][3] = ""  # 000002 sem unidade
    linhas[3][10] = ""  # 000003 sem LT
    return linhas


def test_fluxo_completo_md_movimentos_e_analise(client: TestClient, ws: int, app_engine: Engine) -> None:
    aid = preparar(client, ws, xlsx(_md_fluxo(), formatos={(2, 1): "000000"}), "md.xlsx")
    assert confirmar(client, ws, aid).status_code == 202
    with app_engine.connect() as conn:
        rows = {r.code: r for r in conn.execute(text(
            "SELECT m.code, m.location, m.unit, m.unit_source, m.short_description, d.xyz_criticality, d.xyz_source, "
            "d.purchasability, d.purchasability_source, d.lead_time_days AS md_lt, p.lead_time_days AS lt, "
            "p.lead_time_source, p.review_period_days, p.service_level, p.service_level_source, p.selected_scenario "
            "FROM materials m JOIN material_master_data d ON d.material_id = m.id "
            "JOIN planning_parameters p ON p.material_id = m.id WHERE m.workspace_id = :w"), {"w": ws})}
    assert set(rows) == {"000001", "000002", "000003"}  # zeros à esquerda, mesmo em célula numérica
    um, dois, tres = rows["000001"], rows["000002"], rows["000003"]
    assert (um.unit, um.unit_source) == ("UN", "customer")
    assert (dois.unit, dois.unit_source) == (None, None)
    assert (um.xyz_criticality, um.xyz_source, um.purchasability, um.purchasability_source) == (
        "X", "agro_mro_default", 3, "agro_mro_default")
    assert (um.lt, um.lead_time_source, um.md_lt) == (15, "master_data", 15)
    assert (tres.lt, tres.lead_time_source, tres.md_lt) == (None, None, None)  # sem LT: nada de 15
    # Sem R nem cenário padrão; NS sem valor entra pela matriz V3 (origem "default", decisão de 04/12).
    assert (um.review_period_days, um.service_level, um.service_level_source, um.selected_scenario) == (
        None, None, "default", None)

    # Todas as posições com MD têm movimento: na V3, um membro da coorte (mesmo período) sem base de
    # consumo bloqueia o ABC da coorte inteira (abc_cohort_incomplete) e, sem ABC, não há NS.
    codigos = [("000001", "1001"), ("000002", "1001"), ("000003", "1001"), ("000009", "2001")]
    mov = preparar(client, ws, csv_bytes(mov_linhas(codigos)),
                   "mov.csv", "movements")
    assert confirmar(client, ws, mov).status_code == 202
    with app_engine.connect() as conn:
        sem_md = conn.execute(text("SELECT id, short_description, unit, unit_source FROM materials "
                                   "WHERE workspace_id = :w AND code = '000009'"), {"w": ws}).one()
        assert (sem_md.short_description, sem_md.unit, sem_md.unit_source) == (None, None, None)
        ids = dict(conn.execute(text("SELECT code, id FROM materials WHERE workspace_id = :w"), {"w": ws}).all())

    def analise(mid: int):
        return client.post(f"/api/v1/materials/{mid}/analysis", headers=cabecalhos(ws), json={})

    com_un = analise(ids["000001"])
    assert com_un.status_code == 200, com_un.text
    pp = com_un.json()["scenarios"]["engine"]["reorder_point"]
    assert pp["state"] == "available" and pp["value"] is not None
    assert com_un.json()["parameters"]["service_level"]["source"] == "agro_mro_v3"
    sem_un = analise(ids["000002"]).json()
    for familia in ("safety_stock", "reorder_point", "maximum_stock"):
        campo = sem_un["scenarios"]["engine"][familia]
        assert (campo["value"], campo["state"], campo["reason"]) == (None, "unavailable", "quantity_quantum_missing")
    assert sem_un["parameters"]["quantity_policy"]["reason"] == "quantity_quantum_missing"
    sem_md_r = analise(ids["000009"])
    assert sem_md_r.status_code == 422
    assert {i["code"] for i in sem_md_r.json()["detail"]["issues"]} == {"missing_date"}


def test_ns_gravado_nao_e_trocado_pelo_padrao(client: TestClient, ws: int, app_engine: Engine) -> None:
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(2)))).status_code == 202
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE planning_parameters SET service_level = 0.95, service_level_source = 'customer' "
                          "WHERE material_id = (SELECT min(id) FROM materials)"))
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(2)), "de-novo.csv")).status_code == 202
    with app_engine.connect() as conn:
        fontes = conn.execute(text("SELECT service_level_source FROM planning_parameters ORDER BY material_id")).scalars()
        assert list(fontes) == ["customer", "default"]


def test_movimentos_append_reimportar_e_replace(client: TestClient, ws: int, app_engine: Engine) -> None:
    conteudo = csv_bytes(mov_linhas([("000123", "1001")], range(1, 13, 3)))  # 1 entrada + 4 saídas
    aid = preparar(client, ws, conteudo, "mov.csv", "movements")
    c1 = confirmar(client, ws, aid).json()["carga_id"]
    aid2 = preparar(client, ws, conteudo, "mov-de-novo.csv", "movements")
    c2 = confirmar(client, ws, aid2).json()["carga_id"]
    with app_engine.connect() as conn:
        recibos = {r.public_id: r for r in conn.execute(text(
            "SELECT public_id, inseridas, atualizadas, duplicadas, linhas_recebidas FROM import_loads"))}
        assert conn.execute(text("SELECT count(*) FROM movements")).scalar_one() == 5
        assert conn.execute(text("SELECT count(DISTINCT import_load_id) FROM movements")).scalar_one() == 1
        assert conn.execute(text("SELECT DISTINCT external_system, source FROM movements")).one() == (
            "standard", "importacao")
    assert (recibos[c1].inseridas, recibos[c1].duplicadas) == (5, 0)
    assert (recibos[c2].inseridas, recibos[c2].duplicadas, recibos[c2].linhas_recebidas) == (0, 5, 5)
    for r in recibos.values():
        assert r.linhas_recebidas == r.inseridas + r.atualizadas + r.duplicadas
    # Substituir: os movimentos ativos saem; arquivos e recibos antigos ficam (AM-05).
    novo = csv_bytes([CAB_MOV, ["000123", "1001", "05/02/2026", "Saída", "2"], ["000456", "2001", "06/02/2026", "IN", "1"]])
    aid3 = preparar(client, ws, novo, "mov-novo.csv", "movements")
    assert confirmar(client, ws, aid3, "replace").status_code == 202
    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM movements")).scalar_one() == 2
        assert conn.execute(text("SELECT count(*) FROM import_loads")).scalar_one() == 3
        assert conn.execute(text("SELECT count(*) FROM import_files")).scalar_one() == 3
        assert sorted(conn.execute(text("SELECT code FROM materials")).scalars()) == ["000123", "000456"]
    assert contagens(app_engine, ws)["data_version"] == 3
    hist = client.get(URL, headers=cabecalhos(ws)).json()["historico"]
    assert [h["modo"] for h in hist] == ["replace", "append", "append"]


def test_movimentos_com_dia_mes_ano_e_tipo_sem_mapeamento(client: TestClient, ws: int) -> None:
    linhas = [["codigo", "local", "dia", "mes", "ano", "direcao", "qtd"],
              ["000123", "1001", "5", "3", "2026", "S", "1"],
              ["000123", "1001", "6", "3", "2026", "Z61", "1"]]
    aid = enviar(client, ws, csv_bytes(linhas), "mov.csv", "movements").json()["arquivo_id"]
    m = mapeamento_auto(client, ws, aid)
    assert m["occurred_on"] is None and m["occurred_day"] == "dia"
    p = previa(client, ws, aid, m).json()
    assert p["com_erro"] == 1
    assert p["erros"][0]["motivo"] == "Tipo Z61 sem mapeamento; use Entrada ou Saída."


def test_replace_sem_linhas_422(client: TestClient, ws: int, app_engine: Engine) -> None:
    conteudo = csv_bytes(mov_linhas([("000123", "1001")], range(1, 4, 3)))
    assert confirmar(client, ws, preparar(client, ws, conteudo, "a.csv", "movements")).status_code == 202
    vazio = preparar(client, ws, csv_bytes([CAB_MOV]), "vazio.csv", "movements")
    r = confirmar(client, ws, vazio, "replace")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "substituicao_vazia"
    assert contagens(app_engine, ws)["movements"] == 2


def test_planilhas_do_gerador_sintetico_entram(client: TestClient, ws: int, app_engine: Engine) -> None:
    from tools.sintetico.gerar_planilhas import gerar

    md, mov = gerar(20, 120, 400, com_erros=False)
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md))).status_code == 202
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(mov), "m.csv", "movements")).status_code == 202
    assert contagens(app_engine, ws)["movements"] == 400
    md_erros, mov_erros = gerar(20, 120, 400, com_erros=True)
    aid = enviar(client, ws, csv_bytes(md_erros)).json()["arquivo_id"]
    assert previa(client, ws, aid).json()["com_erro"] == 5
    aid = enviar(client, ws, csv_bytes(mov_erros), "m.csv", "movements").json()["arquivo_id"]
    assert previa(client, ws, aid).json()["com_erro"] == 2


def test_planilha_sintetica_completa_sai_toda_calculada(client: TestClient, ws: int, app_engine: Engine) -> None:
    """--completa (tools/sintetico): ES, PP, EM e ABC calculados em TODAS as posições."""
    from app.services.analise_material import carregar_populacao
    from app.services.leitura_posicoes import ler_posicoes
    from tools.sintetico.gerar_planilhas import gerar

    md, mov = gerar(20, 365, 500, com_erros=False, completa=True)
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md))).status_code == 202
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(mov), "m.csv", "movements")).status_code == 202
    with Session(app_engine) as db:
        leituras = ler_posicoes(carregar_populacao(db, ws))
    assert len(leituras) == 20
    for lp in leituras:
        assert lp.classes["abc_consumption"] in {"A", "B", "C"}, lp.material.code
        assert lp.classes["output_grade"] == "P", lp.material.code
        for campo in ("safety_stock", "reorder_point", "maximum_stock"):
            assert lp.fields[campo]["state"] in ("available", "zero"), (lp.material.code, campo, lp.fields[campo])
