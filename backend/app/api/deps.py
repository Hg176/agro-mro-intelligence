"""Dependências comuns das rotas: sessão (cookie) e relógio.

``sessao_atual``: lê o cookie ``agro_sessao``, valida a sessão no banco e renova o last_seen
(no máximo a cada 5 min). Faltou ou expirou: 401 ``sessao_expirada``. Termina a própria
transação (commit da renovação ou rollback), para a rota começar limpa: as rotas de leitura
abrem ``SET TRANSACTION READ ONLY``, que só vale antes de qualquer consulta.

``relogio``: o "agora" das rotas de autenticação (os testes trocam por dependency_overrides).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.services import autenticacao as auth

COOKIE_SESSAO = "agro_sessao"
CABECALHO = "X-Workspace-Id"


def relogio() -> datetime:
    return auth.agora_utc()


@dataclass(frozen=True)
class SessaoAtual:
    sessao_id: int
    user_id: int
    workspace_id: int | None
    nome: str
    email: str


def _sessao_expirada() -> HTTPException:
    return HTTPException(
        401, {"code": "sessao_expirada", "message": "Sua sessão terminou. Entre de novo para continuar."}
    )


def sessao_atual(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    agora: Annotated[datetime, Depends(relogio)],
) -> SessaoAtual:
    lido = auth.ler_sessao(db, request.cookies.get(COOKIE_SESSAO), agora=agora)
    if lido is None:
        db.rollback()
        raise _sessao_expirada()
    sessao, usuario = lido
    renovou = auth.renovar(sessao, agora=agora)
    dados = SessaoAtual(sessao.id, usuario.id, sessao.workspace_id, usuario.name, usuario.email)
    if renovou:
        db.commit()
    else:
        db.rollback()
    return dados


def workspace_atual(
    request: Request,
    x_workspace_id: Annotated[str | None, Header(alias=CABECALHO)] = None,
) -> int:
    """TEMPORÁRIO (sai no passo L-5 do login): workspace pelo cabeçalho em dev/test."""
    if request.app.state.settings.APP_ENV == "prod":
        raise HTTPException(
            503,
            {"code": "authentication_unavailable",
             "message": "Esta rota depende do login, que ainda não existe."},
        )
    if x_workspace_id is None or not x_workspace_id.isdigit() or int(x_workspace_id) <= 0:
        raise HTTPException(
            401,
            {"code": "workspace_missing", "message": f"Informe o workspace no cabeçalho {CABECALHO}."},
        )
    return int(x_workspace_id)
