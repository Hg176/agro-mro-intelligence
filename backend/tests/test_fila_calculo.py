"""Fila de recálculo da Visão geral (app/services/fila_calculo.py + app/calculo/worker.py).

Massa: tests.test_visao_geral.semear (sintética). Modo fila ligado por CALCULO_NA_FILA=true.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.calculo.worker import Worker
from app.core.config import CalculoWorkerSettings, ConfigError, load_calculo_worker_settings
from app.db.base import make_sessionmaker
from app.main import create_app
from app.models import CalculoFila
from app.services import fila_calculo, visao_geral
from app.services.autenticacao import agora_utc
from tests.sessao_teste import cabecalhos, criar_espaco
from tests.test_visao_geral import semear
from tests.test_visao_geral_api import URL


@pytest.fixture
def na_fila(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("CALCULO_NA_FILA", "true")
    with TestClient(create_app()) as c:
        yield c


def _worker(engine: Engine, **kw) -> Worker:
    return Worker(CalculoWorkerSettings(), make_sessionmaker(engine), **kw)  # type: ignore[call-arg]


def _linha(engine: Engine, ws: int) -> CalculoFila | None:
    with Session(engine) as db:
        linha = db.scalar(select(CalculoFila).where(CalculoFila.workspace_id == ws))
        if linha is not None:
            db.expunge(linha)
        return linha


def _versao(engine: Engine, ws: int) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT data_version FROM workspaces WHERE id = :w"), {"w": ws}).scalar_one()


def _nova_versao(engine: Engine, ws: int) -> None:
    with engine.begin() as conn:
        conn.execute(text("UPDATE workspaces SET data_version = data_version + 1 WHERE id = :w"), {"w": ws})


def _pedir(engine: Engine, ws: int, agora=None) -> None:
    with Session(engine) as db:
        fila_calculo.enfileirar(db, ws, _versao(engine, ws), agora=agora or agora_utc())
        db.commit()


# --- API no modo fila -----------------------------------------------------------------------

def test_get_so_pede_e_o_servico_calcula(na_fila: TestClient, app_engine: Engine,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    ws, _ = semear(app_engine)
    # A API não calcula nada no modo fila (nem em segundo plano).
    monkeypatch.setattr(visao_geral, "pre_calcular", lambda *a: pytest.fail("a API calculou"))
    r = na_fila.get(URL, headers=cabecalhos(ws))
    assert r.status_code == 202 and r.json()["estado"] == "calculando"
    assert r.json()["message"].startswith("Calculando a sua visão geral")
    linha = _linha(app_engine, ws)
    assert linha is not None and linha.status == "pendente" and linha.data_version == _versao(app_engine, ws)
    # Pedir de novo não duplica.
    assert na_fila.get(URL, headers=cabecalhos(ws)).status_code == 202
    with Session(app_engine) as db:
        assert db.scalar(select(func.count()).select_from(CalculoFila)) == 1

    assert _worker(app_engine).uma_rodada() is True
    linha = _linha(app_engine, ws)
    assert linha.status == "pronto" and linha.attempts == 1 and linha.duration_ms is not None
    r = na_fila.get(URL, headers=cabecalhos(ws))
    assert r.status_code == 200 and r.json()["contexto"]["posicoes"] == 5
    assert _worker(app_engine).uma_rodada() is False  # fila vazia


def test_espaco_vazio_responde_na_hora_sem_fila(na_fila: TestClient, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        ws = criar_espaco(db, "Vazio")
        db.commit()
    assert na_fila.get(URL, headers=cabecalhos(ws)).status_code == 200
    assert _linha(app_engine, ws) is None


def test_posicao_na_fila_sem_dado_de_outro_espaco(na_fila: TestClient, app_engine: Engine) -> None:
    a, _ = semear(app_engine)
    b, _ = semear(app_engine)
    agora = agora_utc()
    _pedir(app_engine, a, agora - timedelta(seconds=30))
    r = na_fila.get(URL, headers=cabecalhos(b))
    assert r.status_code == 202
    msg = r.json()["message"]
    # Só a contagem: nada do outro espaço (nome, id, tamanho).
    assert msg == "Sua visão geral está na fila do cálculo, com 1 cálculo na frente. Depois, pode levar alguns segundos."
    corpo = r.json()
    assert (corpo["etapa"], corpo["a_frente"], corpo["decorrido_s"]) == ("fila", 1, None)
    assert corpo["estimativa_s"] >= 1
    # A pede primeiro e é calculado primeiro; B não vê a leitura de A.
    w = _worker(app_engine)
    assert w.uma_rodada() and _linha(app_engine, a).status == "pronto"
    assert _linha(app_engine, b).status == "pendente"
    assert na_fila.get(URL, headers=cabecalhos(b)).json()["message"].startswith("Calculando")
    assert w.uma_rodada() and _linha(app_engine, b).status == "pronto"


def test_aviso_para_a_barra_de_progresso() -> None:
    agora = agora_utc()
    S = fila_calculo.Situacao
    fila = visao_geral.aviso_calculando(15000, S("pendente", 2), agora_=agora)
    assert (fila["etapa"], fila["a_frente"], fila["estimativa_s"], fila["decorrido_s"]) == ("fila", 2, 99, None)
    rodando = visao_geral.aviso_calculando(15000, S("calculando", iniciado_em=agora - timedelta(seconds=40)),
                                           agora_=agora)
    assert (rodando["etapa"], rodando["a_frente"], rodando["decorrido_s"]) == ("calculando", 0, 40)
    assert rodando["message"] == "Calculando a sua visão geral, leva cerca de 2 minutos."
    falhou = visao_geral.aviso_calculando(15000, S("falhou"), agora_=agora)
    assert falhou["etapa"] == "falhou" and falhou["message"] == visao_geral.MENSAGEM_FALHOU
    # Sem fila (PC e testes): calculando, sem tempo decorrido.
    sem_fila = visao_geral.aviso_calculando(10, None, agora_=agora)
    assert (sem_fila["etapa"], sem_fila["estimativa_s"], sem_fila["decorrido_s"]) == ("calculando", 1, None)


def test_calculando_informa_tempo_decorrido(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _calculando(app_engine, ws, timedelta(seconds=30))
    with Session(app_engine) as db:
        sit = fila_calculo.situacao(db, ws)
    assert sit.estado == "calculando" and sit.iniciado_em is not None


def test_carga_e_regra_pedem_na_fila(na_fila: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _nova_versao(app_engine, ws)
    visao_geral.enfileirar_versao_atual(make_sessionmaker(app_engine), ws)
    assert _linha(app_engine, ws).status == "pendente"
    _worker(app_engine).uma_rodada()
    # Já calculada: pedir de novo a mesma versão não faz nada.
    visao_geral.enfileirar_versao_atual(make_sessionmaker(app_engine), ws)
    assert _linha(app_engine, ws).status == "pronto"
    # Versão nova reabre o pedido pronto.
    _nova_versao(app_engine, ws)
    visao_geral.enfileirar_versao_atual(make_sessionmaker(app_engine), ws)
    linha = _linha(app_engine, ws)
    assert linha.status == "pendente" and linha.data_version == _versao(app_engine, ws) and linha.attempts == 0


def test_pendente_guarda_o_lugar_e_atualiza_a_versao(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    antes = agora_utc() - timedelta(minutes=2)
    _pedir(app_engine, ws, antes)
    _nova_versao(app_engine, ws)
    _pedir(app_engine, ws)
    linha = _linha(app_engine, ws)
    assert linha.requested_at == antes and linha.data_version == _versao(app_engine, ws)


# --- falhas -------------------------------------------------------------------------------

def test_falha_tenta_de_novo_e_desiste_na_terceira(na_fila: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _pedir(app_engine, ws)
    relogio = [agora_utc()]

    def explode(*_a):
        raise MemoryError

    w = _worker(app_engine, relogio=lambda: relogio[0], calcular=explode)
    assert w.uma_rodada()
    linha = _linha(app_engine, ws)
    assert linha.status == "pendente" and linha.attempts == 1 and linha.last_error == "MemoryError"
    assert linha.next_attempt_at == relogio[0] + timedelta(minutes=1)
    assert not w.uma_rodada()  # ainda não é a hora
    for minutos in (1, 5):
        relogio[0] += timedelta(minutes=minutos)
        assert w.uma_rodada()
    linha = _linha(app_engine, ws)
    assert linha.status == "falhou" and linha.attempts == 3
    r = na_fila.get(URL, headers=cabecalhos(ws))
    assert r.status_code == 202 and r.json()["message"] == visao_geral.MENSAGEM_FALHOU
    assert _linha(app_engine, ws).status == "falhou"  # o GET não reabre na hora (sem laço)
    # Dados novos reabrem; e passados 30 min também.
    _nova_versao(app_engine, ws)
    _pedir(app_engine, ws)
    assert _linha(app_engine, ws).status == "pendente"


def test_falhou_reabre_depois_de_30_min(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    versao = _versao(app_engine, ws)
    with Session(app_engine) as db:
        db.add(CalculoFila(workspace_id=ws, kind="visao_geral", status="falhou", data_version=versao, attempts=3,
                           requested_at=agora_utc(), next_attempt_at=agora_utc(),
                           finished_at=agora_utc() - timedelta(minutes=31)))
        db.commit()
    _pedir(app_engine, ws)
    linha = _linha(app_engine, ws)
    assert linha.status == "pendente" and linha.attempts == 0


def _calculando(engine: Engine, ws: int, desde: timedelta, tentativas: int = 1) -> None:
    with Session(engine) as db:
        db.add(CalculoFila(workspace_id=ws, kind="visao_geral", status="calculando",
                           data_version=_versao(engine, ws), attempts=tentativas, requested_at=agora_utc(),
                           next_attempt_at=agora_utc(), started_at=agora_utc() - desde))
        db.commit()


def test_servico_que_morreu_no_meio_e_retomado(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _calculando(app_engine, ws, timedelta(minutes=2))
    w = _worker(app_engine)
    w.recuperar()
    linha = _linha(app_engine, ws)
    assert linha.status == "pendente" and linha.last_error == "interrompido"


def test_morreu_na_terceira_vez_desiste(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _calculando(app_engine, ws, timedelta(minutes=2), tentativas=3)
    _worker(app_engine).recuperar()
    assert _linha(app_engine, ws).status == "falhou"


def test_quem_esta_calculando_nao_e_interrompido(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _calculando(app_engine, ws, timedelta(minutes=10))
    recente, _ = semear(app_engine)
    _calculando(app_engine, recente, timedelta(seconds=5))  # acabou de pegar: ainda sem trava
    with app_engine.connect() as outro:  # outro processo segurando a trava do espaço
        outro.execute(text("SELECT pg_advisory_xact_lock(:c, :w)"), {"c": visao_geral.TRAVA_VISAO_GERAL, "w": ws})
        _worker(app_engine).recuperar()
        assert _linha(app_engine, ws).status == "calculando"
        assert _linha(app_engine, recente).status == "calculando"
        outro.rollback()


def test_espaco_apagado_no_meio_nao_quebra(app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    _pedir(app_engine, ws)

    def apaga(fabrica, workspace_id):
        with fabrica() as db:
            db.execute(text("DELETE FROM calculo_fila WHERE workspace_id = :w"), {"w": workspace_id})
            db.commit()

    assert _worker(app_engine, calcular=apaga).uma_rodada() is True


# --- configuração -------------------------------------------------------------------------

def test_config_do_servico(monkeypatch: pytest.MonkeyPatch) -> None:
    assert load_calculo_worker_settings().CALCULO_INTERVALO_S == 2.0
    monkeypatch.setenv("CALCULO_INTERVALO_S", "0")
    with pytest.raises(ConfigError) as exc:
        load_calculo_worker_settings()
    assert "CALCULO_INTERVALO_S" in str(exc.value)
