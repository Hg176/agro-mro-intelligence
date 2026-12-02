"""Rotas de sessão (/api/v1/sessao) no PostgreSQL. E-mails @exemplo.test, senhas geradas aqui."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import LoginAttempt, UserSession
from app.services.autenticacao import hash_token
from tests.sessao_teste import CABECALHO_CSRF, COOKIE, Pessoa, criar_espaco, criar_pessoa, vincular

FRASE = "E-mail ou senha não conferem. Confira os dois e tente de novo."


@pytest.fixture
def pessoa(app_engine: Engine) -> tuple[Pessoa, int, int]:
    """Pessoa dona do espaço A e leitora do espaço B."""
    with Session(app_engine) as db:
        p = criar_pessoa(db, nome="Ana de Teste")
        a, b = criar_espaco(db, "Espaço A"), criar_espaco(db, "Espaço B", "demonstracao")
        vincular(db, a, p.user_id, "dono")
        vincular(db, b, p.user_id, "leitura")
        db.commit()
    return p, a, b


def _entrar(client: TestClient, email: str, senha: str, manter: bool = False):
    return client.post("/api/v1/sessao", json={"email": email, "senha": senha, "manter_conectado": manter},
                       headers=CABECALHO_CSRF)


def test_entrar_com_dois_espacos_e_escolher(client: TestClient, pessoa, owner_engine: Engine) -> None:
    p, a, b = pessoa
    r = _entrar(client, p.email, p.senha)
    assert r.status_code == 200, r.text
    assert r.json() == {"espacos": [{"id": a, "nome": "Espaço A", "papel": "dono"},
                                    {"id": b, "nome": "Espaço B", "papel": "leitura"}],
                        "espaco_atual_id": None}
    token = client.cookies.get(COOKIE)
    assert token and len(token) >= 43
    with Session(owner_engine) as db:  # só o hash do token no banco
        assert db.scalar(select(UserSession.token_hash)) == hash_token(token)

    r = client.get("/api/v1/sessao/espacos")
    assert r.status_code == 200 and r.json()["espaco_atual_id"] is None
    r = client.put("/api/v1/sessao/espaco", json={"workspace_id": b}, headers=CABECALHO_CSRF)
    assert r.json() == {"espaco_atual_id": b, "papel": "leitura"}
    assert client.get("/api/v1/sessao/espacos").json()["espaco_atual_id"] == b


def test_um_espaco_so_ja_vem_escolhido(client: TestClient, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        p = criar_pessoa(db)
        ws = criar_espaco(db)
        vincular(db, ws, p.user_id, "analista")
        db.commit()
    assert _entrar(client, p.email, p.senha).json()["espaco_atual_id"] == ws


def test_trocar_para_espaco_alheio_ou_inexistente_404(client: TestClient, pessoa, app_engine: Engine) -> None:
    p, a, _ = pessoa
    with Session(app_engine) as db:
        alheio = criar_espaco(db, "Alheio")
        db.commit()
    _entrar(client, p.email, p.senha)
    client.put("/api/v1/sessao/espaco", json={"workspace_id": a}, headers=CABECALHO_CSRF)
    corpos = []
    for alvo in (alheio, 999_999):
        r = client.put("/api/v1/sessao/espaco", json={"workspace_id": alvo}, headers=CABECALHO_CSRF)
        assert r.status_code == 404
        corpos.append(r.json())
    assert corpos[0] == corpos[1] == {"detail": {"code": "nao_encontrado", "message": "Espaço não encontrado."}}
    assert client.get("/api/v1/sessao/espacos").json()["espaco_atual_id"] == a


@pytest.mark.parametrize("caso", ["senha_errada", "inexistente", "inativo", "sem_espaco"])
def test_recusa_401_com_a_frase_do_design(client: TestClient, app_engine: Engine, caso: str) -> None:
    with Session(app_engine) as db:
        p = criar_pessoa(db, ativo=caso != "inativo")
        if caso != "sem_espaco":
            vincular(db, criar_espaco(db), p.user_id)
        db.commit()
    email = "ninguem@exemplo.test" if caso == "inexistente" else p.email
    r = _entrar(client, email, p.senha + ("x" if caso == "senha_errada" else ""))
    assert r.status_code == 401
    assert r.json() == {"detail": {"code": "credenciais_invalidas", "message": FRASE}}
    assert COOKIE not in r.headers.get("set-cookie", "")


def test_falha_fica_gravada_para_o_bloqueio(client: TestClient, pessoa, owner_engine: Engine) -> None:
    p, *_ = pessoa
    _entrar(client, p.email, "errada-" + p.senha)
    with Session(owner_engine) as db:
        assert db.scalar(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.success.is_(False))) == 1


def test_sair_revoga_e_apaga_o_cookie(client: TestClient, pessoa) -> None:
    p, *_ = pessoa
    _entrar(client, p.email, p.senha)
    token = client.cookies.get(COOKIE)
    r = client.delete("/api/v1/sessao", headers=CABECALHO_CSRF)
    assert r.status_code == 204
    assert f"{COOKIE}=" in r.headers["set-cookie"] and "Max-Age=0" in r.headers["set-cookie"]
    # Mesmo reenviando o token antigo, a sessão não vale mais.
    client.cookies.set(COOKIE, token, path="/api")
    assert client.get("/api/v1/sessao/espacos").status_code == 401


def test_duas_requisicoes_com_1_minuto_nao_gravam_last_seen_duas_vezes(
    pessoa, app_engine: Engine, owner_engine: Engine
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.api.deps import relogio
    from app.main import create_app

    p, a, _ = pessoa
    t0 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    agora = {"t": t0}
    app = create_app()
    app.dependency_overrides[relogio] = lambda: agora["t"]
    with TestClient(app) as c:
        assert _entrar(c, p.email, p.senha).status_code == 200
        c.put("/api/v1/sessao/espaco", json={"workspace_id": a}, headers=CABECALHO_CSRF)

        def last_seen():
            with Session(owner_engine) as db:
                return db.scalar(select(UserSession.last_seen_at))

        agora["t"] = t0 + timedelta(minutes=6)
        assert c.get("/api/v1/me").status_code == 200
        primeiro = last_seen()
        assert primeiro == t0 + timedelta(minutes=6)  # passou de 5 min: gravou
        agora["t"] = t0 + timedelta(minutes=7)
        assert c.get("/api/v1/me").status_code == 200
        assert last_seen() == primeiro  # 1 min depois: não grava de novo


def test_login_com_e_sem_manter_conectado_no_cookie(client: TestClient, pessoa) -> None:
    p, *_ = pessoa
    com = _entrar(client, p.email, p.senha, manter=True).headers["set-cookie"]
    assert "Max-Age=2592000" in com
    sem = _entrar(client, p.email, p.senha, manter=False).headers["set-cookie"]
    assert "Max-Age" not in sem and "expires" not in sem.lower()


def test_sair_de_todos_os_aparelhos(client: TestClient, pessoa, app_engine: Engine,
                                    caplog: pytest.LogCaptureFixture) -> None:
    p, a, _ = pessoa
    outro_aparelho = TestClient(client.app)
    for c in (client, outro_aparelho):
        _entrar(c, p.email, p.senha)
        c.put("/api/v1/sessao/espaco", json={"workspace_id": a}, headers=CABECALHO_CSRF)
        assert c.get("/api/v1/me").status_code == 200
    # Outra pessoa, no mesmo espaço, não é afetada.
    with Session(app_engine) as db:
        q = criar_pessoa(db)
        vincular(db, a, q.user_id, "analista")
        db.commit()
    terceiro = TestClient(client.app)
    _entrar(terceiro, q.email, q.senha)
    assert terceiro.get("/api/v1/me").status_code == 200

    with caplog.at_level(logging.INFO, logger="agro.auth"):
        r = client.delete("/api/v1/sessao/todas", headers=CABECALHO_CSRF)
    assert r.status_code == 204
    assert f"{COOKIE}=" in r.headers["set-cookie"] and "Max-Age=0" in r.headers["set-cookie"]
    assert f"sessoes encerradas user_id={p.user_id} total=2" in caplog.text
    assert p.email not in caplog.text
    assert client.get("/api/v1/me").status_code == 401
    assert outro_aparelho.get("/api/v1/me").status_code == 401
    assert terceiro.get("/api/v1/me").status_code == 200


def test_sair_de_todos_exige_csrf_e_sessao(client: TestClient, pessoa) -> None:
    p, *_ = pessoa
    _entrar(client, p.email, p.senha)
    r = client.delete("/api/v1/sessao/todas")  # sem X-Requested-With
    assert r.status_code == 403 and r.json()["detail"]["code"] == "csrf"
    assert client.get("/api/v1/sessao/espacos").status_code == 200  # nada foi encerrado
    anonimo = TestClient(client.app)
    r = anonimo.delete("/api/v1/sessao/todas", headers=CABECALHO_CSRF)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "sessao_expirada"


def test_sair_sem_sessao_tambem_204(client: TestClient) -> None:
    assert client.delete("/api/v1/sessao", headers=CABECALHO_CSRF).status_code == 204


def test_espacos_sem_sessao_401(client: TestClient) -> None:
    r = client.get("/api/v1/sessao/espacos")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "sessao_expirada"


def test_corpo_invalido_422_sem_ecoar_a_senha(client: TestClient) -> None:
    senha = "segredo-que-nao-pode-voltar"
    r = client.post("/api/v1/sessao", json={"email": "a@exemplo.test", "senha": senha, "extra": 1},
                    headers=CABECALHO_CSRF)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "validacao"
    assert senha not in r.text


def test_log_sem_email_em_claro_nem_senha(client: TestClient, pessoa, caplog: pytest.LogCaptureFixture) -> None:
    p, *_ = pessoa
    with caplog.at_level(logging.INFO, logger="agro.auth"):
        _entrar(client, p.email, "errada-" + p.senha)
        _entrar(client, p.email, p.senha)
    texto = caplog.text
    assert "login recusado" in texto and "login ok" in texto
    assert p.email not in texto and p.senha not in texto and "@" not in texto
