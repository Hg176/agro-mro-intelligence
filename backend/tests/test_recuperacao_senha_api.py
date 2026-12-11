"""Recuperação de senha (/api/v1/senha) no PostgreSQL. E-mails @exemplo.test, senhas geradas aqui."""

from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import EmailOutbox, PasswordResetToken, User, UserSession
from app.services.autenticacao import agora_utc, criar_sessao, hash_token
from tests.conta_teste import Relogio, app_com_conta, cliente
from tests.sessao_teste import CABECALHO_CSRF, Pessoa, criar_espaco, criar_pessoa, senha_nova, vincular

NEUTRA = ("Se houver uma conta com este e-mail, enviamos um link para criar uma senha nova. "
          "Ele vale 30 minutos. Confira também a caixa de spam.")


@pytest.fixture
def relogio_fixo() -> Relogio:
    return Relogio(agora_utc())


@pytest.fixture
def c(monkeypatch: pytest.MonkeyPatch, relogio_fixo: Relogio):
    with cliente(app_com_conta(monkeypatch), relogio_fixo) as cl:
        yield cl


@pytest.fixture
def pessoa(app_engine: Engine) -> Pessoa:
    with Session(app_engine) as db:
        p = criar_pessoa(db, nome="Ana Souza")
        vincular(db, criar_espaco(db), p.user_id, "dono")
        db.commit()
    return p


def _esqueci(c: TestClient, email: str, **kw):
    return c.post("/api/v1/senha/esqueci", json={"email": email}, headers=CABECALHO_CSRF, **kw)


def _ultimo_token(engine: Engine) -> str:
    with Session(engine) as db:
        linha = db.scalars(select(EmailOutbox).where(EmailOutbox.kind == "redefinir_senha")
                           .order_by(EmailOutbox.id.desc())).first()
        assert linha is not None and linha.payload is not None
        return linha.payload["token"]


def _entrar(c: TestClient, email: str, senha: str):
    return c.post("/api/v1/sessao", json={"email": email, "senha": senha}, headers=CABECALHO_CSRF)


def test_opcoes_desligadas_por_padrao(client: TestClient) -> None:
    assert client.get("/api/v1/sessao/opcoes").json() == {"google": False, "recuperar_senha": False, "cadastro": False,
                                                         "termos_versao": None}
    r = client.post("/api/v1/senha/esqueci", json={"email": "a@exemplo.test"}, headers=CABECALHO_CSRF)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "recurso_desligado"


def test_opcoes_ligadas(c: TestClient) -> None:
    assert c.get("/api/v1/sessao/opcoes").json() == {"google": True, "recuperar_senha": True, "cadastro": False,
                                                    "termos_versao": None}


def test_sem_url_publica_a_recuperacao_fica_desligada(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMAIL_ATIVO", "true")
    from app.main import create_app
    with TestClient(create_app()) as cl:
        assert cl.get("/api/v1/sessao/opcoes").json()["recuperar_senha"] is False


def test_pedido_com_conta_enfileira_link_e_resposta_e_neutra(c: TestClient, pessoa: Pessoa,
                                                              owner_engine: Engine) -> None:
    r = _esqueci(c, f"  {pessoa.email.upper()} ")
    assert r.status_code == 202 and r.json() == {"message": NEUTRA}
    r2 = _esqueci(c, "ninguem@exemplo.test")
    assert r2.status_code == 202 and r2.json() == r.json()

    with Session(owner_engine) as db:
        emails = db.scalars(select(EmailOutbox)).all()
        assert len(emails) == 1  # só quem tem conta recebe
        e = emails[0]
        assert (e.kind, e.status, e.to_email, e.user_id) == ("redefinir_senha", "pendente", pessoa.email,
                                                             pessoa.user_id)
        assert e.payload["nome"] == "Ana Souza" and e.payload["minutos"] == 30
        tokens = db.scalars(select(PasswordResetToken)).all()
        assert len(tokens) == 1
        # Só o hash no banco; o e-mail vence junto com o link.
        assert tokens[0].token_hash == hash_token(e.payload["token"])
        assert e.expires_at == tokens[0].expires_at
        assert tokens[0].expires_at - tokens[0].created_at == timedelta(minutes=30)


def test_fluxo_completo_troca_senha_encerra_sessoes_e_avisa(c: TestClient, pessoa: Pessoa, app_engine: Engine,
                                                            owner_engine: Engine) -> None:
    with Session(app_engine) as db:
        criar_sessao(db, pessoa.user_id, persistente=True, workspace_id=None, agora=agora_utc())
        db.commit()
    _esqueci(c, pessoa.email)
    token = _ultimo_token(owner_engine)

    assert c.post("/api/v1/senha/conferir", json={"token": token}, headers=CABECALHO_CSRF).status_code == 204
    nova = senha_nova()
    r = c.post("/api/v1/senha/redefinir", json={"token": token, "senha": nova}, headers=CABECALHO_CSRF)
    assert r.status_code == 204, r.text

    with Session(owner_engine) as db:
        assert db.scalar(select(func.count()).select_from(UserSession)
                         .where(UserSession.revoked_at.is_(None))) == 0
        aviso = db.scalars(select(EmailOutbox).where(EmailOutbox.kind == "senha_alterada")).one()
        assert aviso.to_email == pessoa.email and "quando" in aviso.payload
        assert db.scalar(select(PasswordResetToken.used_at)) is not None

    assert _entrar(c, pessoa.email, pessoa.senha).status_code == 401
    assert _entrar(c, pessoa.email, nova).status_code == 200

    # Uso único.
    r = c.post("/api/v1/senha/redefinir", json={"token": token, "senha": senha_nova()}, headers=CABECALHO_CSRF)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "link_invalido"
    assert c.post("/api/v1/senha/conferir", json={"token": token}, headers=CABECALHO_CSRF).status_code == 400


def test_link_vencido(c: TestClient, pessoa: Pessoa, owner_engine: Engine, relogio_fixo: Relogio) -> None:
    _esqueci(c, pessoa.email)
    token = _ultimo_token(owner_engine)
    relogio_fixo.agora += timedelta(minutes=30)
    r = c.post("/api/v1/senha/redefinir", json={"token": token, "senha": senha_nova()}, headers=CABECALHO_CSRF)
    assert r.status_code == 400 and r.json()["detail"]["message"] == "Este link venceu ou já foi usado. Peça um link novo."


def test_token_inexistente_e_lixo(c: TestClient) -> None:
    for token in ("x", "a" * 43, "../../etc"):
        r = c.post("/api/v1/senha/conferir", json={"token": token}, headers=CABECALHO_CSRF)
        assert r.status_code == 400
    r = c.post("/api/v1/senha/conferir", json={"token": "a" * 201}, headers=CABECALHO_CSRF)
    assert r.status_code == 422


def test_pedido_novo_invalida_o_link_anterior(c: TestClient, pessoa: Pessoa, owner_engine: Engine,
                                             relogio_fixo: Relogio) -> None:
    _esqueci(c, pessoa.email)
    primeiro = _ultimo_token(owner_engine)
    relogio_fixo.agora += timedelta(seconds=5)
    _esqueci(c, pessoa.email)
    segundo = _ultimo_token(owner_engine)
    assert primeiro != segundo
    assert c.post("/api/v1/senha/conferir", json={"token": primeiro}, headers=CABECALHO_CSRF).status_code == 400
    assert c.post("/api/v1/senha/conferir", json={"token": segundo}, headers=CABECALHO_CSRF).status_code == 204


def test_senha_fora_do_tamanho_nao_gasta_o_link(c: TestClient, pessoa: Pessoa, owner_engine: Engine) -> None:
    _esqueci(c, pessoa.email)
    token = _ultimo_token(owner_engine)
    r = c.post("/api/v1/senha/redefinir", json={"token": token, "senha": "curta"}, headers=CABECALHO_CSRF)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "senha_invalida"
    assert "curta" not in r.text
    assert c.post("/api/v1/senha/conferir", json={"token": token}, headers=CABECALHO_CSRF).status_code == 204


def test_limite_por_email_e_silencioso(c: TestClient, pessoa: Pessoa, owner_engine: Engine) -> None:
    for _ in range(5):
        r = _esqueci(c, pessoa.email)
        assert r.status_code == 202 and r.json() == {"message": NEUTRA}
    with Session(owner_engine) as db:
        assert db.scalar(select(func.count()).select_from(EmailOutbox)) == 3


def test_limite_por_ip_responde_429(c: TestClient, relogio_fixo: Relogio) -> None:
    for i in range(10):
        assert _esqueci(c, f"p{i}@exemplo.test").status_code == 202
    r = _esqueci(c, "outro@exemplo.test")
    assert r.status_code == 429 and r.json()["detail"]["code"] == "muitos_pedidos"
    assert 1 <= int(r.headers["Retry-After"]) <= 3601
    relogio_fixo.agora += timedelta(hours=1, seconds=1)
    assert _esqueci(c, "outro@exemplo.test").status_code == 202


def test_usuario_inativo_nao_recebe_e_link_dele_nao_vale(c: TestClient, pessoa: Pessoa, app_engine: Engine,
                                                         owner_engine: Engine) -> None:
    _esqueci(c, pessoa.email)
    token = _ultimo_token(owner_engine)
    with Session(app_engine) as db:
        db.get(User, pessoa.user_id).is_active = False
        db.commit()
    assert c.post("/api/v1/senha/conferir", json={"token": token}, headers=CABECALHO_CSRF).status_code == 400
    with Session(owner_engine) as db:
        antes = db.scalar(select(func.count()).select_from(EmailOutbox))
    _esqueci(c, pessoa.email)
    with Session(owner_engine) as db:
        assert db.scalar(select(func.count()).select_from(EmailOutbox)) == antes


def test_redefinir_libera_o_bloqueio_de_tentativas(c: TestClient, pessoa: Pessoa, owner_engine: Engine) -> None:
    for _ in range(5):
        _entrar(c, pessoa.email, "errada-errada")
    assert _entrar(c, pessoa.email, pessoa.senha).status_code == 429
    _esqueci(c, pessoa.email)
    nova = senha_nova()
    c.post("/api/v1/senha/redefinir", json={"token": _ultimo_token(owner_engine), "senha": nova},
           headers=CABECALHO_CSRF)
    assert _entrar(c, pessoa.email, nova).status_code == 200


def test_csrf_e_origem(c: TestClient, pessoa: Pessoa) -> None:
    r = c.post("/api/v1/senha/esqueci", json={"email": pessoa.email})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "csrf"
    r = c.post("/api/v1/senha/esqueci", json={"email": pessoa.email},
               headers={**CABECALHO_CSRF, "Origin": "https://mal.exemplo.test"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "origem_recusada"


def test_logs_sem_email_e_sem_token(c: TestClient, pessoa: Pessoa, owner_engine: Engine,
                                    caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    _esqueci(c, pessoa.email)
    token = _ultimo_token(owner_engine)
    nova = senha_nova()
    c.post("/api/v1/senha/redefinir", json={"token": token, "senha": nova}, headers=CABECALHO_CSRF)
    texto = caplog.text
    assert pessoa.email not in texto and token not in texto and nova not in texto
    assert "recuperacao de senha pedida" in texto and "senha redefinida" in texto
