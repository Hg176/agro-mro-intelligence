"""Cadastro aberto (públicas: a pessoa ainda não tem conta). Regras em services/cadastro.py.

POST /api/v1/cadastro            {nome, email, senha, termos}
  202  {message} SEMPRE igual, exista conta com o e-mail ou não
  404  recurso_desligado: CADASTRO_ABERTO desligado (ou e-mail fora do ar)
  422  nome_invalido | email_invalido | senha_invalida | termos_desatualizados
  429  muitos_pedidos com Retry-After (5 pedidos por IP em 1 h)
POST /api/v1/cadastro/conferir   {token}
  204  o link vale; 400 link_invalido
POST /api/v1/cadastro/confirmar  {token}
  200  {espacos, espaco_atual_id} + cookie agro_sessao (conta e demonstração criadas)
  400  link_invalido; 409 conta_existente (alguém criou a conta antes)

O token vai no CORPO (a página /confirmar-cadastro lê do fragmento #token=). Passam pela proteção
de CSRF como as outras escritas. Log em "agro.auth" sem e-mail em claro, senha ou token.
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
from app.api.sessao import _espacos, _gravar_cookie
from app.core import senhas
from app.db.base import get_db
from app.services import autenticacao as auth
from app.services import cadastro
from app.services.autenticacao import hash_email

router = APIRouter(prefix="/cadastro", tags=["cadastro"])
log = logging.getLogger("agro.auth")

MENSAGEM_PEDIDO = ("Enviamos um link para o seu e-mail. Abra para confirmar e começar a demonstração. "
                   "Ele vale 24 horas. Confira também a caixa de spam.")
MENSAGEM_LINK = "Este link venceu ou já foi usado. Faça o cadastro de novo."
MENSAGEM_LIMITE = "Muitos cadastros deste aparelho. Espere um pouco e tente de novo."
MENSAGEM_EXISTE = "Já existe uma conta com este e-mail. Entre com ela ou use “Esqueci a senha”."

Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]


class CadastroIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=254)
    senha: str = Field(min_length=1, max_length=1024)
    termos: str = Field(min_length=1, max_length=40)


class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=200)


def _exigir_ligado(request: Request) -> None:
    if not request.app.state.settings.cadastro_ativo():
        raise HTTPException(404, {"code": "recurso_desligado", "message": "Recurso indisponível."})


def _ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def _link_invalido() -> HTTPException:
    return HTTPException(400, {"code": "link_invalido", "message": MENSAGEM_LINK})


@router.post("", status_code=202)
def pedir(corpo: CadastroIn, request: Request, db: Banco, agora: Agora):
    _exigir_ligado(request)
    settings = request.app.state.settings
    try:
        enviou = cadastro.pedir(db, nome=corpo.nome, email=corpo.email, senha=corpo.senha, termos=corpo.termos,
                                termos_publicados=settings.TERMOS_VERSAO, ip=_ip(request), agora=agora)
        db.commit()
    except cadastro.MuitosPedidos as exc:
        db.rollback()
        log.warning("cadastro: limite por IP")
        return JSONResponse({"detail": {"code": "muitos_pedidos", "message": MENSAGEM_LIMITE}},
                            status_code=429, headers={"Retry-After": str(exc.segundos)})
    except cadastro.DadosInvalidos as exc:
        db.rollback()
        raise HTTPException(422, {"code": exc.codigo, "message": exc.mensagem}) from None
    except senhas.SenhaInvalida as exc:
        db.rollback()
        raise HTTPException(422, {"code": "senha_invalida", "message": str(exc)}) from None
    log.info("cadastro pedido email=%s link=%s", hash_email(corpo.email)[:8], "sim" if enviou else "nao")
    return {"message": MENSAGEM_PEDIDO}


@router.post("/conferir", status_code=204)
def conferir(corpo: TokenIn, request: Request, db: Banco, agora: Agora) -> Response:
    _exigir_ligado(request)
    try:
        cadastro.conferir(db, corpo.token, agora=agora)
    except cadastro.LinkInvalido:
        raise _link_invalido() from None
    finally:
        db.rollback()
    return Response(status_code=204)


@router.post("/confirmar")
def confirmar(corpo: TokenIn, request: Request, response: Response, db: Banco, agora: Agora):
    _exigir_ligado(request)
    try:
        login = cadastro.confirmar(db, corpo.token, agora=agora)
        auth.rotular_sessao(db, login.token, request.headers.get("user-agent"))
        db.commit()
    except cadastro.LinkInvalido:
        db.rollback()
        raise _link_invalido() from None
    except cadastro.ContaJaExiste:
        db.commit()  # o link fica usado e o conteúdo do pedido, apagado
        raise HTTPException(409, {"code": "conta_existente", "message": MENSAGEM_EXISTE}) from None
    log.info("cadastro confirmado user_id=%s", login.user_id, extra={"user_id": login.user_id})
    _gravar_cookie(request, response, login.token, False)
    return {"espacos": _espacos(login.espacos), "espaco_atual_id": login.espaco_atual_id}
