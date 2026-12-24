"""Suporte (/api/v1/suporte, app.services.suporte e comandos da equipe) no PostgreSQL.

Abrir, conversar e resolver, avisos (sino e fila de e-mail), limites, acesso cruzado (chamado de
outra pessoa ou de outro espaço = 404) e quem está bloqueado ou só leitura consegue pedir ajuda."""

from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app import cli
from app.api.deps import relogio
from app.core.config import ConfigError, load_settings
from app.correio.modelos import montar
from app.main import create_app
from app.models import EmailOutbox, Notification, SupportMessage, SupportTicket
from app.services import suporte
from tests.sessao_teste import cliente_logado

URL = "/api/v1/suporte"
AGORA = datetime(2026, 12, 24, 16, 0, tzinfo=UTC)
NOVO = {"assunto": "importacao", "titulo": "Planilha recusada", "mensagem": "A coluna Local\r\nsumiu."}
EQUIPE = "equipe@exemplo.test"


@pytest.fixture(autouse=True)
def _limites_zerados() -> None:
    suporte.ABERTURAS_POR_HORA.limpar()
    suporte.MENSAGENS_POR_HORA.limpar()


@pytest.fixture
def com_email(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMAIL_ATIVO", "true")
    monkeypatch.setenv("SUPORTE_EMAIL", EQUIPE)


def _app() -> FastAPI:
    app = create_app()
    app.dependency_overrides[relogio] = lambda: AGORA
    return app


def _abrir(c: TestClient, **mudou: str) -> dict:
    r = c.post(f"{URL}/chamados", json={**NOVO, **mudou})
    assert r.status_code == 201, r.text
    return r.json()


def _emails(engine: Engine) -> list[EmailOutbox]:
    with Session(engine) as db:
        return list(db.scalars(select(EmailOutbox).order_by(EmailOutbox.id)))


def _rodar(engine: Engine, *args: str, entrada: str = "") -> tuple[int, str]:
    saida = io.StringIO()
    return cli.main(list(args), entrada=io.StringIO(entrada), saida=saida, motor=engine), saida.getvalue()


def test_abrir_responder_continuar_e_resolver(app_engine: Engine, com_email: None) -> None:
    acesso = cliente_logado(_app(), app_engine)
    with acesso.cliente as c:
        assert c.get(URL).json()["chamados"] == []
        chamado = _abrir(c)
        assert chamado["estado"] == "aberto" and chamado["assunto_rotulo"] == "Importação de dados"
        assert [(m["autor"], m["texto"]) for m in chamado["mensagens"]] == [("cliente", "A coluna Local\nsumiu.")]
        url = f"{URL}/chamados/{chamado['id']}"

        codigo, texto = _rodar(app_engine, "responder-chamado", "--id", str(chamado["id"]), "--texto-stdin",
                               entrada="Oi!\nReenvie a planilha.\n")
        assert codigo == 0 and "sino e e-mail" in texto
        painel = c.get(URL).json()
        assert (painel["abertos"], painel["respondidos"]) == (0, 1)
        lido = c.get(url).json()
        assert lido["estado"] == "respondido" and lido["mensagens"][1]["autor"] == "equipe"
        aviso = c.get("/api/v1/notificacoes").json()["itens"][0]
        assert aviso["tipo"] == "suporte" and aviso["link"] == f"/app/suporte?chamado={chamado['id']}"

        assert c.post(f"{url}/mensagens", json={"mensagem": "Deu certo"}).json()["estado"] == "aberto"
        assert c.post(f"{url}/resolvido").json()["estado"] == "resolvido"
        # Escrever de novo reabre.
        assert c.post(f"{url}/mensagens", json={"mensagem": "Voltou"}).json()["estado"] == "aberto"
        assert [x["id"] for x in c.get(URL).json()["chamados"]] == [chamado["id"]]

    emails = _emails(app_engine)
    assert [e.kind for e in emails] == ["suporte_equipe", "suporte_resposta", "suporte_equipe", "suporte_equipe"]
    assert emails[0].to_email == EQUIPE and emails[1].to_email == acesso.pessoa.email
    # O aviso da equipe não leva o texto, o título nem quem escreveu.
    assert emails[0].payload == {"nome": "equipe", "chamado": chamado["id"], "assunto": "Importação de dados",
                                 "novo": True}


def test_sem_email_ligado_o_chamado_e_gravado_do_mesmo_jeito(app_engine: Engine) -> None:
    acesso = cliente_logado(_app(), app_engine)
    with acesso.cliente as c:
        chamado = _abrir(c)
    codigo, texto = _rodar(app_engine, "responder-chamado", "--id", str(chamado["id"]), "--texto", "Oi")
    assert codigo == 0 and "e-mail desligado" in texto
    assert _emails(app_engine) == []
    with Session(app_engine) as db:
        assert db.scalar(select(func.count()).select_from(Notification)) == 1


def test_acesso_cruzado_responde_404(app_engine: Engine) -> None:
    app = _app()
    dono = cliente_logado(app, app_engine)
    colega = cliente_logado(app, app_engine, workspace_id=dono.workspace_id, papel="analista")
    outro = cliente_logado(app, app_engine)
    with dono.cliente as c:
        chamado = _abrir(c)
        url = f"{URL}/chamados/{chamado['id']}"
        for intruso in (colega.cliente, outro.cliente):
            assert intruso.get(URL).json()["chamados"] == []
            assert intruso.get(url).status_code == 404
            assert intruso.post(f"{url}/mensagens", json={"mensagem": "x"}).status_code == 404
            assert intruso.post(f"{url}/resolvido").status_code == 404
        lido = c.get(url).json()
    assert lido["estado"] == "aberto" and len(lido["mensagens"]) == 1


@pytest.mark.parametrize(("papel", "plano"), [("dono", "bloqueado"), ("dono", "somente_leitura"),
                                              ("dono", "demonstracao"), ("leitura", "ativo")])
def test_qualquer_plano_e_papel_pede_ajuda(app_engine: Engine, papel: str, plano: str) -> None:
    acesso = cliente_logado(_app(), app_engine, papel=papel, plano=plano)
    with acesso.cliente as c:
        assert c.get(URL).status_code == 200
        _abrir(c)


def test_entrada_invalida_nao_grava(app_engine: Engine) -> None:
    acesso = cliente_logado(_app(), app_engine)
    with acesso.cliente as c:
        for mudou in ({"titulo": "  "}, {"mensagem": "\n"}, {"assunto": "xpto"}, {"titulo": "t" * 121},
                      {"mensagem": "m" * 4001}, {"extra": "x"}):
            assert c.post(f"{URL}/chamados", json={**NOVO, **mudou}).status_code == 422, mudou
        assert c.get(f"{URL}/chamados/99999999999").status_code == 422
    with Session(app_engine) as db:
        assert db.scalar(select(func.count()).select_from(SupportTicket)) == 0


def test_limite_por_hora_e_por_conversa(app_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    acesso = cliente_logado(_app(), app_engine)
    with acesso.cliente as c:
        for _ in range(5):
            chamado = _abrir(c)
        r = c.post(f"{URL}/chamados", json=NOVO)
        assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
        assert "Espere 60 min" in r.json()["detail"]["message"]
        monkeypatch.setattr(suporte, "MAX_MENSAGENS", 1)
        r = c.post(f"{URL}/chamados/{chamado['id']}/mensagens", json={"mensagem": "mais"})
        assert r.status_code == 422 and "chamado novo" in r.json()["detail"]["message"]


def test_comandos_da_equipe(app_engine: Engine) -> None:
    assert _rodar(app_engine, "listar-chamados") == (0, "Nenhum chamado esperando resposta.\n")
    acesso = cliente_logado(_app(), app_engine)
    with acesso.cliente as c:
        chamado = _abrir(c, titulo="Oi \x1b[31m", mensagem="linha 1\nlinha \x1b[2J2")
    numero = str(chamado["id"])
    _, lista = _rodar(app_engine, "listar-chamados")
    assert lista.startswith(f"{numero}  ") and "\x1b" not in lista
    _, conversa = _rodar(app_engine, "ver-chamado", "--id", numero)
    assert "linha 1\nlinha ?[2J2" in conversa and acesso.pessoa.email in conversa
    assert _rodar(app_engine, "responder-chamado", "--id", numero, "--texto", " ")[0] == 1
    assert _rodar(app_engine, "responder-chamado", "--id", "999", "--texto", "x")[0] == 1
    assert _rodar(app_engine, "ver-chamado", "--id", "999")[0] == 1
    assert _rodar(app_engine, "resolver-chamado", "--id", numero)[0] == 0
    assert _rodar(app_engine, "listar-chamados")[1] == "Nenhum chamado esperando resposta.\n"
    assert "resolvido" in _rodar(app_engine, "listar-chamados", "--todos")[1]
    with Session(app_engine) as db:
        assert db.scalar(select(func.count()).select_from(SupportMessage)) == 1


def test_email_da_resposta_escapa_o_html() -> None:
    c = montar("suporte_resposta", {"nome": "Ana", "chamado": 7, "titulo": "<b>T</b>", "texto": "a\n<script>x"},
               url_publica="https://app.exemplo.test", fuso="America/Cuiaba")
    assert "a<br>&lt;script&gt;x" in c.html and "<b>T" not in c.html
    assert "https://app.exemplo.test/app/suporte?chamado=7" in c.texto


def test_configuracao_do_email_da_equipe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPORTE_EMAIL", EQUIPE)
    assert load_settings().email_da_equipe() is None  # EMAIL_ATIVO desligado
    monkeypatch.setenv("SUPORTE_EMAIL", "Equipe <a@b.test>, c@d.test")
    with pytest.raises(ConfigError):
        load_settings()
