"""Uso do sistema (migração 0023): o que é contado e a tela Uso do painel (/api/v1/admin/uso).

O mais importante: só soma números do dia (sem IP, sem cookie novo), a equipe nunca entra na conta,
cliente comum não abre a tela (404) e quem apaga a conta leva junto os dias de uso."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import (
    ScreenViewDay,
    SiteVisitDay,
    StaffLog,
    Subscription,
    UsageDay,
    User,
    UserSession,
    Workspace,
    WorkspaceMember,
)
from app.services import uso
from tests.conta_teste import Relogio
from tests.sessao_teste import CABECALHO_CSRF, Acesso
from tests.test_admin_api import AGORA, _equipe, _logado, _rodar, app, relogio  # noqa: F401 (fixtures)

URL = "/api/v1/uso"
HOJE = date(2026, 12, 23)  # AGORA = 23/12 12:00 em Cuiabá


def _dias(engine: Engine) -> list[tuple[int, date]]:
    with Session(engine) as db:
        return [(d.user_id, d.day) for d in db.scalars(select(UsageDay).order_by(UsageDay.user_id, UsageDay.day))]


def _telas(engine: Engine) -> dict[str, int]:
    with Session(engine) as db:
        return {t.screen: t.views for t in db.scalars(select(ScreenViewDay))}


def _visitas(engine: Engine) -> dict[str, int]:
    with Session(engine) as db:
        return {v.page: v.views for v in db.scalars(select(SiteVisitDay))}


@pytest.fixture
def cliente(app: FastAPI, app_engine: Engine) -> Iterator[Acesso]:
    acesso = _logado(app, app_engine)
    with acesso.cliente:
        yield acesso


# --- o que é contado ------------------------------------------------------------------------------

def test_dia_de_uso_grava_na_renovacao_da_sessao_no_dia_de_cuiaba(app: FastAPI, app_engine: Engine,
                                                                 relogio: Relogio, cliente: Acesso) -> None:
    # 23/12 03:30 UTC ainda é 22/12 em Cuiabá (UTC-4).
    relogio.agora = datetime(2026, 12, 23, 3, 30, tzinfo=UTC)
    with Session(app_engine) as db:
        db.execute(update(UserSession).values(last_seen_at=relogio.agora - timedelta(minutes=6),
                                              created_at=relogio.agora - timedelta(minutes=6)))
        db.commit()
    assert cliente.cliente.get("/api/v1/me").status_code == 200
    assert _dias(app_engine) == [(cliente.pessoa.user_id, date(2026, 12, 22))]
    # Dentro dos 5 minutos a sessão não renova e nada é gravado de novo; no dia seguinte, grava.
    relogio.agora = datetime(2026, 12, 23, 4, 10, tzinfo=UTC)
    assert cliente.cliente.get("/api/v1/me").status_code == 200
    assert _dias(app_engine) == [(cliente.pessoa.user_id, date(2026, 12, 22)),
                                 (cliente.pessoa.user_id, date(2026, 12, 23))]


def test_equipe_nao_grava_dia_de_uso(app: FastAPI, app_engine: Engine) -> None:
    acesso = _equipe(app, app_engine)
    with acesso.cliente:
        assert acesso.cliente.get("/api/v1/me").status_code == 200
    assert _dias(app_engine) == []


def test_tela_conta_so_o_total_do_dia(app_engine: Engine, cliente: Acesso) -> None:
    for tela in ("visao_geral", "visao_geral", "materiais"):
        assert cliente.cliente.post(f"{URL}/tela", json={"tela": tela}).status_code == 204
    assert _telas(app_engine) == {"visao_geral": 2, "materiais": 1}
    # Chave fora da lista e campo a mais são recusados, sem contar.
    assert cliente.cliente.post(f"{URL}/tela", json={"tela": "/app/x"}).status_code == 422
    assert cliente.cliente.post(f"{URL}/tela", json={"tela": "materiais", "sku": "001"}).status_code == 422
    assert _telas(app_engine) == {"visao_geral": 2, "materiais": 1}


def test_tela_exige_login_e_ignora_a_equipe(app: FastAPI, app_engine: Engine) -> None:
    from fastapi.testclient import TestClient

    with TestClient(app, headers=CABECALHO_CSRF) as anonimo:
        assert anonimo.post(f"{URL}/tela", json={"tela": "materiais"}).status_code == 401
    acesso = _equipe(app, app_engine)
    with acesso.cliente:
        assert acesso.cliente.post(f"{URL}/tela", json={"tela": "materiais"}).status_code == 204
    assert _telas(app_engine) == {}


def test_visita_sem_login_conta_e_equipe_nao(app: FastAPI, app_engine: Engine) -> None:
    from fastapi.testclient import TestClient

    with TestClient(app, headers=CABECALHO_CSRF) as anonimo:
        for pagina in ("landing", "landing", "criar_conta"):
            r = anonimo.post(f"{URL}/visita", json={"pagina": pagina})
            assert r.status_code == 204 and "set-cookie" not in r.headers
        assert anonimo.post(f"{URL}/visita", json={"pagina": "outra"}).status_code == 422
    with TestClient(app) as sem_csrf:
        assert sem_csrf.post(f"{URL}/visita", json={"pagina": "landing"}).status_code == 403
    acesso = _equipe(app, app_engine)
    with acesso.cliente:
        assert acesso.cliente.post(f"{URL}/visita", json={"pagina": "landing"}).status_code == 204
    assert _visitas(app_engine) == {"landing": 2, "criar_conta": 1}


def test_apagar_a_conta_leva_os_dias_de_uso(app_engine: Engine, cliente: Acesso) -> None:
    with Session(app_engine) as db:
        uso.registrar_dia(db, cliente.pessoa.user_id, agora=AGORA, fuso=uso.ZoneInfo("America/Cuiaba"))
        db.commit()
    assert len(_dias(app_engine)) == 1
    with Session(app_engine) as db:
        db.execute(delete(UserSession).where(UserSession.user_id == cliente.pessoa.user_id))
        db.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id == cliente.pessoa.user_id))
        db.execute(delete(User).where(User.id == cliente.pessoa.user_id))
        db.commit()
    assert _dias(app_engine) == []


def test_limpar_demos_apaga_o_que_passou_de_13_meses(app_engine: Engine, cliente: Acesso) -> None:
    antigo, recente = HOJE - timedelta(days=401), HOJE - timedelta(days=399)
    with Session(app_engine) as db:
        for dia in (antigo, recente):
            db.add(UsageDay(user_id=cliente.pessoa.user_id, day=dia))
            db.add(ScreenViewDay(day=dia, screen="materiais", views=3))
            db.add(SiteVisitDay(day=dia, page="landing", views=5))
        db.commit()
    with Session(app_engine) as db:
        assert uso.apagar_antigos(db, hoje=HOJE) == 3
        db.commit()
    assert _dias(app_engine) == [(cliente.pessoa.user_id, recente)]


# --- a tela Uso -----------------------------------------------------------------------------------

def _preparar_tela(engine: Engine, cliente: Acesso) -> tuple[int, int]:
    """Cliente online, uma demonstração parada há 20 dias e uma assinatura paga ontem."""
    with Session(engine) as db:
        db.execute(update(UserSession).where(UserSession.user_id == cliente.pessoa.user_id)
                   .values(last_seen_at=AGORA - timedelta(minutes=30), presence_at=AGORA - timedelta(seconds=90)))
        db.execute(update(Workspace).where(Workspace.id == cliente.workspace_id)
                   .values(last_access_at=AGORA, created_at=AGORA - timedelta(days=3)))
        parada = Workspace(name="Parada", plan_state="demonstracao", created_at=AGORA - timedelta(days=60),
                           last_access_at=AGORA - timedelta(days=20))
        db.add(parada)
        db.flush()
        pessoa = User(email="parada@exemplo.test", name="Pessoa Parada", password_hash="x", is_active=True,
                      created_at=AGORA - timedelta(days=60))
        db.add(pessoa)
        db.flush()
        db.add(WorkspaceMember(workspace_id=parada.id, user_id=pessoa.id, role="dono"))
        for n in range(3):
            db.add(UsageDay(user_id=cliente.pessoa.user_id, day=HOJE - timedelta(days=n * 5)))
        db.add(UsageDay(user_id=pessoa.id, day=HOJE - timedelta(days=20)))
        db.add(UsageDay(user_id=pessoa.id, day=HOJE - timedelta(days=40)))  # fora dos 30 dias
        db.add(ScreenViewDay(day=HOJE, screen="materiais", views=3))
        db.add(ScreenViewDay(day=HOJE - timedelta(days=1), screen="visao_geral", views=1))
        db.add(ScreenViewDay(day=HOJE - timedelta(days=31), screen="planejamento", views=50))
        db.add(SiteVisitDay(day=HOJE, page="landing", views=40))
        db.add(SiteVisitDay(day=HOJE, page="criar_conta", views=6))
        db.add(Subscription(workspace_id=cliente.workspace_id, status="ativa", value=100,
                            external_reference="ws-teste-uso", document_masked="***.***.***-00",
                            first_paid_at=HOJE - timedelta(days=1), created_at=AGORA - timedelta(days=2)))
        db.commit()
        return parada.id, pessoa.id


def test_tela_uso_mostra_online_ativos_telas_parados_e_funil(app: FastAPI, app_engine: Engine,
                                                            cliente: Acesso) -> None:
    parada, pessoa_parada = _preparar_tela(app_engine, cliente)
    equipe = _equipe(app, app_engine)
    with Session(app_engine) as db:  # a equipe também usou hoje: não pode aparecer em lugar nenhum
        db.add(UsageDay(user_id=equipe.pessoa.user_id, day=HOJE))
        db.execute(update(Workspace).where(Workspace.id == equipe.workspace_id)
                   .values(plan_state="demonstracao", last_access_at=AGORA - timedelta(days=30)))
        db.commit()
    with equipe.cliente:
        r = equipe.cliente.get("/api/v1/admin/uso")
    assert r.status_code == 200
    d = r.json()
    assert d["online"]["total"] == 1
    assert [p["conta_id"] for p in d["online"]["pessoas"]] == [cliente.workspace_id]
    assert d["online"]["pessoas"][0]["visto_ha"] == "1 min"
    assert d["ativos"] == {"hoje": 1, "dias_7": 1, "dias_30": 2}
    assert len(d["por_dia"]) == 30 and d["por_dia"][-1] == {"dia": "2026-12-23", "ativos": 1}
    assert d["desde"] == "2026-11-24"
    assert [(t["tela"], t["aberturas"], t["fracao"]) for t in d["telas"]] == [
        ("materiais", 3, "0.750"), ("visao_geral", 1, "0.250")]
    assert d["pararam"]["total"] == 1
    assert d["pararam"]["itens"][0] | {} == {
        "conta_id": parada, "nome": "Pessoa Parada", "email": "parada@exemplo.test", "plano": "demonstracao",
        "ultimo_acesso": "2026-12-03T16:00:00Z", "parado_ha": "20 dias"}
    assert d["funil"] == {"visitas_landing": 40, "visitas_criar_conta": 6, "contas_novas": 1, "assinaram": 1}
    with Session(app_engine) as db:
        assert db.scalars(select(StaffLog.action)).all()[-1] == "viu_uso"
    assert pessoa_parada not in {p["conta_id"] for p in d["online"]["pessoas"]}


def test_cliente_comum_nao_abre_a_tela_uso(cliente: Acesso) -> None:
    assert cliente.cliente.get("/api/v1/admin/uso").status_code == 404


def test_tela_uso_vazia_nao_quebra(app: FastAPI, app_engine: Engine) -> None:
    equipe = _equipe(app, app_engine)
    with equipe.cliente:
        d = equipe.cliente.get("/api/v1/admin/uso").json()
    assert d["online"]["total"] == 0 and d["telas"] == [] and d["pararam"]["itens"] == []
    assert d["funil"] == {"visitas_landing": 0, "visitas_criar_conta": 0, "contas_novas": 0, "assinaram": 0}
    assert d["ativos"] == {"hoje": 0, "dias_7": 0, "dias_30": 0}


# --- online quase ao vivo (0024) ------------------------------------------------------------------

def _sessao(engine: Engine, acesso: Acesso) -> UserSession:
    """A sessão do cookie (o helper de login deixa outra, mais antiga, para trás)."""
    from app.services.autenticacao import hash_token

    with Session(engine) as db:
        return db.scalars(select(UserSession).where(UserSession.token_hash == hash_token(acesso.token))).one()


def test_presenca_marca_online_sem_renovar_a_sessao(app_engine: Engine, relogio: Relogio,
                                                    cliente: Acesso) -> None:
    antes = _sessao(app_engine, cliente)
    assert antes.presence_at is None
    relogio.agora = AGORA + timedelta(minutes=40)  # a sessão renovaria num pedido comum
    assert cliente.cliente.post(f"{URL}/presenca").status_code == 204
    depois = _sessao(app_engine, cliente)
    assert depois.presence_at == relogio.agora
    assert (depois.last_seen_at, depois.idle_expires_at) == (antes.last_seen_at, antes.idle_expires_at)
    assert _dias(app_engine) == []  # sinal não é dia de uso
    # Sinais seguidos em menos de 20 s não gravam de novo.
    relogio.agora += timedelta(seconds=10)
    assert cliente.cliente.post(f"{URL}/presenca").status_code == 204
    assert _sessao(app_engine, cliente).presence_at == AGORA + timedelta(minutes=40)


def test_presenca_sem_sessao_e_da_equipe(app: FastAPI, app_engine: Engine) -> None:
    from fastapi.testclient import TestClient

    with TestClient(app, headers=CABECALHO_CSRF) as anonimo:
        r = anonimo.post(f"{URL}/presenca")
        assert r.status_code == 401 and r.json()["detail"]["code"] == "sessao_expirada"
    equipe = _equipe(app, app_engine)
    with equipe.cliente:
        assert equipe.cliente.post(f"{URL}/presenca").status_code == 204
    assert _sessao(app_engine, equipe).presence_at is None


def test_online_conta_so_sinal_dos_ultimos_2_minutos(app: FastAPI, app_engine: Engine, relogio: Relogio,
                                                     cliente: Acesso) -> None:
    with Session(app_engine) as db:
        db.execute(update(UserSession).values(last_seen_at=AGORA - timedelta(minutes=30)))
        db.commit()
    equipe = _equipe(app, app_engine)
    with equipe.cliente:
        assert equipe.cliente.get("/api/v1/admin/uso").json()["online"]["total"] == 0
        assert cliente.cliente.post(f"{URL}/presenca").status_code == 204
        d = equipe.cliente.get("/api/v1/admin/uso").json()["online"]
        assert (d["total"], d["minutos"], d["pessoas"][0]["visto_ha"]) == (1, 2, "agora")
        relogio.agora = AGORA + timedelta(minutes=2, seconds=1)  # fechou a aba
        assert equipe.cliente.get("/api/v1/admin/uso").json()["online"]["total"] == 0
