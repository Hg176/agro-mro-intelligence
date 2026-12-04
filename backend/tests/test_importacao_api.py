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
                 {"dataset": "pipeline", "disponivel": False}],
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


@pytest.mark.parametrize(("dataset", "erp", "code"), [("pipeline", "sap", "dataset_invalido"),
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
    assert d["total_campos"] == 16 and d["campos_ligados"] == 11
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
    assert guia[0] == ("Campo", "Obrigatório", "Formato") and len(guia) == 17
    # O cabeçalho do modelo é reconhecido com confiança alta.
    aid = enviar(client, ws, r.content, "modelo.xlsx").json()
    assert aid["linhas"] == 0
    r = client.get(f"{URL}/modelo", params={"dataset": "movements"}, headers=cabecalhos(ws))
    assert list(load_workbook(io.BytesIO(r.content))["Movimentos"].values)[0][:3] == ("Código", "Local", "Data")
    assert client.get(f"{URL}/modelo", params={"dataset": "pipeline"}, headers=cabecalhos(ws)).status_code == 422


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
