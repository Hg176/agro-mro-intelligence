"""/api/v1/saude: rota pública para monitor externo (mesmo estilo de test_health.py)."""

from __future__ import annotations

import logging
import os
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

from app.core.config import load_settings
from app.db.base import CONNECT_TIMEOUT_S
from app.db.migrations import code_head
from app.main import create_app
from app.models import UserSession
from app.services.autenticacao import agora_utc, criar_sessao
from tests.sessao_teste import COOKIE, criar_espaco, criar_pessoa, vincular

INDISPONIVEL = {"status": "indisponivel"}


def _sem_segredo(body: str) -> None:
    for var in ("TEST_DATABASE_URL", "TEST_DATABASE_URL_MIGRATIONS"):
        url = make_url(os.environ[var])
        assert url.password and url.password not in body
        assert url.username and url.username not in body
    assert "Traceback" not in body and "postgresql" not in body
    assert code_head() not in body  # nem a revisão


def test_200_com_corpo_exato_sem_cookie(client: TestClient) -> None:
    r = client.get("/api/v1/saude")
    assert r.status_code == 200
    assert r.content == b'{"status":"ok"}'
    _sem_segredo(r.text)


def test_head_200_sem_corpo(client: TestClient) -> None:
    r = client.head("/api/v1/saude")
    assert r.status_code == 200
    assert r.content == b""


def test_503_com_o_banco_fora_e_rapido(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    real = make_url(os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("DATABASE_URL", real.set(host="127.0.0.1", port=1).render_as_string(hide_password=False))
    with caplog.at_level(logging.WARNING, logger="agro_mro.saude"):
        with TestClient(create_app(load_settings()), raise_server_exceptions=False) as c:
            inicio = time.monotonic()
            r = c.get("/api/v1/saude")
            decorrido = time.monotonic() - inicio
            cabeca = c.head("/api/v1/saude")
    assert decorrido < 3 * CONNECT_TIMEOUT_S
    assert r.status_code == 503 and r.json() == INDISPONIVEL
    assert cabeca.status_code == 503 and cabeca.content == b""
    _sem_segredo(r.text)
    assert "banco inacessível" in caplog.text  # o motivo fica no log
    assert real.password not in caplog.text


def test_503_com_esquema_diferente_sem_dizer_qual(client: TestClient, owner_engine: Engine,
                                                  caplog: pytest.LogCaptureFixture) -> None:
    try:
        with owner_engine.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num = 'revisao_do_futuro'"))
        with caplog.at_level(logging.WARNING, logger="agro_mro.saude"):
            r = client.get("/api/v1/saude")
        assert r.status_code == 503 and r.json() == INDISPONIVEL
        assert "revisao_do_futuro" not in r.text
        _sem_segredo(r.text)
        assert "esquema desatualizado" in caplog.text
    finally:
        with owner_engine.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num = :h"), {"h": code_head()})
    assert client.get("/api/v1/saude").status_code == 200


def test_sem_set_cookie_e_com_cache_privado(client: TestClient) -> None:
    for r in (client.get("/api/v1/saude"), client.head("/api/v1/saude")):
        assert "set-cookie" not in r.headers
        assert r.headers["cache-control"] == "private, no-store"


def test_nao_le_nem_renova_a_sessao(client: TestClient, app_engine: Engine, owner_engine: Engine) -> None:
    # Sessão com last_seen de 10 min atrás: qualquer rota com sessão renovaria (freio de 5 min).
    antes = agora_utc() - timedelta(minutes=10)
    with Session(app_engine) as db:
        p = criar_pessoa(db)
        ws = criar_espaco(db)
        vincular(db, ws, p.user_id)
        token, _ = criar_sessao(db, p.user_id, persistente=False, workspace_id=ws, agora=antes)
        db.commit()
    client.cookies.set(COOKIE, token, path="/api")
    assert client.get("/api/v1/saude").status_code == 200
    assert client.head("/api/v1/saude").status_code == 200
    with Session(owner_engine) as db:
        assert db.scalar(select(UserSession.last_seen_at)) == antes
    # Controle: uma rota com sessão renova.
    assert client.get("/api/v1/me").status_code == 200
    with Session(owner_engine) as db:
        assert db.scalar(select(UserSession.last_seen_at)) > antes
