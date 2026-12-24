"""Sentry (app/core/monitoramento.py e app/api/monitoramento.py).

Confere: desligado sem DSN; o que vai num erro (request_id, user_id/workspace_id em número,
traceback) e o que NUNCA vai (cookie, corpo, query string, cabeçalhos fora da lista, valores das
variáveis, e-mail); o repasse do navegador só para o projeto configurado, com CSRF, teto de
tamanho e limite por minuto.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator

import pytest
import sentry_sdk
from fastapi import Request
from fastapi.testclient import TestClient
from sentry_sdk.transport import Transport

from app.api import monitoramento as api_monitoramento
from app.core.config import ConfigError, load_settings
from app.core.monitoramento import MENSAGEM_OMITIDA, iniciar_sentry, limpar_evento, limpar_span
from app import main as app_main
from app.main import create_app

DSN = "https://0123456789abcdef0123456789abcdef@o1.ingest.de.sentry.io/4500000000000001"
DSN_FRONT = "https://fedcba9876543210fedcba9876543210@o1.ingest.de.sentry.io/4500000000000002"
CSRF = {"X-Requested-With": "agro-mro"}
SEGREDO = "fulano@exemplo.test"


class Capturador(Transport):
    def __init__(self) -> None:
        super().__init__({"dsn": DSN})
        self.envelopes: list = []

    def capture_envelope(self, envelope) -> None:  # type: ignore[no-untyped-def]
        self.envelopes.append(envelope)

    def eventos(self) -> list[dict]:
        return [item.payload.json for env in self.envelopes for item in env.items
                if item.headers.get("type") == "event"]


@pytest.fixture
def desligar_no_fim(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    yield
    sentry_sdk.get_client().close()
    # init(dsn=None) leria SENTRY_DSN do ambiente (ainda com o valor do teste) e ligaria de novo.
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    sentry_sdk.init(dsn=None)
    sentry_sdk.get_isolation_scope().clear()
    sentry_sdk.get_global_scope().clear()


@pytest.fixture
def com_sentry(monkeypatch: pytest.MonkeyPatch, desligar_no_fim: None) -> Iterator[tuple[TestClient, Capturador]]:
    monkeypatch.setenv("SENTRY_DSN", DSN)
    monkeypatch.setenv("SENTRY_AMOSTRA_DESEMPENHO", "0")
    settings = load_settings()
    chamadas: list[str] = []
    monkeypatch.setattr(app_main, "iniciar_sentry", lambda _s, servico: chamadas.append(servico))
    app = create_app(settings)
    assert chamadas == ["api"]  # a API liga o Sentry ao subir; aqui com o transporte de teste:
    capturador = Capturador()
    assert iniciar_sentry(settings, "api", transporte=capturador)

    def explode(request: Request) -> None:
        email_do_cliente = SEGREDO  # noqa: F841 (valor de variável local: não pode sair)
        raise RuntimeError(f"Key (email)=({SEGREDO}) already exists")

    app.add_api_route("/api/v1/teste-erro", explode, methods=["POST"])
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c, capturador


def test_sem_dsn_fica_desligado(desligar_no_fim: None) -> None:
    settings = load_settings()
    assert settings.SENTRY_DSN is None and not settings.sentry_front_ativo()
    assert iniciar_sentry(settings, "api") is False
    assert not sentry_sdk.get_client().is_active()


@pytest.mark.parametrize("variavel", ["SENTRY_DSN", "SENTRY_DSN_FRONT"])
def test_dsn_invalido_nao_sobe_e_nao_mostra_o_valor(monkeypatch: pytest.MonkeyPatch, variavel: str) -> None:
    monkeypatch.setenv(variavel, "http://chave-errada@sentry.io/abc")
    with pytest.raises(ConfigError) as erro:
        load_settings()
    assert variavel in str(erro.value) and "chave-errada" not in str(erro.value)


def test_dsn_vazio_vale_desligado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENTRY_DSN", "")
    monkeypatch.setenv("SENTRY_DSN_FRONT", "  ")
    settings = load_settings()
    assert settings.SENTRY_DSN is None and settings.SENTRY_DSN_FRONT is None


def test_erro_nao_tratado_vai_uma_vez_e_sem_dado_do_cliente(com_sentry: tuple[TestClient, Capturador]) -> None:
    client, capturador = com_sentry
    resposta = client.post(f"/api/v1/teste-erro?busca={SEGREDO}", json={"email": SEGREDO},
                           headers={**CSRF, "Cookie": f"agro_sessao=token-{SEGREDO}",
                                    "User-Agent": "Navegador/1.0", "X-Forwarded-For": "203.0.113.9"})
    assert resposta.status_code == 500
    rid = resposta.json()["detail"]["request_id"]
    sentry_sdk.flush()
    eventos = capturador.eventos()
    assert len(eventos) == 1, [e.get("logger") for e in eventos]
    evento = eventos[0]
    assert evento["tags"]["request_id"] == rid
    assert evento["tags"]["servico"] == "api"
    assert evento["environment"] == "test"
    assert evento["server_name"] == "api"
    tipos = [v["type"] for v in evento["exception"]["values"]]
    assert "RuntimeError" in tipos
    assert all(v.get("value") in (None, "", MENSAGEM_OMITIDA) for v in evento["exception"]["values"])
    texto = json.dumps(evento)
    for proibido in (SEGREDO, "busca=", "agro_sessao", "203.0.113.9", "Navegador/1.0"):
        assert proibido not in texto, proibido
    pedido = evento.get("request", {})
    assert "cookies" not in pedido and "data" not in pedido and "query_string" not in pedido
    assert set(k.lower() for k in pedido.get("headers", {})) <= {"content-type", "content-length", "accept",
                                                                   "x-request-id"}


def test_erro_logado_em_worker_vira_evento(com_sentry: tuple[TestClient, Capturador]) -> None:
    _, capturador = com_sentry
    try:
        raise ValueError(f"célula inválida: {SEGREDO}")
    except ValueError as exc:
        logging.getLogger("agro_mro.calculo").error("cálculo da visão geral falhou (desistiu)",
                                                    extra={"workspace_id": 7, "email": SEGREDO}, exc_info=exc)
    logging.getLogger("agro_mro.calculo").warning("aviso comum não vira evento")
    sentry_sdk.flush()
    eventos = capturador.eventos()
    assert len(eventos) == 1
    assert SEGREDO not in json.dumps(eventos[0])
    assert eventos[0]["extra"].get("workspace_id") == 7


def test_limpar_evento_segunda_barreira() -> None:
    evento = {
        "request": {"method": "GET", "url": "https://agromro.com.br/api/v1/busca?q=fulano",
                    "query_string": "q=fulano", "cookies": {"agro_sessao": "x"}, "data": {"senha": "x"},
                    "env": {"REMOTE_ADDR": "203.0.113.9"},
                    "headers": {"Cookie": "x", "User-Agent": "y", "Content-Type": "application/json"}},
        "user": {"id": "5", "email": SEGREDO, "ip_address": "203.0.113.9"},
        "extra": {"workspace_id": 1, "email": SEGREDO},
        "breadcrumbs": {"values": [{"category": "httplib", "data": {"url": "https://x.test/a?token=1",
                                                                     "http.query": "token=1"}},
                                   {"message": "GET https://x.test/b?token=2 200"}]},
        "exception": {"values": [{"stacktrace": {"frames": [{"function": "f", "vars": {"s": SEGREDO}}]}}]},
    }
    limpo = limpar_evento(evento)
    texto = json.dumps(limpo)
    for proibido in (SEGREDO, "fulano", "203.0.113.9", "token=", "agro_sessao", "senha", "User-Agent"):
        assert proibido not in texto, proibido
    assert limpo["request"] == {"method": "GET", "url": "https://agromro.com.br/api/v1/busca",
                                "headers": {"Content-Type": "application/json"}}
    assert limpo["user"] == {"id": "5"}


def test_limpar_span_tira_query_e_ip() -> None:
    span = {"name": "GET /api/v1/busca", "attributes": {"url.full": "https://a.test/b?q=fulano", "url.query": "q=x",
                                                         "client.address": "203.0.113.9", "http.route": "/b"}}
    assert limpar_span(span)["attributes"] == {"url.full": "https://a.test/b", "http.route": "/b"}


# --- repasse do navegador --------------------------------------------------------------


@pytest.fixture
def com_front(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, list]]:
    monkeypatch.setenv("SENTRY_DSN_FRONT", DSN_FRONT)
    enviados: list = []
    monkeypatch.setattr(api_monitoramento, "enviar_ao_sentry", lambda url, corpo: enviados.append((url, corpo)))
    api_monitoramento._janela.limpar()
    with TestClient(create_app()) as c:
        yield c, enviados
    api_monitoramento._janela.limpar()


def _envelope(dsn: str = DSN_FRONT, tamanho: int = 10) -> bytes:
    return (json.dumps({"dsn": dsn, "sent_at": "2026-12-24T00:00:00Z"}) + "\n" + '{"type":"event"}\n'
            + json.dumps({"message": "x" * tamanho})).encode()


def test_config_desligada_sem_dsn_do_front(client: TestClient) -> None:
    assert client.get("/api/v1/monitoramento/config").json() == {"sentry": None}
    assert client.post("/api/v1/monitoramento/sentry", content=_envelope(), headers=CSRF).status_code == 404


def test_config_ligada_mostra_so_o_dsn_publico(com_front: tuple[TestClient, list]) -> None:
    client, _ = com_front
    corpo = client.get("/api/v1/monitoramento/config").json()
    assert corpo["sentry"]["dsn"] == DSN_FRONT and corpo["sentry"]["ambiente"] == "test"
    assert 0 <= corpo["sentry"]["amostra"] <= 1


def test_repasse_vai_ao_projeto_do_front(com_front: tuple[TestClient, list]) -> None:
    client, enviados = com_front
    resposta = client.post("/api/v1/monitoramento/sentry", content=_envelope(), headers=CSRF)
    assert resposta.status_code == 202
    assert enviados == [("https://o1.ingest.de.sentry.io/api/4500000000000002/envelope/", _envelope())]


def test_repasse_recusa_outro_projeto_csrf_tamanho_e_excesso(com_front: tuple[TestClient, list]) -> None:
    client, enviados = com_front
    url = "/api/v1/monitoramento/sentry"
    assert client.post(url, content=_envelope(dsn=DSN), headers=CSRF).status_code == 400
    assert client.post(url, content=b"nao e json\n{}", headers=CSRF).status_code == 400
    assert client.post(url, content=_envelope()).status_code == 403
    grande = _envelope(tamanho=api_monitoramento.TAMANHO_MAXIMO)
    assert client.post(url, content=grande, headers=CSRF).status_code == 413
    assert enviados == []
    codigos = [client.post(url, content=_envelope(), headers=CSRF).status_code
               for _ in range(api_monitoramento.LIMITE_POR_MINUTO + 1)]
    assert codigos[-1] == 429 and codigos.count(202) == api_monitoramento.LIMITE_POR_MINUTO - 3


def test_falha_no_sentry_nao_vira_erro(monkeypatch: pytest.MonkeyPatch, com_front: tuple[TestClient, list]) -> None:
    client, _ = com_front

    def cai(url: str, corpo: bytes) -> None:
        raise TimeoutError()

    monkeypatch.setattr(api_monitoramento, "enviar_ao_sentry", cai)
    assert client.post("/api/v1/monitoramento/sentry", content=_envelope(), headers=CSRF).status_code == 202
