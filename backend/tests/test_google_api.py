"""Entrar com Google (/api/v1/sessao/google) com um Google falso (sem rede)."""

from __future__ import annotations

import logging
import time
import urllib.parse
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import EmailOutbox, User, UserSession
from app.services import google
from app.services.autenticacao import agora_utc, hash_token
from tests.conta_teste import CLIENT_ID, URL_PUBLICA, GoogleFalso, Relogio, app_com_conta, cliente
from tests.sessao_teste import Pessoa, criar_espaco, criar_pessoa, vincular

SUB = "109876543210987654321"


@pytest.fixture
def relogio_fixo() -> Relogio:
    return Relogio(agora_utc())


@pytest.fixture
def falso() -> GoogleFalso:
    return GoogleFalso()


@pytest.fixture
def c(monkeypatch: pytest.MonkeyPatch, relogio_fixo: Relogio, falso: GoogleFalso):
    app = app_com_conta(monkeypatch)
    app.state.cliente_google = falso
    with cliente(app, relogio_fixo) as cl:
        yield cl


@pytest.fixture
def pessoa(app_engine: Engine) -> Pessoa:
    with Session(app_engine) as db:
        p = criar_pessoa(db, nome="Beto Lima")
        vincular(db, criar_espaco(db), p.user_id, "analista")
        db.commit()
    return p


def _iniciar(c: TestClient, **params: str) -> dict[str, str]:
    r = c.get("/api/v1/sessao/google/inicio", params=params, follow_redirects=False)
    assert r.status_code == 302, r.text
    destino = urllib.parse.urlsplit(r.headers["location"])
    assert f"{destino.scheme}://{destino.netloc}{destino.path}" == google.AUTORIZAR
    return dict(urllib.parse.parse_qsl(destino.query))


def _preparar(falso: GoogleFalso, q: dict[str, str], email: str, **extra) -> None:
    falso.dados = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": SUB, "email": email,
                   "email_verified": True, "nonce": q["nonce"], "exp": int(time.time()) + 3600,
                   "iat": int(time.time()), **extra}


def _voltar(c: TestClient, q: dict[str, str], **params: str):
    return c.get("/api/v1/sessao/google/retorno", params={"code": "codigo-do-google", "state": q["state"], **params},
                 follow_redirects=False)


def test_desligado_responde_404_e_retorno_manda_para_entrar(client: TestClient) -> None:
    r = client.get("/api/v1/sessao/google/inicio", follow_redirects=False)
    assert r.status_code == 404
    r = client.get("/api/v1/sessao/google/retorno", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/entrar?erro=google_desligado"


def test_inicio_monta_o_pedido_com_pkce_state_e_nonce(c: TestClient, owner_engine: Engine) -> None:
    q = _iniciar(c, manter_conectado="true", volta="/app/materiais?q=x")
    assert q["client_id"] == CLIENT_ID
    assert q["redirect_uri"] == f"{URL_PUBLICA}/api/v1/sessao/google/retorno"
    assert q["response_type"] == "code" and q["scope"] == "openid email profile"
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) == 43
    assert len(q["state"]) >= 43 and len(q["nonce"]) >= 43
    assert c.cookies.get("agro_google") == q["state"]
    with Session(owner_engine) as db:
        from app.models import GoogleLoginRequest
        pedido = db.scalars(select(GoogleLoginRequest)).one()
        assert pedido.state_hash == hash_token(q["state"])  # só o hash do state
        assert pedido.persistent is True and pedido.return_to == "/app/materiais?q=x"
        assert pedido.expires_at - pedido.created_at == timedelta(minutes=10)


def test_primeiro_acesso_liga_a_conta_entra_e_avisa(c: TestClient, pessoa: Pessoa, falso: GoogleFalso,
                                                    owner_engine: Engine) -> None:
    q = _iniciar(c, volta="/app/planejamento")
    _preparar(falso, q, pessoa.email.upper())
    r = _voltar(c, q)
    assert r.status_code == 302 and r.headers["location"] == "/app/planejamento"
    assert c.cookies.get("agro_sessao")
    assert c.get("/api/v1/me").status_code == 200
    # PKCE: o verificador que vai ao Google bate com o desafio enviado no início.
    import base64
    import hashlib
    verificador = falso.chamadas[0]["verificador"]
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    assert desafio == q["code_challenge"]
    assert falso.chamadas[0]["redirect_uri"] == f"{URL_PUBLICA}/api/v1/sessao/google/retorno"
    with Session(owner_engine) as db:
        assert db.get(User, pessoa.user_id).google_sub == SUB
        aviso = db.scalars(select(EmailOutbox)).one()
        assert aviso.kind == "google_vinculado" and aviso.to_email == pessoa.email


def test_depois_de_ligado_vale_o_sub_mesmo_com_outro_email(c: TestClient, pessoa: Pessoa, falso: GoogleFalso,
                                                           owner_engine: Engine) -> None:
    q = _iniciar(c)
    _preparar(falso, q, pessoa.email)
    assert _voltar(c, q).headers["location"] == "/app/visao-geral"
    q = _iniciar(c)
    _preparar(falso, q, "email-novo@exemplo.test")
    assert _voltar(c, q).headers["location"] == "/app/visao-geral"
    with Session(owner_engine) as db:
        assert len(db.scalars(select(EmailOutbox)).all()) == 1  # avisa só na primeira ligação


def test_sem_conta_nao_cria_nada(c: TestClient, falso: GoogleFalso, owner_engine: Engine) -> None:
    q = _iniciar(c)
    _preparar(falso, q, "desconhecido@exemplo.test")
    r = _voltar(c, q)
    assert r.headers["location"] == "/entrar?erro=google_sem_conta"
    assert c.cookies.get("agro_sessao") is None
    with Session(owner_engine) as db:
        assert db.scalars(select(User)).all() == []
        assert db.scalars(select(UserSession)).all() == []


@pytest.mark.parametrize(("extra", "codigo"), [
    ({"email_verified": False}, "email_nao_verificado"),
    ({"aud": "outro.apps.googleusercontent.com"}, "resposta_invalida"),
    ({"iss": "https://mal.exemplo.test"}, "resposta_invalida"),
    ({"nonce": "nonce-de-outro-pedido"}, "resposta_invalida"),
    ({"exp": int(time.time()) - 600}, "resposta_invalida"),
    ({"sub": ""}, "resposta_invalida"),
])
def test_id_token_recusado(c: TestClient, pessoa: Pessoa, falso: GoogleFalso, owner_engine: Engine,
                           extra: dict, codigo: str) -> None:
    q = _iniciar(c)
    _preparar(falso, q, pessoa.email, **extra)
    assert _voltar(c, q).headers["location"] == f"/entrar?erro=google_{codigo}"
    with Session(owner_engine) as db:
        assert db.get(User, pessoa.user_id).google_sub is None
        assert db.scalars(select(UserSession)).all() == []


def test_state_de_outro_navegador_ou_repetido(c: TestClient, pessoa: Pessoa, falso: GoogleFalso) -> None:
    q = _iniciar(c)
    _preparar(falso, q, pessoa.email)
    # Sem o cookie (link de login forjado aberto noutro navegador): recusa.
    c.cookies.delete("agro_google", path="/api/v1/sessao/google")
    assert _voltar(c, q).headers["location"] == "/entrar?erro=google_pedido_invalido"
    assert falso.chamadas == []
    # State que não bate com o cookie.
    q2 = _iniciar(c)
    assert _voltar(c, {**q2, "state": q["state"]}).headers["location"] == "/entrar?erro=google_pedido_invalido"
    # Repetido: o segundo uso do mesmo state é recusado.
    q3 = _iniciar(c)
    _preparar(falso, q3, pessoa.email)
    assert _voltar(c, q3).headers["location"] == "/app/visao-geral"
    c.cookies.set("agro_google", q3["state"], path="/api/v1/sessao/google")
    assert _voltar(c, q3).headers["location"] == "/entrar?erro=google_pedido_invalido"


def test_pedido_vencido(c: TestClient, pessoa: Pessoa, falso: GoogleFalso, relogio_fixo: Relogio) -> None:
    q = _iniciar(c)
    _preparar(falso, q, pessoa.email)
    relogio_fixo.agora += timedelta(minutes=10)
    assert _voltar(c, q).headers["location"] == "/entrar?erro=google_pedido_invalido"


def test_pessoa_cancelou_no_google(c: TestClient, falso: GoogleFalso) -> None:
    q = _iniciar(c)
    r = c.get("/api/v1/sessao/google/retorno", params={"error": "access_denied", "state": q["state"]},
              follow_redirects=False)
    assert r.headers["location"] == "/entrar?erro=google_cancelado"
    assert falso.chamadas == []


def test_google_fora_do_ar(c: TestClient, pessoa: Pessoa, falso: GoogleFalso) -> None:
    q = _iniciar(c)
    falso.erro = google.GoogleRecusado("google_indisponivel")
    assert _voltar(c, q).headers["location"] == "/entrar?erro=google_google_indisponivel"


def test_conta_ja_ligada_a_outro_google(c: TestClient, pessoa: Pessoa, falso: GoogleFalso, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        db.get(User, pessoa.user_id).google_sub = "outro-sub"
        db.commit()
    q = _iniciar(c)
    _preparar(falso, q, pessoa.email)
    assert _voltar(c, q).headers["location"] == "/entrar?erro=google_outra_conta_google"


def test_inativo_ou_sem_espaco_nao_entra_e_nao_liga(c: TestClient, falso: GoogleFalso, app_engine: Engine,
                                                    owner_engine: Engine) -> None:
    with Session(app_engine) as db:
        sem_espaco = criar_pessoa(db)
        inativo = criar_pessoa(db, ativo=False)
        vincular(db, criar_espaco(db), inativo.user_id)
        db.commit()
    for p in (sem_espaco, inativo):
        q = _iniciar(c)
        _preparar(falso, q, p.email)
        assert _voltar(c, q).headers["location"] == "/entrar?erro=google_sem_acesso"
        with Session(owner_engine) as db:
            assert db.get(User, p.user_id).google_sub is None  # a transação voltou
    with Session(owner_engine) as db:
        assert db.scalars(select(EmailOutbox)).all() == []


def test_volta_para_o_painel_da_equipe(c: TestClient, pessoa: Pessoa, falso: GoogleFalso) -> None:
    q = _iniciar(c, volta="/admin/chamados/3")
    _preparar(falso, q, pessoa.email)
    assert _voltar(c, q).headers["location"] == "/admin/chamados/3"


def test_varios_espacos_vai_escolher_com_a_volta(c: TestClient, pessoa: Pessoa, falso: GoogleFalso,
                                                 app_engine: Engine) -> None:
    with Session(app_engine) as db:
        vincular(db, criar_espaco(db, "Outro"), pessoa.user_id, "leitura")
        db.commit()
    q = _iniciar(c, volta="/app/regras")
    _preparar(falso, q, pessoa.email)
    assert _voltar(c, q).headers["location"] == "/escolher-espaco?volta=%2Fapp%2Fregras"


@pytest.mark.parametrize("volta", ["https://mal.exemplo.test/app/", "//mal.exemplo.test/app/x", "/app//mal",
                                   "/app/\\mal", "/entrar", "/administrar/x", "/admin//mal", "/app/x\r\nLocation: y", "javascript:alert(1)"])
def test_volta_insegura_vira_visao_geral(c: TestClient, pessoa: Pessoa, falso: GoogleFalso, volta: str) -> None:
    q = _iniciar(c, volta=volta)
    _preparar(falso, q, pessoa.email)
    assert _voltar(c, q).headers["location"] == "/app/visao-geral"


def test_manter_conectado_vem_do_inicio(c: TestClient, pessoa: Pessoa, falso: GoogleFalso,
                                        owner_engine: Engine) -> None:
    q = _iniciar(c, manter_conectado="true")
    _preparar(falso, q, pessoa.email)
    r = _voltar(c, q)
    assert "Max-Age=2592000" in r.headers["set-cookie"] or "max-age=2592000" in r.headers["set-cookie"].lower()
    with Session(owner_engine) as db:
        assert db.scalars(select(UserSession)).one().persistent is True


def test_logs_sem_email_code_ou_tokens(c: TestClient, pessoa: Pessoa, falso: GoogleFalso,
                                       caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    q = _iniciar(c)
    _preparar(falso, q, pessoa.email)
    _voltar(c, q)
    texto = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("agro"))
    for segredo in (pessoa.email, q["state"], q["nonce"], "codigo-do-google", SUB):
        assert segredo not in texto
    assert "login google ok" in texto
