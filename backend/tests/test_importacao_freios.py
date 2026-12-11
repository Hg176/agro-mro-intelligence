"""Freios contra abuso na importação: limite de frequência por usuário, trabalho pesado um de
cada vez, teto de correções e aviso de recusas em série. Planilhas SINTÉTICAS."""

from __future__ import annotations

import logging
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.limites import JanelaDeslizante
from app.services import importacao as servico
from tests.importacao.planilhas import csv_bytes
from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_importacao_api import URL, enviar, md_linhas, previa


@pytest.fixture
def ws(app_engine: Engine) -> int:
    with Session(app_engine) as db:
        wid = criar_espaco(db, "Espaço A")
        db.commit()
    return wid


@pytest.fixture(autouse=True)
def _cache_limpo() -> None:
    servico.CACHE.limpar()


# --- janela deslizante ----------------------------------------------------------------------------

def test_janela_deslizante_libera_depois_do_prazo() -> None:
    agora = [100.0]
    janela = JanelaDeslizante(2, 60, relogio=lambda: agora[0])
    assert janela.tentar("u") is None
    assert janela.tentar("u") is None
    assert janela.tentar("u") == 60
    assert janela.tentar("outro") is None  # cada chave conta sozinha
    agora[0] += 30
    assert janela.tentar("u") == 30
    agora[0] += 31
    assert janela.tentar("u") is None


# --- limite de envios -----------------------------------------------------------------------------

def test_decimo_primeiro_envio_no_minuto_e_429_sem_ler_o_arquivo(
        client: TestClient, ws: int, monkeypatch: pytest.MonkeyPatch) -> None:
    conteudo = csv_bytes(md_linhas(1))
    for _ in range(10):
        assert enviar(client, ws, conteudo).status_code == 201
    lidos: list[bool] = []
    monkeypatch.setattr(servico, "receber", lambda *a, **k: lidos.append(True))
    r = enviar(client, ws, conteudo)
    assert r.status_code == 429, r.text
    assert r.json()["detail"]["code"] == "muitas_tentativas"
    assert "retry_after" not in r.json()["detail"]
    assert 1 <= int(r.headers["Retry-After"]) <= 60
    assert lidos == []


def test_limite_de_envios_e_por_usuario(client: TestClient, ws: int) -> None:
    conteudo = csv_bytes(md_linhas(1))
    for _ in range(10):
        assert enviar(client, ws, conteudo).status_code == 201
    assert enviar(client, ws, conteudo).status_code == 429
    assert enviar(client, ws, conteudo, papel="analista").status_code == 201  # outro usuário


def test_limite_de_previas_por_minuto(client: TestClient, ws: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(servico, "OPERACOES_POR_MINUTO", JanelaDeslizante(2, 60))
    aid = enviar(client, ws, csv_bytes(md_linhas(1))).json()["arquivo_id"]
    assert previa(client, ws, aid).status_code == 200
    assert previa(client, ws, aid).status_code == 200
    r = previa(client, ws, aid)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "muitas_tentativas"


# --- trabalho pesado um de cada vez ---------------------------------------------------------------

def test_trabalho_pesado_ocupado_responde_429(client: TestClient, ws: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(servico, "ESPERA_PESADO_SEGUNDOS", 0.1)
    conteudo = csv_bytes(md_linhas(1))
    with servico.trabalho_pesado():  # outra leitura em andamento
        r = enviar(client, ws, conteudo)
    assert r.status_code == 429, r.text
    assert r.json()["detail"]["code"] == "importacao_ocupada"
    assert r.headers["Retry-After"] == "60"
    assert enviar(client, ws, conteudo).status_code == 201  # liberou


def test_trabalho_pesado_espera_a_vez() -> None:
    ordem: list[str] = []
    dentro = threading.Event()

    def primeiro() -> None:
        with servico.trabalho_pesado():
            dentro.set()
            ordem.append("primeiro começou")
            threading.Event().wait(0.2)
            ordem.append("primeiro terminou")

    t = threading.Thread(target=primeiro)
    t.start()
    dentro.wait(2)
    with servico.trabalho_pesado():
        ordem.append("segundo")
    t.join()
    assert ordem == ["primeiro começou", "primeiro terminou", "segundo"]


def test_trabalho_pesado_libera_mesmo_com_erro() -> None:
    with pytest.raises(RuntimeError), servico.trabalho_pesado():
        raise RuntimeError("falhou no meio")
    with servico.trabalho_pesado():
        pass


# --- teto de correções ----------------------------------------------------------------------------

def test_teto_de_correcoes_por_arquivo(client: TestClient, ws: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(servico, "LIMITE_CORRECOES", 2)
    aid = enviar(client, ws, csv_bytes(md_linhas(3))).json()["arquivo_id"]
    assert previa(client, ws, aid).status_code == 200
    put = lambda linha, valor: client.put(  # noqa: E731
        f"{URL}/arquivos/{aid}/correcoes", headers=cabecalhos(ws), json={"linha": linha, "campo": "code", "valor": valor})
    assert put(2, "000901").status_code == 200
    assert put(3, "000902").status_code == 200
    assert put(3, "000903").status_code == 200  # refazer uma correção existente não conta
    r = put(4, "000904")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "correcoes_demais"


# --- recusas em série -----------------------------------------------------------------------------

def test_recusas_em_serie_viram_aviso_sem_conteudo(
        client: TestClient, ws: int, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="agro_mro.importacao"):
        for _ in range(servico.RECUSAS_ALERTA):
            r = enviar(client, ws, b"SEGREDO-NO-ARQUIVO", nome="x.exe")
            assert r.status_code == 422
    avisos = [r for r in caplog.records if r.levelno == logging.WARNING and "série" in r.getMessage()]
    assert len(avisos) == 1
    assert avisos[0].quantidade == servico.RECUSAS_ALERTA
    assert avisos[0].estado == "arquivo_recusado"
    assert "SEGREDO" not in caplog.text and "x.exe" not in caplog.text
