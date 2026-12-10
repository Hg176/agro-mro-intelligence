"""GET /api/v1/me, espaço obrigatório (409), membro removido e cabeçalhos de cache (D11-A06)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.deps import relogio
from app.main import create_app
from app.models import Material, Movement, WorkspaceMember
from app.services.autenticacao import agora_utc, criar_sessao
from tests.sessao_teste import COOKIE, cliente_logado, criar_espaco, criar_pessoa, vincular

AGORA = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)


def _posicao(db: Session, ws: int, code: str, local: str) -> int:
    m = Material(workspace_id=ws, code=code, location=local, short_description="Item fictício", unit="UN")
    db.add(m)
    db.flush()
    return m.id


def test_me_no_formato_do_front(app_engine: Engine) -> None:
    app = create_app()
    app.dependency_overrides[relogio] = lambda: AGORA
    acesso = cliente_logado(app, app_engine, papel="analista", plano="demonstracao", nome_espaco="Usina Fictícia")
    with Session(app_engine) as db:
        a = _posicao(db, acesso.workspace_id, "000100", "ALMOX-01")
        _posicao(db, acesso.workspace_id, "000100", "ALMOX-02")
        _posicao(db, acesso.workspace_id, "000200", "ALMOX-01")
        for dia in (date(2026, 9, 1), date(2026, 9, 30)):
            db.add(Movement(workspace_id=acesso.workspace_id, material_id=a, occurred_on=dia, direction="OUT",
                            quantity=Decimal(1), source="teste", created_at=AGORA - timedelta(days=2)))
        db.commit()
    with acesso.cliente as c:
        r = c.get("/api/v1/me")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["usuario"] == {"nome": "Pessoa de teste", "email": acesso.pessoa.email, "iniciais": "PT"}
    assert d["espaco"] == {
        "nome": "Usina Fictícia", "locais": 2,
        "periodo": {"inicio": "2026-09-01", "fim": "2026-09-30"},
        "atualizacao": {"em": (AGORA - timedelta(days=2)).isoformat(), "ha_dias": 2},
    }
    # Demonstração: usados = linhas do MD (estas posições não têm MD), limite 10 (Sander, 10/12/2026).
    assert d["plano"] == {"estado": "demonstracao", "itens_usados": 0, "itens_limite": 10,
                          "fracao_uso": "0", "renova_em": None}
    assert d["papel"] == "analista" and d["tem_outros_espacos"] is False
    assert d["permissoes"] == {"importar": True, "simular": True, "validar": True, "exportar_excel": False,
                               "editar_regras": True, "editar_fotos": True, "gerenciar_espaco": False}


def test_me_sem_movimentos_periodo_e_atualizacao_nulos(app_engine: Engine) -> None:
    acesso = cliente_logado(create_app(), app_engine)
    with acesso.cliente as c:
        d = c.get("/api/v1/me").json()
    assert d["espaco"]["periodo"] is None and d["espaco"]["atualizacao"] is None
    assert d["espaco"]["locais"] == 0 and d["plano"]["itens_usados"] == 0


def test_tem_outros_espacos(app_engine: Engine) -> None:
    acesso = cliente_logado(create_app(), app_engine)
    with Session(app_engine) as db:
        vincular(db, criar_espaco(db, "Outro"), acesso.pessoa.user_id, "leitura")
        db.commit()
    with acesso.cliente as c:
        assert c.get("/api/v1/me").json()["tem_outros_espacos"] is True


def test_sem_espaco_escolhido_409(client: TestClient, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        p = criar_pessoa(db)
        vincular(db, criar_espaco(db, "A"), p.user_id)
        vincular(db, criar_espaco(db, "B"), p.user_id)
        token, _ = criar_sessao(db, p.user_id, persistente=False, workspace_id=None, agora=agora_utc())
        db.commit()
    client.cookies.set(COOKIE, token, path="/api")
    r = client.get("/api/v1/me")
    assert r.status_code == 409
    assert r.json() == {"detail": {"code": "espaco_nao_escolhido", "message": "Escolha um espaço para continuar."}}


def test_removido_do_espaco_com_a_sessao_aberta_perde_o_acesso_na_hora(app_engine: Engine) -> None:
    acesso = cliente_logado(create_app(), app_engine)
    with acesso.cliente as c:
        assert c.get("/api/v1/me").status_code == 200
        with Session(app_engine) as db:
            db.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id == acesso.pessoa.user_id))
            db.commit()
        r = c.get("/api/v1/me")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "espaco_nao_escolhido"
    assert "Espaço de teste" not in r.text


def test_sem_sessao_401_e_cache_privado_em_toda_resposta_da_api(client: TestClient, app_engine: Engine) -> None:
    r = client.get("/api/v1/me")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "sessao_expirada"
    for resposta in (r, client.get("/api/v1/health"), client.post("/api/v1/sessao", json={})):
        assert resposta.headers["cache-control"] == "private, no-store"
        assert resposta.headers["pragma"] == "no-cache"
        assert resposta.headers["vary"] == "Cookie"
    acesso = cliente_logado(create_app(), app_engine)
    with acesso.cliente as c:
        ok = c.get("/api/v1/me")
    assert ok.headers["cache-control"] == "private, no-store" and ok.headers["vary"] == "Cookie"
