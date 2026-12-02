"""Saúde da API (uso interno e healthcheck do Docker).

GET /api/v1/health     200 {"status":"ok"}; não toca no banco.
GET /api/v1/health/db  SELECT 1 como agro_app e compara a revisão do Alembic
                       gravada no banco com o head do código.
                       igual                          -> 200 {"status":"ok","schema":"<rev>"}
                       diferente / sem alembic_version -> 503 {"status":"schema_out_of_date"}
                       banco inacessível               -> 503 {"status":"database_unavailable"}

Para monitor externo use /api/v1/saude (app/api/saude.py): não diz o motivo nem a revisão.

Nenhuma resposta traz URL, usuário, senha ou traceback. O log registra só o
tipo da exceção (a mensagem do driver pode conter host e usuário).
"""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.migrations import database_revision

log = logging.getLogger("agro_mro.health")

router = APIRouter(prefix="/health", tags=["saúde"])

EstadoBanco = Literal["ok", "database_unavailable", "schema_out_of_date"]


def conferir_banco(app: FastAPI, registro: logging.Logger, rotulo: str) -> tuple[EstadoBanco, str | None]:
    """SELECT 1 + revisão do Alembic × head do código. Devolve (estado, revisão do banco).

    Usada por /health/db e /saude. O motivo vai só para o log (nível WARNING), com o tipo
    da exceção; nunca a mensagem do driver.
    """
    head: str = app.state.alembic_head
    try:
        with app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1")).scalar_one()
            atual = database_revision(conn)
    except SQLAlchemyError as exc:
        registro.warning("%s: banco inacessível (%s)", rotulo, type(exc).__name__,
                         extra={"erro_tipo": type(exc).__name__})
        return "database_unavailable", None
    if atual != head:
        registro.warning("%s: esquema desatualizado (banco=%s, código=%s)", rotulo, atual, head)
        return "schema_out_of_date", atual
    return "ok", atual


@router.get("")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/db")
def health_db(request: Request) -> JSONResponse:
    estado, revisao = conferir_banco(request.app, log, "health/db")
    if estado != "ok":
        return JSONResponse(status_code=503, content={"status": estado})
    return JSONResponse(status_code=200, content={"status": "ok", "schema": revisao})
