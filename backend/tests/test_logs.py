"""Logs técnicos em JSON com request_id (S-5). PostgreSQL agro_mro_test; dados fictícios."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import ConfigError, load_settings
from app.core.logs import FormatadorJson
from app.main import create_app
from tests.sessao_teste import CABECALHO_CSRF, COOKIE, cliente_logado, criar_espaco, criar_pessoa, vincular


class Captura(logging.Handler):
    """Guarda as linhas JSON formatadas (o que iria para o log de produção)."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.setFormatter(FormatadorJson())
        self.linhas: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        # Só os loggers da aplicação: o httpx do TestClient loga a URL do lado do cliente.
        if record.name.split(".")[0] in ("agro", "agro_mro"):
            self.linhas.append(self.format(record))

    def registros(self, logger: str | None = None) -> list[dict]:
        dados = [json.loads(linha) for linha in self.linhas]
        return [d for d in dados if logger is None or d["logger"] == logger]


@pytest.fixture
def captura() -> Iterator[Captura]:
    raiz = logging.getLogger()
    nivel = raiz.level
    c = Captura()
    raiz.addHandler(c)
    raiz.setLevel(logging.DEBUG)
    yield c
    raiz.removeHandler(c)
    raiz.setLevel(nivel)


def test_toda_resposta_tem_x_request_id(client: TestClient) -> None:
    respostas = [
        client.get("/api/v1/saude"),
        client.get("/api/v1/me"),  # 401
        client.post("/api/v1/sessao", json={}),  # 403 csrf (sem X-Requested-With)
        client.get("/api/v1/nao-existe"),  # 404
    ]
    assert [r.status_code for r in respostas] == [200, 401, 403, 404]
    ids = [r.headers["x-request-id"] for r in respostas]
    assert all(len(i) == 32 for i in ids) and len(set(ids)) == 4


@pytest.mark.parametrize(("enviado", "devolvido_igual"), [
    ("monitor-12345678", True),
    ("abcDEF12-3456-7890-abcd-ef1234567890", True),
    ("curto", False),
    ("com espaco 12345678", False),
    ("x" * 200, False),
    ("id;injetado=1", False),
])
def test_x_request_id_de_entrada(client: TestClient, enviado: str, devolvido_igual: bool) -> None:
    r = client.get("/api/v1/saude", headers={"X-Request-Id": enviado})
    assert (r.headers["x-request-id"] == enviado) is devolvido_igual
    if not devolvido_igual:
        assert len(r.headers["x-request-id"]) == 32


def test_linha_de_acesso_com_rota_em_forma_de_template(app_engine: Engine, captura: Captura) -> None:
    acesso = cliente_logado(create_app(), app_engine)
    with acesso.cliente as c:
        r = c.get("/api/v1/materials/424242/sheet?segredo=valor")
        c.get("/api/v1/rota-que-nao-existe/99")
    linhas = captura.registros("agro_mro.acesso")
    ficha = next(d for d in linhas if d["status"] == r.status_code and d["metodo"] == "GET"
                 and "sheet" in d["rota"])
    assert ficha["rota"] == "/api/v1/materials/{material_id}/sheet"
    assert ficha["request_id"] == r.headers["x-request-id"]
    assert ficha["user_id"] == acesso.pessoa.user_id and ficha["workspace_id"] == acesso.workspace_id
    assert isinstance(ficha["duracao_ms"], float)
    sem_rota = [d for d in linhas if d["status"] == 404 and d["rota"] == "(sem rota)"]
    assert sem_rota
    texto = "\n".join(captura.linhas)
    assert "424242" not in texto and "segredo" not in texto and "valor" not in texto and "/99" not in texto


def test_login_certo_e_errado_nao_vazam_senha_cookie_nem_email(
    client: TestClient, app_engine: Engine, captura: Captura
) -> None:
    with Session(app_engine) as db:
        p = criar_pessoa(db)
        vincular(db, criar_espaco(db), p.user_id)
        db.commit()
    errado = client.post("/api/v1/sessao", json={"email": p.email, "senha": "errada-" + p.senha},
                         headers=CABECALHO_CSRF)
    certo = client.post("/api/v1/sessao", json={"email": p.email, "senha": p.senha}, headers=CABECALHO_CSRF)
    assert (errado.status_code, certo.status_code) == (401, 200)
    client.get("/api/v1/me")
    cookie = client.cookies.get(COOKIE)
    texto = "\n".join(captura.linhas)
    assert captura.registros("agro.auth") and captura.registros("agro_mro.acesso")
    for proibido in (p.senha, cookie, p.email, p.email.split("@")[0], f"{COOKIE}="):
        assert proibido not in texto
    login_ok = next(d for d in captura.registros("agro.auth") if d["msg"].startswith("login ok"))
    assert login_ok["user_id"] == p.user_id


def test_extra_fora_da_lista_nao_aparece(captura: Captura) -> None:
    logging.getLogger("agro_mro.teste").info(
        "registro", extra={"user_id": 7, "senha": "nao-pode", "email": "a@exemplo.test", "ip": "1.2.3.4"}
    )
    (linha,) = captura.registros("agro_mro.teste")
    assert linha["user_id"] == 7
    assert set(linha) == {"ts", "nivel", "logger", "msg", "request_id", "user_id"}
    assert "nao-pode" not in captura.linhas[0] and "exemplo.test" not in captura.linhas[0]


def test_erro_nao_tratado_vira_500_com_request_id_e_traceback_so_no_log(captura: Captura) -> None:
    app = create_app()

    def quebra() -> None:
        raise RuntimeError("detalhe interno que não pode sair")

    app.add_api_route("/api/v1/teste-erro-forcado", quebra, methods=["GET"])
    with TestClient(app) as c:
        r = c.get("/api/v1/teste-erro-forcado", headers={"X-Request-Id": "suporte-abc12345"})
    assert r.status_code == 500
    assert r.headers["x-request-id"] == "suporte-abc12345"
    assert r.json() == {"detail": {
        "code": "erro_interno",
        "message": "Algo deu errado do nosso lado. Se continuar, envie este código ao suporte.",
        "request_id": "suporte-abc12345",
    }}
    assert "detalhe interno" not in r.text and "Traceback" not in r.text
    erro = next(d for d in captura.registros("agro_mro.erro"))
    assert erro["request_id"] == "suporte-abc12345" and erro["erro_tipo"] == "RuntimeError"
    assert "Traceback" in erro["traceback"] and "detalhe interno" in erro["traceback"]
    acesso = next(d for d in captura.registros("agro_mro.acesso") if d["request_id"] == "suporte-abc12345")
    assert acesso["status"] == 500 and acesso["rota"] == "/api/v1/teste-erro-forcado"


@pytest.mark.parametrize(("variavel", "valor"), [("LOG_FORMATO", "xml"), ("LOG_NIVEL", "barulhento")])
def test_valor_invalido_de_log_e_config_error(monkeypatch: pytest.MonkeyPatch, variavel: str, valor: str) -> None:
    monkeypatch.setenv(variavel, valor)
    with pytest.raises(ConfigError, match=variavel):
        load_settings()


def test_padroes_texto_e_info(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOG_FORMATO", raising=False)
    monkeypatch.delenv("LOG_NIVEL", raising=False)
    s = load_settings()
    assert (s.LOG_FORMATO, s.LOG_NIVEL) == ("texto", "INFO")
