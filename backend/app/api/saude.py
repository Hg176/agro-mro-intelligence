"""Saúde para monitor externo (rota pública).

GET  /api/v1/saude   200 {"status":"ok"} quando o banco responde e o esquema é o do código;
                     503 {"status":"indisponivel"} em qualquer outro caso.
HEAD /api/v1/saude   o mesmo status, sem corpo (monitores costumam usar HEAD).

Sem dependência de sessão, banco por Depends ou workspace: não lê cookie nem renova sessão.
A resposta NÃO diz o motivo (banco fora × esquema diferente), nem revisão, versão, host,
usuário, horário ou traceback: quem está de fora só precisa saber se está no ar. O motivo
vai para o log "agro_mro.saude" (WARNING, com o tipo da exceção). Uso interno com mais
detalhe: /api/v1/health/db.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.api.health import conferir_banco

log = logging.getLogger("agro_mro.saude")

router = APIRouter(tags=["saúde"])


def _status(request: Request) -> int:
    estado, _ = conferir_banco(request.app, log, "saude")
    return 200 if estado == "ok" else 503


@router.get("/saude")
def saude(request: Request) -> Response:
    status = _status(request)
    return JSONResponse(status_code=status, content={"status": "ok" if status == 200 else "indisponivel"})


# Duas funções (não uma api_route com GET e HEAD): cada operação do OpenAPI precisa de id próprio.
@router.head("/saude")
def saude_head(request: Request) -> Response:
    return Response(status_code=_status(request))
