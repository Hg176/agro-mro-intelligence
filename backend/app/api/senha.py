"""Recuperação de senha (públicas: a pessoa está sem sessão).

POST /api/v1/senha/esqueci    {email}
  202  {message} SEMPRE igual, exista o e-mail ou não
  404  recurso_desligado: a recuperação não está ligada (EMAIL_ATIVO/APP_URL_PUBLICA)
  429  muitos_pedidos com Retry-After (10 pedidos por IP em 1 h)
POST /api/v1/senha/conferir   {token}
  204  o link vale; 400 link_invalido (vencido, usado ou inexistente: mesma resposta)
POST /api/v1/senha/redefinir  {token, senha}
  204  senha trocada, todas as sessões encerradas, aviso "senha alterada" na fila
  400  link_invalido; 422 senha_invalida (fora de 8 a 128)

O token vai no CORPO (nunca na URL): a página /redefinir-senha lê o token do fragmento (#token=)
e manda por POST. Todas passam pela proteção de CSRF (X-Requested-With + Origin), como as outras
escritas. Log em "agro.auth" sem e-mail em claro, senha ou token.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import relogio
from app.core import senhas
from app.db.base import get_db
from app.services import recuperacao_senha as rec

router = APIRouter(prefix="/senha", tags=["senha"])
log = logging.getLogger("agro.auth")

MENSAGEM_PEDIDO = ("Se houver uma conta com este e-mail, enviamos um link para criar uma senha nova. "
                   "Ele vale 30 minutos. Confira também a caixa de spam.")
MENSAGEM_LINK = "Este link venceu ou já foi usado. Peça um link novo."
MENSAGEM_LIMITE = "Muitos pedidos deste aparelho. Espere um pouco e tente de novo."

Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]


class EsqueciIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)


class ConferirIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=200)


class RedefinirIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=200)
    senha: str = Field(min_length=1, max_length=1024)


def _exigir_ligado(request: Request) -> None:
    if not request.app.state.settings.recuperar_senha_ativa():
        raise HTTPException(404, {"code": "recurso_desligado", "message": "Recurso indisponível."})


def _ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def _link_invalido() -> HTTPException:
    return HTTPException(400, {"code": "link_invalido", "message": MENSAGEM_LINK})


@router.post("/esqueci", status_code=202)
def esqueci(corpo: EsqueciIn, request: Request, db: Banco, agora: Agora):
    _exigir_ligado(request)
    try:
        pedido = rec.pedir(db, corpo.email, _ip(request), agora=agora)
        db.commit()
    except rec.MuitosPedidos as exc:
        db.rollback()
        log.warning("recuperacao de senha: limite por IP")
        return JSONResponse({"detail": {"code": "muitos_pedidos", "message": MENSAGEM_LIMITE}},
                            status_code=429, headers={"Retry-After": str(exc.segundos)})
    log.info("recuperacao de senha pedida email=%s enfileirado=%s", rec.hash_email(corpo.email)[:8],
             "sim" if pedido.enviou else "nao")
    return {"message": MENSAGEM_PEDIDO}


@router.post("/conferir", status_code=204)
def conferir(corpo: ConferirIn, request: Request, db: Banco, agora: Agora) -> Response:
    _exigir_ligado(request)
    try:
        rec.conferir(db, corpo.token, agora=agora)
    except rec.LinkInvalido:
        raise _link_invalido() from None
    finally:
        db.rollback()
    return Response(status_code=204)


@router.post("/redefinir", status_code=204)
def redefinir(corpo: RedefinirIn, request: Request, db: Banco, agora: Agora) -> Response:
    _exigir_ligado(request)
    try:
        user_id = rec.redefinir(db, corpo.token, corpo.senha, _ip(request), agora=agora)
        db.commit()
    except rec.LinkInvalido:
        db.rollback()
        raise _link_invalido() from None
    except senhas.SenhaInvalida as exc:
        db.rollback()
        raise HTTPException(422, {"code": "senha_invalida", "message": str(exc)}) from None
    log.info("senha redefinida user_id=%s", user_id, extra={"user_id": user_id})
    return Response(status_code=204)
