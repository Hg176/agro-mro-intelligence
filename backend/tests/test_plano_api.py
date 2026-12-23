"""GET /api/v1/plano: tela Seu plano. Estado do espaço da sessão, uso, preço e limites."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.main import create_app
from app.models import Material, MaterialMasterData
from app.services.plano import resumo_do_plano
from tests.sessao_teste import cliente_logado


def _posicoes(db: Session, ws: int, quantas: int, *, com_md: int = 0) -> None:
    for i in range(quantas):
        m = Material(workspace_id=ws, code=f"{i:06d}", location="ALMOX-01", short_description="Item fictício",
                     unit="UN")
        db.add(m)
        db.flush()
        if i < com_md:
            db.add(MaterialMasterData(workspace_id=ws, material_id=m.id, final_stock=Decimal(5),
                                      initial_stock_date=date(2026, 9, 1), final_stock_date=date(2026, 9, 30)))
    db.commit()


def test_plano_ativo_no_formato_do_front(app_engine: Engine) -> None:
    acesso = cliente_logado(create_app(), app_engine, plano="ativo")
    with Session(app_engine) as db:
        _posicoes(db, acesso.workspace_id, 3, com_md=1)
    with acesso.cliente as c:
        r = c.get("/api/v1/plano")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "estado": "ativo",
        "itens_em_uso": 3,
        "demonstracao": {"itens_limite": 10, "itens_analisados": 1, "fracao_uso": "0.1"},
        "intelligence": {"preco_mensal": "100.00", "itens_limite": 1000, "cabe": True, "itens_livres": 997,
                         "fracao_uso": "0.003"},
        "posicoes_importadas": 3,
        "assinatura_disponivel": False,
        "conclusao": {"tipo": "intelligence_ativo", "valores": {"itens_em_uso": 3, "itens_limite": 1000}},
        "assinatura": None,
        "faturas": [],
    }


def test_demonstracao_conta_as_linhas_do_md(app_engine: Engine) -> None:
    acesso = cliente_logado(create_app(), app_engine, plano="demonstracao")
    with Session(app_engine) as db:
        _posicoes(db, acesso.workspace_id, 4, com_md=2)
    with acesso.cliente as c:
        d = c.get("/api/v1/plano").json()
    assert d["estado"] == "demonstracao" and d["itens_em_uso"] == 2
    assert d["demonstracao"] == {"itens_limite": 10, "itens_analisados": 2, "fracao_uso": "0.2"}
    assert d["posicoes_importadas"] == 4
    assert d["conclusao"] == {"tipo": "demonstracao", "valores": {
        "itens_analisados": 2, "limite_demonstracao": 10, "preco_mensal": "100.00", "limite_intelligence": 1000}}


def test_somente_leitura_e_espaco_vazio(app_engine: Engine) -> None:
    acesso = cliente_logado(create_app(), app_engine, plano="somente_leitura", papel="leitura")
    with acesso.cliente as c:
        d = c.get("/api/v1/plano").json()
    assert d["estado"] == "somente_leitura"
    assert d["itens_em_uso"] == 0 and d["posicoes_importadas"] == 0
    assert d["intelligence"]["cabe"] is True and d["intelligence"]["itens_livres"] == 1000
    assert d["conclusao"] is None


def test_acima_do_limite_nao_cabe() -> None:
    d = resumo_do_plano("ativo", 1001, 0)
    assert d["intelligence"]["cabe"] is False and d["intelligence"]["itens_livres"] == 0
    assert d["intelligence"]["fracao_uso"] == "1"
    assert d["conclusao"]["tipo"] == "intelligence_acima_do_limite"


def test_acesso_cruzado_so_ve_o_proprio_espaco(app_engine: Engine) -> None:
    """Duas pessoas em espaços diferentes: cada uma vê só o uso e o estado do próprio espaço."""
    app = create_app()
    a = cliente_logado(app, app_engine, plano="ativo")
    b = cliente_logado(app, app_engine, plano="demonstracao")
    with Session(app_engine) as db:
        _posicoes(db, a.workspace_id, 5, com_md=5)
    with b.cliente as c:
        d = c.get("/api/v1/plano").json()
    assert d["estado"] == "demonstracao"
    assert d["posicoes_importadas"] == 0 and d["itens_em_uso"] == 0
    with a.cliente as c:
        assert c.get("/api/v1/plano").json()["posicoes_importadas"] == 5
