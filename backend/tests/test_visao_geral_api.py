"""Rotas da Visão geral (/api/v1/visao-geral e /excel) no PostgreSQL."""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.visao_geral import texto_seguro
from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_visao_geral import semear

URL = "/api/v1/visao-geral"

# Chaves de VisaoGeral e Posicao em frontend/src/api/tipos.ts.
CHAVES = {"contexto", "conclusao", "implantacao", "kpis", "prioridades", "sinais", "matriz_abc_pqr", "composicao",
          "memoria"}
CHAVES_CONTEXTO = {"posicoes", "locais", "leitura_em", "periodo"}
CHAVES_KPIS = {"valor_estoque", "parado_180_dias", "abaixo_pp", "saldo_negativo", "movimento"}
CHAVES_POSICAO = {"material_id", "code", "location", "location_name", "short_description", "unit", "group_1",
                  "group_2", "criticality", "stock_quantity", "reorder_point", "fracao_barra_saldo_pp", "situacao",
                  "motivo_situacao", "abc", "abc_estoque", "capa"}
CHAVES_CLASSE = {"classe", "percentual", "fracao_barra", "itens", "percentual_itens"}
CHAVES_MEMORIA = {"periodo", "leitura_em", "versao_calculo", "regras"}


def test_formato_igual_ao_de_tipos_ts(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    r = client.get(URL, headers=cabecalhos(ws))
    assert r.status_code == 200, r.text
    v = r.json()
    assert set(v) == CHAVES
    assert set(v["contexto"]) == CHAVES_CONTEXTO and v["contexto"]["leitura_em"].endswith("Z")
    assert set(v["kpis"]) == CHAVES_KPIS
    assert all(set(k) == {"estado", "motivo", "valores"} for k in v["kpis"].values())
    assert set(v["prioridades"]) == {"total_fila", "itens"}
    assert all(set(p) == CHAVES_POSICAO for p in v["prioridades"]["itens"])
    assert [s["codigo"] for s in v["sinais"]] == ["saldo_negativo", "reposicao_indicada", "acima_maximo", "sem_giro",
                                                 "historico_insuficiente", "preco_ausente", "parametro_cliente"]
    assert all(set(s) == {"codigo", "posicoes", "filtro"} for s in v["sinais"])
    assert set(v["matriz_abc_pqr"]) == {"celulas", "fora_da_grade"} and len(v["matriz_abc_pqr"]["celulas"]) == 16
    assert set(v["composicao"]) == {"abc", "pqr", "xyz", "comprabilidade"}
    for aba in v["composicao"].values():
        assert set(aba) == {"medida", "classes", "destaque"}
        assert all(set(c) == CHAVES_CLASSE for c in aba["classes"])
    assert set(v["memoria"]) == CHAVES_MEMORIA
    assert set(v["implantacao"]) == {"concluidas", "total", "etapas"}


def test_espaco_vazio(client: TestClient, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        ws = criar_espaco(db, "Vazio")
        db.commit()
    v = client.get(URL, headers=cabecalhos(ws)).json()
    assert v["contexto"] | {"leitura_em": None} == {"posicoes": 0, "locais": 0, "leitura_em": None, "periodo": None}
    assert {k["motivo"] for k in v["kpis"].values()} == {"Nenhum dado importado ainda"}
    assert v["conclusao"] is None and not any(e["concluida"] for e in v["implantacao"]["etapas"])


def test_leitura_ve_e_demonstracao_nao_exporta(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    assert client.get(URL, headers=cabecalhos(ws, "leitura")).status_code == 200
    assert client.get(f"{URL}/excel", headers=cabecalhos(ws, "leitura")).status_code == 403
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE workspaces SET plan_state = 'demonstracao' WHERE id = :w"), {"w": ws})
    r = client.get(f"{URL}/excel", headers=cabecalhos(ws))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "sem_permissao"
    assert client.get(URL, headers=cabecalhos(ws)).status_code == 200


def test_acesso_cruzado_numeros_de_cada_espaco(client: TestClient, app_engine: Engine) -> None:
    a, _ = semear(app_engine)
    with Session(app_engine) as db:
        b = criar_espaco(db, "Outro")
        db.commit()
    with app_engine.begin() as conn:
        conn.execute(text("INSERT INTO materials (workspace_id, code, location) VALUES (:w, '000777', '3001')"),
                     {"w": b})
    va, vb = client.get(URL, headers=cabecalhos(a)).json(), client.get(URL, headers=cabecalhos(b)).json()
    assert (va["contexto"]["posicoes"], vb["contexto"]["posicoes"]) == (5, 1)
    assert va["kpis"]["valor_estoque"]["valores"]["valor"] == "100"
    assert vb["kpis"]["valor_estoque"]["valores"]["valor"] is None
    xb = load_workbook(io.BytesIO(client.get(f"{URL}/excel", headers=cabecalhos(b)).content))
    assert [r[0] for r in xb["Posições"].iter_rows(min_row=2, values_only=True)] == ["000777"]


def test_excel_abre_com_as_duas_abas_e_protege_formula(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE materials SET short_description = '=HYPERLINK(1)' WHERE code = '000001'"))
    r = client.get(f"{URL}/excel", headers=cabecalhos(ws))
    assert r.status_code == 200
    assert r.headers["content-disposition"].startswith('attachment; filename="visao-geral-')
    livro = load_workbook(io.BytesIO(r.content))
    assert livro.sheetnames == ["Posições", "Leitura"]
    linhas = list(livro["Posições"].iter_rows(values_only=True))
    assert linhas[0][:5] == ("Código", "Local", "Descrição", "Unidade", "Saldo")
    por_codigo = {l[0]: l for l in linhas[1:]}
    assert set(por_codigo) == {"000001", "000002", "000003", "000004", "000009"}  # zeros à esquerda
    assert por_codigo["000001"][2] == "'=HYPERLINK(1)"
    assert por_codigo["000002"][4] == -3 and por_codigo["000009"][4] is None
    leitura = dict(livro["Leitura"].iter_rows(values_only=True))
    assert leitura["Leitura em"].endswith("(America/Cuiaba)") and leitura["Regras"] == "Padrão Agro MRO"


def test_texto_seguro() -> None:
    assert [texto_seguro(v) for v in ("=1", "+1", "-1", "@a", "a=1", None)] == ["'=1", "'+1", "'-1", "'@a", "a=1", None]
