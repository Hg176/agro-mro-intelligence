"""Contagem de uso para a tela Uso do painel da equipe (services/uso.py; migração 0023).

POST /api/v1/uso/tela    {tela}    logado: o app abriu uma tela. 204.
POST /api/v1/uso/visita  {pagina}  sem login: a landing ou a página de criar conta abriu. 204.
POST /api/v1/uso/presenca          logado: a aba do app está aberta e visível (a cada 30 s). 204.
                                   Sem sessão válida: 401. Não renova a sessão, não grava dia de uso
                                   nem registro de acesso: é só o "Online agora" do painel.

Só somam um número por dia. Não gravam quem (a não ser o dia de uso, que já vem da sessão), IP,
aparelho nem página de origem, e não criam cookie. Conta da equipe não conta: na visita, o cookie de
sessão que já existe (Path=/api) diz se é alguém da equipe; sem sessão, conta.
Chave fora da lista: 422. As duas passam pela proteção de CSRF (cabeçalho + Origin) como toda escrita.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.deps import COOKIE_SESSAO, SessaoAtual, fuso_de, relogio, sessao_atual
from app.db.base import get_db
from app.services import autenticacao as auth
from app.services import uso

router = APIRouter(prefix="/uso", tags=["uso"])

Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]

Tela = Literal[tuple(uso.TELAS)]  # type: ignore[valid-type]
Pagina = Literal[tuple(uso.PAGINAS)]  # type: ignore[valid-type]


class TelaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tela: Tela


class VisitaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pagina: Pagina


@router.post("/tela", status_code=204)
def contar_tela(corpo: TelaIn, request: Request, quem: Annotated[SessaoAtual, Depends(sessao_atual)], db: Banco,
                agora: Agora) -> Response:
    if not quem.equipe:
        uso.contar_tela(db, corpo.tela, agora=agora, fuso=fuso_de(request))
        db.commit()
    return Response(status_code=204)


@router.post("/visita", status_code=204)
def contar_visita(corpo: VisitaIn, request: Request, db: Banco, agora: Agora) -> Response:
    lido = auth.ler_sessao(db, request.cookies.get(COOKIE_SESSAO), agora=agora)
    if lido is None or not lido[1].is_staff:
        uso.contar_visita(db, corpo.pagina, agora=agora, fuso=fuso_de(request))
        db.commit()
    else:
        db.rollback()
    return Response(status_code=204)


@router.post("/presenca", status_code=204)
def presenca(request: Request, db: Banco, agora: Agora) -> Response:
    lido = auth.ler_sessao(db, request.cookies.get(COOKIE_SESSAO), agora=agora)
    if lido is None:
        db.rollback()
        raise HTTPException(
            401, {"code": "sessao_expirada", "message": "Sua sessão terminou. Entre de novo para continuar."}
        )
    if not lido[1].is_staff and uso.marcar_presenca(db, lido[0], agora=agora):
        db.commit()
    else:
        db.rollback()
    return Response(status_code=204)
