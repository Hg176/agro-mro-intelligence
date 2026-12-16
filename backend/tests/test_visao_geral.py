"""Visão geral (app.services.visao_geral): números conferidos à mão numa massa sintética pequena.

Massa: janela 01/01 a 10/01/2026 (10 dias), LT 2, NS pela matriz V3 (origem "default"). Toda posição
com MD tem 1 entrada de 12 no dia 1 e 1 saída por dia (μ = 1). Com LT 2, toda janela de 2 dias soma
2: PP Motor = Q(LT) = 2 e ES Motor = 2 − μ×LT = 0; EM Tradicional = ES + PP = 2. Mais uma posição
sem MD (000009), criada só pelos movimentos.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import Material, MaterialMasterData, Movement, PlanningParameter
from app.services import visao_geral
from tests.sessao_teste import criar_espaco

INICIO, FIM = date(2026, 1, 1), date(2026, 1, 10)

# code, local, unidade, saldo final, preço
POSICOES = [
    ("000001", "1001", "UN", "1", "10"),     # saldo 1 < PP 2: abaixo do PP; valor 10
    ("000002", "1001", "UN", "-3", "5"),     # negativo; valor −15
    ("000003", "2001", "UN", "50", "2"),     # 50 > EM 2: acima do máximo; valor 100
    ("000004", "2001", None, "5", "1"),      # sem unidade: ES/PP/EM NC; valor 5
]


def semear(engine: Engine, *, fim_diferente: bool = False) -> tuple[int, dict[str, int]]:
    with Session(engine) as db:
        ws = criar_espaco(db, "Visão")
        ids: dict[str, int] = {}
        for i, (code, local, un, saldo, preco) in enumerate(POSICOES):
            m = Material(workspace_id=ws, code=code, location=local, short_description=f"Peça genérica {code}",
                         unit=un, unit_source="customer" if un else None)
            db.add(m)
            db.flush()
            ids[code] = m.id
            fim = FIM - timedelta(days=1) if fim_diferente and i == 2 else FIM
            db.add(MaterialMasterData(workspace_id=ws, material_id=m.id, initial_stock_date=INICIO,
                                      final_stock_date=fim, final_stock=Decimal(saldo), average_price=Decimal(preco),
                                      xyz_criticality="X", xyz_source="agro_mro_default", purchasability=3,
                                      purchasability_source="agro_mro_default"))
            db.add(PlanningParameter(workspace_id=ws, material_id=m.id, lead_time_days=2,
                                     service_level_source="default"))
            db.add(Movement(workspace_id=ws, material_id=m.id, occurred_on=INICIO, direction="IN",
                            quantity=Decimal(12), source="importacao", external_system="standard"))
            for d in range((fim - INICIO).days + 1):
                db.add(Movement(workspace_id=ws, material_id=m.id, occurred_on=INICIO + timedelta(days=d),
                                direction="OUT", quantity=Decimal(1), source="importacao", external_system="standard"))
        sem_md = Material(workspace_id=ws, code="000009", location="2001")
        db.add(sem_md)
        db.flush()
        ids["000009"] = sem_md.id
        db.add(Movement(workspace_id=ws, material_id=sem_md.id, occurred_on=INICIO, direction="OUT",
                        quantity=Decimal(1), source="importacao", external_system="standard"))
        db.commit()
    return ws, ids


def ler(engine: Engine, ws: int) -> dict:
    from app.db.base import make_sessionmaker

    return visao_geral.obter(make_sessionmaker(engine), ws)


def test_numeros_conferidos_a_mao(app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    v = ler(app_engine, ws)["visao"]
    assert v["contexto"]["posicoes"] == 5 and v["contexto"]["locais"] == 2
    assert v["contexto"]["periodo"] is None  # a posição sem MD não tem janela
    k = v["kpis"]
    assert k["valor_estoque"] == {"estado": "disponivel", "motivo": None,
                                  "valores": {"valor": "100", "posicoes_com_preco": 4}}  # 10 − 15 + 100 + 5
    assert k["abaixo_pp"]["valores"] == {"posicoes": 1, "classe_a": 1}
    assert k["saldo_negativo"]["valores"] == {"posicoes": 1}
    assert k["parado_180_dias"] == {"estado": "indisponivel", "motivo": "Regra de item parado ainda não definida",
                                    "valores": {"valor": None, "itens": None, "percentual_valor": None}}
    assert k["movimento"]["valores"] == {"entradas": 4, "saidas": 40, "periodo": None}
    assert v["conclusao"] == {"tipo": "parado_e_abaixo_pp", "valores": {
        "valor_parado": None, "percentual_valor_parado": None, "itens_parados": None,
        "posicoes_abaixo_pp": 1, "abaixo_pp_classe_a": 1}}

    # Fila: negativo (critical), abaixo do PP (high), acima do máximo (medium).
    p = v["prioridades"]
    assert p["total_fila"] == 3
    assert [i["code"] for i in p["itens"]] == ["000002", "000001", "000003"]
    assert [i["situacao"] for i in p["itens"]] == ["ruptura", "abaixo_pp", "acima_maximo"]
    um = p["itens"][1]
    assert (um["stock_quantity"], um["reorder_point"], um["fracao_barra_saldo_pp"]) == ("1", "2", "0.5")
    assert (um["location_name"], um["group_1"], um["criticality"], um["abc_estoque"], um["capa"]) == (
        "1001", None, None, None, None)
    assert p["itens"][0]["fracao_barra_saldo_pp"] == "0"  # saldo negativo: barra limitada a 0

    sinais = {s["codigo"]: s for s in v["sinais"]}
    assert sinais["saldo_negativo"] == {"codigo": "saldo_negativo", "posicoes": 1, "filtro": "saldo_negativo"}
    assert sinais["reposicao_indicada"]["posicoes"] == 1 and sinais["acima_maximo"]["posicoes"] == 1
    assert sinais["historico_insuficiente"]["posicoes"] is None and sinais["preco_ausente"]["posicoes"] is None
    assert sinais["sem_giro"]["posicoes"] == 0 and sinais["parametro_cliente"]["posicoes"] == 0

    # ABC: pesos μ×custo = 10, 5, 2, 1 (Σ 18). Acumulado 55,6% A; 83,3% B; 94,4% B; 100% C. PQR: P.
    m = {(c["linha"], c["coluna"]): c for c in v["matriz_abc_pqr"]["celulas"]}
    assert [m[("P", a)]["posicoes"] for a in "ABCD"] == [1, 2, 1, 0]
    assert m[("P", "A")]["destaque"] and m[("P", "D")]["faixa"] == 0 and m[("Q", "A")]["posicoes"] == 0
    assert v["matriz_abc_pqr"]["fora_da_grade"] == 0
    abc = {c["classe"]: c for c in v["composicao"]["abc"]["classes"]}
    assert (abc["A"]["itens"], abc["B"]["itens"], abc["C"]["itens"], abc["D"]["itens"]) == (1, 2, 1, 0)
    assert abc["A"]["percentual"] == str(Decimal(1000) / Decimal(18))
    assert abc["B"]["percentual"] == str(Decimal(700) / Decimal(18))
    assert abc["A"]["percentual_itens"] == "25" and abc["N"]["percentual"] is None
    assert v["composicao"]["abc"]["destaque"] == {"classe": "A", "percentual_itens": "25",
                                                  "percentual_valor": abc["A"]["percentual"]}
    pqr = {c["classe"]: c for c in v["composicao"]["pqr"]["classes"]}
    assert (pqr["P"]["itens"], pqr["P"]["percentual"], pqr["P"]["fracao_barra"]) == (4, "100", "1")
    xyz = {c["classe"]: c["itens"] for c in v["composicao"]["xyz"]["classes"]}
    assert xyz == {"X": 4, "Y": 0, "Z": 0}  # a posição sem MD fica fora do denominador
    assert [c["classe"] for c in v["composicao"]["comprabilidade"]["classes"]] == ["1", "2", "3"]

    assert v["implantacao"] == {"concluidas": 4, "total": 5, "etapas": [
        {"id": "dados_mestres", "concluida": True}, {"id": "movimentos", "concluida": True},
        {"id": "precos", "concluida": True}, {"id": "nivel_servico", "concluida": True},
        {"id": "pedidos_em_aberto", "concluida": False}]}
    assert v["memoria"]["versao_calculo"].startswith("Motor V3 (") and v["memoria"]["regras"] == "Padrão Agro MRO"


def test_sem_unidade_e_sem_md_ficam_sem_calculo_com_motivo(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    linhas = {l["code"]: l for l in ler(app_engine, ws)["linhas"]}
    assert (linhas["000004"]["situacao"], linhas["000004"]["motivo_situacao"]) == (
        "sem_calculo", "Falta a unidade de medida ou o múltiplo de embalagem")
    assert linhas["000004"]["reorder_point"] is None  # NC não vira zero
    assert (linhas["000009"]["situacao"], linhas["000009"]["motivo_situacao"]) == ("sem_calculo", "Sem dados mestres")
    assert linhas["000009"]["stock_value"] is None and linhas["000009"]["abc"] is None


def test_duas_datas_finais_valor_indisponivel(app_engine: Engine) -> None:
    ws, _ = semear(app_engine, fim_diferente=True)
    k = ler(app_engine, ws)["visao"]["kpis"]["valor_estoque"]
    assert k == {"estado": "indisponivel", "motivo": "Datas finais diferentes; sem total único",
                 "valores": {"valor": None, "posicoes_com_preco": 4}}


def test_espaco_vazio(app_engine: Engine) -> None:
    with Session(app_engine) as db:
        ws = criar_espaco(db, "Vazio")
        db.commit()
    v = ler(app_engine, ws)["visao"]
    assert v["contexto"]["posicoes"] == 0 and v["conclusao"] is None
    assert all(k["estado"] == "indisponivel" and k["motivo"] == "Nenhum dado importado ainda" for k in v["kpis"].values())
    assert v["implantacao"]["concluidas"] == 0 and v["prioridades"] == {"total_fila": 0, "itens": []}


def test_cache_por_versao_dos_dados(app_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    ws, _ = semear(app_engine)
    chamadas = []
    real = visao_geral.ler_posicoes
    monkeypatch.setattr(visao_geral, "ler_posicoes", lambda pop: chamadas.append(1) or real(pop))
    primeira = ler(app_engine, ws)
    segunda = ler(app_engine, ws)
    assert len(chamadas) == 1 and primeira == segunda
    # Carga nova: data_version sobe, a leitura é refeita e a antiga sai do cache.
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE material_master_data SET final_stock = 0 WHERE workspace_id = :w "
                          "AND material_id = (SELECT id FROM materials WHERE code = '000003' AND workspace_id = :w)"),
                     {"w": ws})
        conn.execute(text("UPDATE workspaces SET data_version = data_version + 1 WHERE id = :w"), {"w": ws})
    terceira = ler(app_engine, ws)
    assert len(chamadas) == 2
    assert terceira["visao"]["kpis"]["valor_estoque"]["valores"]["valor"] == "0"  # 10 − 15 + 0 + 5
    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT data_version FROM visao_geral_leituras WHERE workspace_id = :w"),
                            {"w": ws}).scalars().all() == [1]


def test_leituras_guardadas_sem_a_ficha_completa(app_engine: Engine) -> None:
    """Regressão (16/12/2026): guardar a ficha completa (read/sheet) de cada posição até o fim
    estourava o limite de memória da API num espaço de 15,6 mil posições."""
    ws, _ = semear(app_engine)
    with Session(app_engine) as db:
        from app.services.analise_material import carregar_populacao
        leituras = visao_geral.ler_posicoes(carregar_populacao(db, ws))
        db.rollback()
    assert leituras and all(lp.read is None for lp in leituras)
    assert all(lp.sheet is None or set(lp.sheet) == {"classification_view"} for lp in leituras)
    assert any(lp.context.movements for lp in leituras)


def test_populacoes_de_espacos_nao_se_misturam(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    with Session(app_engine) as db:
        outro = criar_espaco(db, "Outro")
        db.add(Material(workspace_id=outro, code="000001", location="1001"))
        db.commit()
    a, b = ler(app_engine, ws)["visao"], ler(app_engine, outro)["visao"]
    assert (a["contexto"]["posicoes"], b["contexto"]["posicoes"]) == (5, 1)
    assert b["kpis"]["valor_estoque"]["valores"]["valor"] is None
