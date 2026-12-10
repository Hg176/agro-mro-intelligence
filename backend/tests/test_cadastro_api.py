"""Cadastro aberto com demonstração (/api/v1/cadastro) e "Criar conta com Google".

E-mails @exemplo.test, senhas geradas aqui, Google falso (sem rede).
"""

from __future__ import annotations

import logging
import time
import urllib.parse
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import EmailOutbox, SignupRequest, User, Workspace, WorkspaceMember
from app.services.autenticacao import agora_utc, hash_token
from tests.conta_teste import CLIENT_ID, TERMOS, GoogleFalso, Relogio, app_com_conta, cliente
from tests.sessao_teste import CABECALHO_CSRF, Pessoa, criar_espaco, criar_pessoa, senha_nova, vincular

NEUTRA = ("Enviamos um link para o seu e-mail. Abra para confirmar e começar a demonstração. "
          "Ele vale 24 horas. Confira também a caixa de spam.")


@pytest.fixture
def relogio_fixo() -> Relogio:
    return Relogio(agora_utc())


@pytest.fixture
def falso() -> GoogleFalso:
    return GoogleFalso()


@pytest.fixture
def c(monkeypatch: pytest.MonkeyPatch, relogio_fixo: Relogio, falso: GoogleFalso):
    app = app_com_conta(monkeypatch, cadastro=True)
    app.state.cliente_google = falso
    with cliente(app, relogio_fixo) as cl:
        yield cl


def _cadastrar(c: TestClient, email: str, *, nome: str = "Carla Dias", senha: str | None = None,
               termos: str = TERMOS, **kw):
    return c.post("/api/v1/cadastro", json={"nome": nome, "email": email, "senha": senha or senha_nova(),
                                            "termos": termos}, headers=CABECALHO_CSRF, **kw)


def _ultimo(engine: Engine, tipo: str) -> EmailOutbox:
    with Session(engine) as db:
        linha = db.scalars(select(EmailOutbox).where(EmailOutbox.kind == tipo).order_by(EmailOutbox.id.desc())).first()
        assert linha is not None
        return linha


def _confirmar(c: TestClient, token: str):
    return c.post("/api/v1/cadastro/confirmar", json={"token": token}, headers=CABECALHO_CSRF)


# --- desligado ------------------------------------------------------------------------------------

def test_fechado_por_padrao(client: TestClient) -> None:
    r = client.post("/api/v1/cadastro", json={"nome": "A B", "email": "a@exemplo.test", "senha": "x" * 12,
                                              "termos": "1"}, headers=CABECALHO_CSRF)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "recurso_desligado"
    assert client.get("/api/v1/sessao/google/inicio", params={"criar_conta": "true"},
                      follow_redirects=False).status_code == 404


def test_cadastro_sem_email_no_ar_fica_fechado(monkeypatch: pytest.MonkeyPatch) -> None:
    app = app_com_conta(monkeypatch, email=False, cadastro=True)
    with TestClient(app) as cl:
        assert cl.get("/api/v1/sessao/opcoes").json()["cadastro"] is False


def test_cadastro_aberto_exige_versao_dos_termos(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import ConfigError, load_settings
    monkeypatch.setenv("CADASTRO_ABERTO", "true")
    monkeypatch.delenv("TERMOS_VERSAO", raising=False)
    with pytest.raises(ConfigError, match="TERMOS_VERSAO"):
        load_settings()


def test_opcoes_com_cadastro(c: TestClient) -> None:
    d = c.get("/api/v1/sessao/opcoes").json()
    assert d["cadastro"] is True and d["termos_versao"] == TERMOS


# --- pedido ---------------------------------------------------------------------------------------

def test_pedido_guarda_hash_e_enfileira_link(c: TestClient, owner_engine: Engine,
                                             caplog: pytest.LogCaptureFixture) -> None:
    senha = senha_nova()
    caplog.set_level(logging.DEBUG)
    r = _cadastrar(c, "carla@exemplo.test", senha=senha)
    assert r.status_code == 202 and r.json() == {"message": NEUTRA}
    email = _ultimo(owner_engine, "confirmar_cadastro")
    token = email.payload["token"]
    assert email.to_email == "carla@exemplo.test" and email.user_id is None
    with Session(owner_engine) as db:
        pedido = db.scalars(select(SignupRequest)).one()
        assert pedido.token_hash == hash_token(token)
        assert pedido.password_hash.startswith("$argon2id$") and senha not in pedido.password_hash
        assert pedido.terms_version == TERMOS
        assert pedido.expires_at - pedido.created_at == timedelta(hours=24)
        assert email.expires_at == pedido.expires_at
        assert db.scalar(select(func.count()).select_from(User)) == 0  # nada criado antes de confirmar
    assert senha not in caplog.text and token not in caplog.text and "carla@exemplo.test" not in caplog.text


def test_email_com_conta_responde_igual_e_avisa_sem_link(c: TestClient, app_engine: Engine,
                                                          owner_engine: Engine) -> None:
    with Session(app_engine) as db:
        p = criar_pessoa(db, nome="Davi Melo")
        db.commit()
    r = _cadastrar(c, p.email.upper())
    assert r.status_code == 202 and r.json() == {"message": NEUTRA}
    aviso = _ultimo(owner_engine, "conta_existente")
    assert aviso.to_email == p.email and "token" not in aviso.payload
    with Session(owner_engine) as db:
        assert db.scalar(select(func.count()).select_from(EmailOutbox)
                         .where(EmailOutbox.kind == "confirmar_cadastro")) == 0
        assert db.scalars(select(SignupRequest)).one().token_hash is None


@pytest.mark.parametrize(("campo", "valor", "codigo"), [
    ("nome", " ", "nome_invalido"),
    ("email", "sem-arroba", "email_invalido"),
    ("senha", "curta", "senha_invalida"),
    ("termos", "versao-velha", "termos_desatualizados"),
])
def test_dados_invalidos_422(c: TestClient, campo: str, valor: str, codigo: str) -> None:
    corpo = {"nome": "Eva Reis", "email": "eva@exemplo.test", "senha": senha_nova(), "termos": TERMOS, campo: valor}
    r = c.post("/api/v1/cadastro", json=corpo, headers=CABECALHO_CSRF)
    assert r.status_code == 422 and r.json()["detail"]["code"] == codigo


def test_limites_por_email_e_por_ip(c: TestClient, owner_engine: Engine) -> None:
    for _ in range(4):
        assert _cadastrar(c, "fabio@exemplo.test").status_code == 202
    with Session(owner_engine) as db:  # o 4º do mesmo e-mail é aceito e ignorado em silêncio
        assert db.scalar(select(func.count()).select_from(EmailOutbox)) == 3
    assert _cadastrar(c, "outro@exemplo.test").status_code == 202  # o 5º do IP
    r = _cadastrar(c, "mais@exemplo.test")  # o 6º passa do limite de 5 por IP em 1 h
    assert r.status_code == 429 and 1 <= int(r.headers["Retry-After"]) <= 3601


def test_exige_csrf(c: TestClient) -> None:
    r = c.post("/api/v1/cadastro", json={"nome": "A B", "email": "a@exemplo.test", "senha": senha_nova(),
                                         "termos": TERMOS})
    assert r.status_code == 403


# --- confirmação ----------------------------------------------------------------------------------

def test_confirmar_cria_conta_demo_e_entra(c: TestClient, owner_engine: Engine) -> None:
    senha = senha_nova()
    _cadastrar(c, "gabi@exemplo.test", nome="  Gabriela   Nunes ", senha=senha)
    token = _ultimo(owner_engine, "confirmar_cadastro").payload["token"]
    assert c.post("/api/v1/cadastro/conferir", json={"token": token}, headers=CABECALHO_CSRF).status_code == 204
    r = _confirmar(c, token)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["espacos"] == [{"id": d["espaco_atual_id"], "nome": "Demonstração de Gabriela", "papel": "dono"}]
    me = c.get("/api/v1/me").json()
    assert me["usuario"]["nome"] == "Gabriela Nunes"
    assert me["plano"]["estado"] == "demonstracao" and me["plano"]["itens_limite"] == 10
    with Session(owner_engine) as db:
        u = db.scalars(select(User)).one()
        assert (u.terms_version, u.is_active) == (TERMOS, True) and u.terms_accepted_at is not None
        pedido = db.scalars(select(SignupRequest)).one()
        assert pedido.used_at is not None and pedido.password_hash is None and pedido.email is None
    # Link usado não vale de novo; a senha do cadastro entra.
    assert _confirmar(c, token).status_code == 400
    c.cookies.clear()
    r = c.post("/api/v1/sessao", json={"email": "gabi@exemplo.test", "senha": senha}, headers=CABECALHO_CSRF)
    assert r.status_code == 200


def test_link_vencido_ou_invalido(c: TestClient, owner_engine: Engine, relogio_fixo: Relogio) -> None:
    _cadastrar(c, "hugo.teste@exemplo.test")
    token = _ultimo(owner_engine, "confirmar_cadastro").payload["token"]
    for t in ("x" * 43, ""):
        r = _confirmar(c, t)
        assert r.status_code in (400, 422)
    relogio_fixo.agora += timedelta(hours=24, seconds=1)
    r = _confirmar(c, token)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "link_invalido"
    assert c.post("/api/v1/cadastro/conferir", json={"token": token}, headers=CABECALHO_CSRF).status_code == 400


def test_dois_pedidos_um_confirma_o_outro_deixa_de_valer(c: TestClient, owner_engine: Engine) -> None:
    _cadastrar(c, "iris@exemplo.test")
    primeiro = _ultimo(owner_engine, "confirmar_cadastro").payload["token"]
    _cadastrar(c, "iris@exemplo.test")
    segundo = _ultimo(owner_engine, "confirmar_cadastro").payload["token"]
    assert _confirmar(c, segundo).status_code == 200
    assert _confirmar(c, primeiro).status_code == 400
    with Session(owner_engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1


def test_conta_criada_enquanto_o_link_esperava_409(c: TestClient, owner_engine: Engine, app_engine: Engine) -> None:
    _cadastrar(c, "joao@exemplo.test")
    token = _ultimo(owner_engine, "confirmar_cadastro").payload["token"]
    with Session(app_engine) as db:
        criar_pessoa(db, email="Joao@exemplo.test")
        db.commit()
    r = _confirmar(c, token)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "conta_existente"
    assert _confirmar(c, token).status_code == 400


def test_demo_criada_e_isolada_de_outro_espaco(c: TestClient, owner_engine: Engine, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        outro = criar_espaco(db, "Espaço alheio")
        db.commit()
    _cadastrar(c, "kaio@exemplo.test")
    r = _confirmar(c, _ultimo(owner_engine, "confirmar_cadastro").payload["token"])
    assert all(e["id"] != outro for e in r.json()["espacos"])
    r = c.put("/api/v1/sessao/espaco", json={"workspace_id": outro}, headers=CABECALHO_CSRF)
    assert r.status_code == 404


# --- Google ---------------------------------------------------------------------------------------

def _iniciar(c: TestClient, **params: str) -> dict[str, str]:
    r = c.get("/api/v1/sessao/google/inicio", params=params, follow_redirects=False)
    assert r.status_code == 302, r.text
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query))


def _google(falso: GoogleFalso, q: dict[str, str], email: str, sub: str = "2222", **extra) -> None:
    falso.dados = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": sub, "email": email,
                   "email_verified": True, "nonce": q["nonce"], "exp": int(time.time()) + 3600, **extra}


def _voltar(c: TestClient, q: dict[str, str]):
    return c.get("/api/v1/sessao/google/retorno", params={"code": "codigo", "state": q["state"]},
                 follow_redirects=False)


def test_google_criar_conta_cria_demo_sem_link(c: TestClient, falso: GoogleFalso, owner_engine: Engine) -> None:
    q = _iniciar(c, criar_conta="true", termos=TERMOS)
    _google(falso, q, "lara@exemplo.test", name="Lara Prado")
    r = _voltar(c, q)
    assert r.status_code == 302 and r.headers["location"] == "/app/visao-geral"
    me = c.get("/api/v1/me").json()
    assert me["plano"]["estado"] == "demonstracao" and me["usuario"]["nome"] == "Lara Prado"
    with Session(owner_engine) as db:
        u = db.scalars(select(User)).one()
        assert (u.google_sub, u.terms_version) == ("2222", TERMOS)
        ws = db.scalars(select(Workspace)).one()
        assert ws.name == "Demonstração de Lara" and ws.last_access_at is not None
        assert db.scalars(select(WorkspaceMember)).one().role == "dono"
        assert db.scalar(select(func.count()).select_from(EmailOutbox)) == 0


def test_google_entrar_sem_conta_continua_recusado(c: TestClient, falso: GoogleFalso, owner_engine: Engine) -> None:
    q = _iniciar(c)
    _google(falso, q, "mara@exemplo.test")
    assert _voltar(c, q).headers["location"] == "/entrar?erro=google_sem_conta"
    with Session(owner_engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 0


def test_google_criar_conta_com_conta_existente_so_entra(c: TestClient, falso: GoogleFalso,
                                                         app_engine: Engine, owner_engine: Engine) -> None:
    with Session(app_engine) as db:
        p: Pessoa = criar_pessoa(db)
        vincular(db, criar_espaco(db), p.user_id, "analista")
        db.commit()
    q = _iniciar(c, criar_conta="true", termos=TERMOS)
    _google(falso, q, p.email)
    assert _voltar(c, q).headers["location"] == "/app/visao-geral"
    with Session(owner_engine) as db:
        assert db.scalar(select(func.count()).select_from(Workspace)) == 1  # nenhuma demo nova
        assert db.get(User, p.user_id).google_sub == "2222"


def test_google_criar_conta_com_termos_velhos(c: TestClient) -> None:
    r = c.get("/api/v1/sessao/google/inicio", params={"criar_conta": "true", "termos": "velho"},
              follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/criar-conta?erro=termos_desatualizados"
