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


def pronta(client: TestClient, ws: int, papel: str = "dono"):
    """GET da Visão geral esperando o pré-cálculo. No TestClient a tarefa em segundo plano roda
    antes de a chamada voltar: o 1º GET responde 202 (calculando) e o 2º já lê do cache."""
    r = client.get(URL, headers=cabecalhos(ws, papel))
    if r.status_code == 202:
        assert r.json()["estado"] == "calculando"
        r = client.get(URL, headers=cabecalhos(ws, papel))
    return r


def test_formato_igual_ao_de_tipos_ts(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    r = pronta(client, ws)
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
    assert pronta(client, ws, "leitura").status_code == 200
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
    va, vb = pronta(client, a).json(), pronta(client, b).json()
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
    assert r.status_code == 409 and r.json()["detail"]["code"] == "visao_calculando"  # agenda o cálculo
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


# --- pré-cálculo em segundo plano (opção a) -------------------------------------------------------

def _linhas_do_cache(engine: Engine, ws: int) -> list[int]:
    with engine.connect() as conn:
        return list(conn.execute(text("SELECT data_version FROM visao_geral_leituras WHERE workspace_id = :w"),
                                 {"w": ws}).scalars())


def test_primeiro_get_calcula_em_segundo_plano(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    r = client.get(URL, headers=cabecalhos(ws))
    assert r.status_code == 202
    corpo = r.json()
    assert corpo["estado"] == "calculando"
    assert corpo["message"] == "Calculando a sua visão geral, pode levar alguns segundos."
    # Para a barra de progresso: só etapa e números de tempo (sem fila, nada decorrido).
    assert {k: corpo[k] for k in ("etapa", "a_frente", "decorrido_s")} == {
        "etapa": "calculando", "a_frente": 0, "decorrido_s": None}
    assert corpo["estimativa_s"] >= 1
    assert _linhas_do_cache(app_engine, ws) == [0]
    assert client.get(URL, headers=cabecalhos(ws)).status_code == 200


def test_enquanto_outro_calcula_nao_agenda_de_novo(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    with app_engine.connect() as trava:
        trava.execute(text("SELECT pg_advisory_lock(7102, :w)"), {"w": ws})
        try:
            assert client.get(URL, headers=cabecalhos(ws)).status_code == 202
            assert _linhas_do_cache(app_engine, ws) == []  # ninguém novo foi calcular
        finally:
            trava.execute(text("SELECT pg_advisory_unlock(7102, :w)"), {"w": ws})
    assert pronta(client, ws).status_code == 200


def test_confirmar_carga_pre_calcula_a_versao_nova(client: TestClient, app_engine: Engine) -> None:
    from tests.importacao.planilhas import csv_bytes
    from tests.test_importacao_api import confirmar, md_linhas, preparar

    with Session(app_engine) as db:
        ws = criar_espaco(db, "Pré-cálculo")
        db.commit()
    assert confirmar(client, ws, preparar(client, ws, csv_bytes(md_linhas(3)))).status_code == 202
    assert _linhas_do_cache(app_engine, ws) == [1]  # a tarefa rodou depois da resposta
    r = client.get(URL, headers=cabecalhos(ws))
    assert r.status_code == 200 and r.json()["contexto"]["posicoes"] == 3


def test_pre_calculo_que_falha_nao_levanta_e_o_get_agenda_de_novo(
        client: TestClient, app_engine: Engine, monkeypatch) -> None:
    from app.services import visao_geral

    ws, _ = semear(app_engine)

    def explode(*_a, **_k):
        raise RuntimeError("falha simulada")

    real = visao_geral.obter
    monkeypatch.setattr(visao_geral, "obter", explode)
    visao_geral.pre_calcular(None, ws)  # não levanta
    assert client.get(URL, headers=cabecalhos(ws)).status_code == 202
    monkeypatch.setattr(visao_geral, "obter", real)
    assert pronta(client, ws).status_code == 200


def test_estimativa_do_tempo_pelo_numero_de_posicoes() -> None:
    from app.services.visao_geral import mensagem_calculando

    assert mensagem_calculando(5) == "Calculando a sua visão geral, pode levar alguns segundos."
    assert mensagem_calculando(1000) == "Calculando a sua visão geral, pode levar alguns segundos."  # 6,6 s
    assert mensagem_calculando(3344) == "Calculando a sua visão geral, leva cerca de 25 segundos."  # 22,1 s
    assert mensagem_calculando(9000) == "Calculando a sua visão geral, leva cerca de 1 minuto."  # 59,4 s
    assert mensagem_calculando(20000) == "Calculando a sua visão geral, leva cerca de 3 minutos."  # 132 s
