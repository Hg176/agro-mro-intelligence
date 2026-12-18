"""Ficha e análise de UMA posição sem recarregar o espaço inteiro (18/12/2026).

Antes, abrir um material carregava todos os movimentos do espaço e reclassificava a coorte inteira
(17 s com 15 mil posições na VPS). Agora o cálculo da Visão geral grava as classes de cada posição
(posicao_classes) e a ficha/análise leem só a posição. O resultado tem de ser O MESMO da leitura
com a população inteira (RB-LEI-03): é isso que estes testes conferem, além do caminho antigo
quando o cálculo da versão atual ainda não existe e do isolamento por espaço.
"""

from __future__ import annotations

import json
from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.base import make_sessionmaker
from app.models import Material, PosicaoClasses
from app.services import analise_material, ficha_material, imagens_material, visao_geral
from tests.test_visao_geral import semear

HOJE = date(2026, 1, 15)


def _json(valor: object) -> str:
    return json.dumps(valor, sort_keys=True, default=str)


def _com_populacao_inteira(db: Session, ws: int, mid: int) -> tuple[dict, dict | None]:
    pop = analise_material.carregar_populacao(db, ws)
    m = db.get(Material, mid)
    ficha = ficha_material.montar_ficha(pop, m, imagens_material.listar(db, ws, mid),
                                        ficha_material.pedidos_em_aberto(db, ws, mid, HOJE))
    try:
        analise = analise_material.montar_analise(pop, m)
    except analise_material.AnaliseIndisponivel:
        analise = None
    return ficha, analise


def _rapida(db: Session, ws: int, mid: int) -> tuple[dict, dict | None]:
    ficha = ficha_material.ficha(db, ws, mid, HOJE)
    try:
        analise = analise_material.analisar(db, ws, mid)
    except analise_material.AnaliseIndisponivel:
        analise = None
    return ficha, analise


def test_calculo_grava_as_classes_de_cada_posicao_da_versao(app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    visao_geral.obter(make_sessionmaker(app_engine), ws)
    with Session(app_engine) as db:
        linhas = db.scalars(select(PosicaoClasses).where(PosicaoClasses.workspace_id == ws)).all()
        assert {r.material_id for r in linhas} == set(ids.values())
        assert {r.data_version for r in linhas} == {0}
        # Sem a lista da coorte inteira em cada posição (15 mil ids cada, num espaço grande).
        assert all("cohort_members" not in r.classes and "analysis_context" not in r.classes for r in linhas)
        assert all(r.classes["cohort_version"] for r in linhas)
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE workspaces SET data_version = data_version + 1 WHERE id = :w"), {"w": ws})
    visao_geral.obter(make_sessionmaker(app_engine), ws)
    with Session(app_engine) as db:
        versoes = db.scalars(select(PosicaoClasses.data_version).where(PosicaoClasses.workspace_id == ws)).all()
        assert set(versoes) == {1} and len(versoes) == len(ids)  # a versão anterior saiu


def test_ficha_e_analise_iguais_a_leitura_com_a_populacao_inteira(app_engine: Engine,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    ws, ids = semear(app_engine)
    visao_geral.obter(make_sessionmaker(app_engine), ws)
    with Session(app_engine) as db:
        esperado = {mid: _com_populacao_inteira(db, ws, mid) for mid in ids.values()}
        db.rollback()

    def nao_pode(*_a, **_k):
        raise AssertionError("abriu a população inteira")

    monkeypatch.setattr(analise_material, "_populacao", nao_pode)
    with Session(app_engine) as db:
        for mid in ids.values():
            ficha, analise = _rapida(db, ws, mid)
            assert _json(ficha) == _json(esperado[mid][0]), mid
            assert _json(analise) == _json(esperado[mid][1]), mid
        db.rollback()


def test_sem_o_calculo_da_versao_atual_usa_a_populacao_inteira(app_engine: Engine,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    ws, ids = semear(app_engine)
    visao_geral.obter(make_sessionmaker(app_engine), ws)
    with app_engine.begin() as conn:  # carga nova ainda não calculada
        conn.execute(text("UPDATE workspaces SET data_version = data_version + 1 WHERE id = :w"), {"w": ws})
    chamadas = []
    real = analise_material._populacao
    monkeypatch.setattr(analise_material, "_populacao", lambda db, w: chamadas.append(w) or real(db, w))
    with Session(app_engine) as db:
        ficha, _ = _rapida(db, ws, ids["000001"])
        db.rollback()
    assert chamadas == [ws, ws]  # ficha e análise
    assert ficha["classes"]["abc"]["value"] == "A"


def test_classes_de_outro_espaco_nao_servem(app_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    ws, ids = semear(app_engine)
    outro, _ = semear(app_engine)
    visao_geral.obter(make_sessionmaker(app_engine), outro)
    with app_engine.begin() as conn:  # linha forjada: classes do outro espaço com o id desta posição
        conn.execute(text("INSERT INTO posicao_classes (workspace_id, data_version, material_id, classes) "
                          "VALUES (:o, 0, :m, '{\"abc_consumption\": \"Z\"}')"), {"o": outro, "m": ids["000001"]})
    chamadas = []
    real = analise_material._populacao
    monkeypatch.setattr(analise_material, "_populacao", lambda db, w: chamadas.append(w) or real(db, w))
    with Session(app_engine) as db:
        material = db.get(Material, ids["000001"])
        pop = analise_material.carregar_posicao(db, ws, material)
        db.rollback()
    assert chamadas == [ws]  # não achou classes DESTE espaço: população inteira deste espaço
    assert pop.classes[ids["000001"]]["abc_consumption"] == "A"


def test_resumo_igual_as_contagens_das_posicoes(app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    c = visao_geral.obter(make_sessionmaker(app_engine), ws)
    r = c["resumo"]
    assert r == visao_geral.resumo(c["posicoes"])
    assert r["posicoes"] == 5 and r["abc"] == {"A": 1, "B": 2, "C": 1} and r["pqr"] == {"P": 4}
    assert [p["material_id"] for p in r["abaixo_pp"]] == [ids["000001"]]
    assert r["alertas"] == sum(len(p["sinais"]) for p in c["posicoes"])


def test_partes_da_leitura_e_cache_das_posicoes(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    sm = make_sessionmaker(app_engine)
    completo = visao_geral.obter(sm, ws)
    visao_geral.CACHE_POSICOES.limpar()
    so_resumo = visao_geral.obter(sm, ws, ("resumo",))
    assert set(so_resumo) == {"formato", "resumo"} and so_resumo["resumo"] == completo["resumo"]
    a = visao_geral.obter(sm, ws, ("posicoes",))
    b = visao_geral.obter(sm, ws, ("posicoes", "visao"))
    assert a["posicoes"] == completo["posicoes"] and b["posicoes"] is a["posicoes"]  # da memória
    assert b["visao"] == completo["visao"]
    # A linha muda (recalculada): a lista em memória não serve mais.
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE visao_geral_leituras SET payload = jsonb_set(payload, '{posicoes}', '[]') "
                          "WHERE workspace_id = :w"), {"w": ws})
    assert visao_geral.obter(sm, ws, ("posicoes",))["posicoes"] == []
    with pytest.raises(ValueError, match="partes desconhecidas"):
        with sm() as db:
            visao_geral._guardada(db, ws, 0, ("linhas_de_outro",))
