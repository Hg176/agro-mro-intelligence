"""Limpeza das planilhas recusadas na leitura (etapa 3 da segurança da importação, 24/12/2026).
Planilhas SINTÉTICAS."""

from __future__ import annotations

import io
import os
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.cli import main
from app.models import ImportFile
from app.services import importacao as servico
from tests.importacao.planilhas import csv_bytes
from tests.sessao_teste import criar_espaco
from tests.test_importacao_api import enviar, md_linhas


@pytest.fixture
def ws(app_engine: Engine) -> int:
    with Session(app_engine) as db:
        wid = criar_espaco(db, "Espaço A")
        db.commit()
    return wid


def _rodar(motor: Engine, *argv: str) -> tuple[int, str]:
    saida, antigo = io.StringIO(), sys.stderr
    sys.stderr = io.StringIO()
    try:
        codigo = main(list(argv), entrada=io.StringIO(""), saida=saida, motor=motor)
    finally:
        sys.stderr = antigo
    return codigo, saida.getvalue()


def _envelhecer(owner_engine: Engine, arquivo_id: str, dias: int) -> None:
    with owner_engine.begin() as con:
        con.execute(update(ImportFile).where(ImportFile.public_id == arquivo_id)
                    .values(created_at=ImportFile.created_at - timedelta(days=dias)))


def _recusado(client: TestClient, ws: int) -> str:
    r = enviar(client, ws, b"\x00\x01binario", nome="md.csv")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "arquivo_recusado"
    return r.json()["detail"]["arquivo_id"]


def _caminho(app_engine: Engine, arquivo_id: str) -> Path:
    with Session(app_engine) as db:
        chave = db.scalar(select(ImportFile.storage_key).where(ImportFile.public_id == arquivo_id))
    return Path(os.environ["UPLOAD_DIR"]) / chave


def test_so_lista_sem_apagar(client: TestClient, ws: int, app_engine: Engine, owner_engine: Engine) -> None:
    velho = _recusado(client, ws)
    _envelhecer(owner_engine, velho, 10)
    codigo, saida = _rodar(app_engine, "limpar-importacoes", "--dias", "7")
    assert codigo == 0
    assert velho in saida and "1 arquivo(s)" in saida and "use --apagar" in saida
    assert _caminho(app_engine, velho).exists()


def test_apaga_so_recusado_mais_velho_que_o_prazo(
        client: TestClient, ws: int, app_engine: Engine, owner_engine: Engine) -> None:
    velho = _recusado(client, ws)
    novo = _recusado(client, ws)
    lido = enviar(client, ws, csv_bytes(md_linhas(1))).json()["arquivo_id"]
    caminho_velho = _caminho(app_engine, velho)
    _envelhecer(owner_engine, velho, 10)
    _envelhecer(owner_engine, lido, 10)  # lido (não recusado) nunca é apagado, mesmo velho

    codigo, saida = _rodar(app_engine, "limpar-importacoes", "--dias", "7", "--apagar")
    assert codigo == 0, saida
    assert "apagado: arquivo " + velho in saida
    assert not caminho_velho.exists()
    with Session(app_engine) as db:
        restantes = set(db.scalars(select(ImportFile.public_id)))
    assert restantes == {novo, lido}
    assert _caminho(app_engine, novo).exists() and _caminho(app_engine, lido).exists()


def test_desligada_por_padrao(client: TestClient, ws: int, app_engine: Engine, owner_engine: Engine) -> None:
    velho = _recusado(client, ws)
    _envelhecer(owner_engine, velho, 400)
    codigo, saida = _rodar(app_engine, "limpar-importacoes", "--apagar")
    assert codigo == 0 and "desligada" in saida
    assert _caminho(app_engine, velho).exists()


def test_prazo_zero_nao_apaga_nada(app_engine: Engine) -> None:
    with Session(app_engine) as db:
        assert servico.limpar_recusados(db, servico.Armazenamento(Path(os.environ["UPLOAD_DIR"])), 0,
                                        apagar=True) == []
