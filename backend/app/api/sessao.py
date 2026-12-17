"""Sessão: entrar, sair, listar e escolher o espaço.

POST   /api/v1/sessao          {email, senha, manter_conectado}
  200  {espacos: [{id, nome, papel}], espaco_atual_id} + Set-Cookie agro_sessao
  401  credenciais_invalidas: senha errada, e-mail inexistente, usuário inativo ou sem espaço
       (mesma resposta, sem dizer qual dos dois errou)
  429  muitas_tentativas, com Retry-After
DELETE /api/v1/sessao          204, revoga a sessão e apaga o cookie (sem sessão também 204)
DELETE /api/v1/sessao/todas    204, "sair de todos os aparelhos": revoga TODAS as sessões do usuário
                               (inclusive a atual) e apaga o cookie. Exige sessão (401 sem ela) e
                               passa pela proteção de CSRF como qualquer escrita.
GET    /api/v1/sessao/espacos  {espacos, espaco_atual_id} (precisa de sessão)
PUT    /api/v1/sessao/espaco   {workspace_id} → troca o espaço; não membro ou inexistente = 404
GET    /api/v1/sessao/opcoes   {google, recuperar_senha} (pública): o que a tela Entrar mostra

Cookie: HttpOnly, SameSite=Lax, Path=/api, Secure em produção. Só com "manter conectado" leva
Max-Age, igual ao teto da sessão (MAXIMA_PERSISTENTE, 30 dias = 2592000 s); sem ele é cookie de
sessão do navegador. Quem manda na validade é o servidor (7 dias sem uso, teto de 30 desde o
login, 12 h sem uso sem "manter conectado"); o Max-Age só evita guardar o cookie além do teto. Log em "agro.auth" sem e-mail em claro, senha
ou token (só user_id e os 8 primeiros caracteres do sha256 do e-mail).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import COOKIE_SESSAO, SessaoAtual, relogio, sessao_atual
from app.db.base import get_db
from app.models import UserSession
from app.services import autenticacao as auth

router = APIRouter(prefix="/sessao", tags=["sessão"])
log = logging.getLogger("agro.auth")

MENSAGEM_CREDENCIAIS = "E-mail ou senha não conferem. Confira os dois e tente de novo."
MENSAGEM_BLOQUEIO = "Muitas tentativas. Espere 15 minutos e tente de novo."

Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]


class EntrarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=254)
    # O tamanho de 8 a 128 vale para criar senha; aqui só limita o corpo.
    senha: str = Field(min_length=1, max_length=1024)
    manter_conectado: bool = False


class EscolherIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: int


def _espacos(espacos: list[auth.Espaco]) -> list[dict]:
    return [{"id": e.id, "nome": e.nome, "papel": e.papel} for e in espacos]


def _prefixo(email: str) -> str:
    return auth.hash_email(email)[:8]


def _gravar_cookie(request: Request, response: Response, token: str, persistente: bool) -> None:
    response.set_cookie(
        COOKIE_SESSAO, token, httponly=True, samesite="lax", path="/api",
        secure=request.app.state.settings.APP_ENV == "prod",
        max_age=int(auth.MAXIMA_PERSISTENTE.total_seconds()) if persistente else None,
    )


def _apagar_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(COOKIE_SESSAO, path="/api", httponly=True, samesite="lax",
                           secure=request.app.state.settings.APP_ENV == "prod")


@router.post("")
def entrar(corpo: EntrarIn, request: Request, response: Response, db: Banco, agora: Agora):
    ip = request.client.host if request.client else "desconhecido"
    try:
        login = auth.entrar(db, corpo.email, corpo.senha, ip, manter_conectado=corpo.manter_conectado, agora=agora)
        auth.rotular_sessao(db, login.token, request.headers.get("user-agent"))
        db.commit()
    except auth.Bloqueado as exc:
        db.rollback()
        log.warning("login bloqueado email=%s", _prefixo(corpo.email))
        return JSONResponse({"detail": {"code": "muitas_tentativas", "message": MENSAGEM_BLOQUEIO}},
                            status_code=429, headers={"Retry-After": str(exc.segundos)})
    except auth.CredenciaisInvalidas:
        db.commit()  # a tentativa falha fica gravada (conta para o bloqueio)
        log.warning("login recusado email=%s", _prefixo(corpo.email))
        raise HTTPException(401, {"code": "credenciais_invalidas", "message": MENSAGEM_CREDENCIAIS}) from None
    log.info("login ok user_id=%s email=%s", login.user_id, _prefixo(corpo.email),
             extra={"user_id": login.user_id})
    _gravar_cookie(request, response, login.token, corpo.manter_conectado)
    return {"espacos": _espacos(login.espacos), "espaco_atual_id": login.espaco_atual_id}


@router.get("/opcoes")
def opcoes(request: Request) -> dict:
    """Pública e sem banco: diz se "Entrar com Google", "Esqueci a senha" e "Criar conta" estão
    ligados, e a versão dos termos que o cadastro precisa aceitar (null = cadastro fechado)."""
    settings = request.app.state.settings
    cadastro = settings.cadastro_ativo()
    return {"google": settings.google_ativo(), "recuperar_senha": settings.recuperar_senha_ativa(),
            "cadastro": cadastro, "termos_versao": settings.TERMOS_VERSAO if cadastro else None}


@router.delete("", status_code=204)
def sair(request: Request, db: Banco, agora: Agora) -> Response:
    auth.revogar_sessao(db, request.cookies.get(COOKIE_SESSAO), agora=agora)
    db.commit()
    resposta = Response(status_code=204)
    _apagar_cookie(request, resposta)
    return resposta


@router.delete("/todas", status_code=204)
def sair_de_todos(
    request: Request, sessao: Annotated[SessaoAtual, Depends(sessao_atual)], db: Banco, agora: Agora
) -> Response:
    total = auth.revogar_todas_do_usuario(db, sessao.user_id, agora=agora)
    db.commit()
    log.info("sessoes encerradas user_id=%s total=%s", sessao.user_id, total, extra={"user_id": sessao.user_id})
    resposta = Response(status_code=204)
    _apagar_cookie(request, resposta)
    return resposta


@router.get("/espacos")
def espacos(sessao: Annotated[SessaoAtual, Depends(sessao_atual)], db: Banco) -> dict:
    try:
        lista = auth.membros_do_usuario(db, sessao.user_id)
    finally:
        db.rollback()
    atual = sessao.workspace_id if any(e.id == sessao.workspace_id for e in lista) else None
    return {"espacos": _espacos(lista), "espaco_atual_id": atual}


@router.put("/espaco")
def escolher(corpo: EscolherIn, sessao: Annotated[SessaoAtual, Depends(sessao_atual)], db: Banco) -> dict:
    linha = db.get(UserSession, sessao.sessao_id)
    try:
        espaco = auth.escolher_workspace(db, linha, corpo.workspace_id)
        db.commit()
    except auth.EspacoNaoEncontrado:
        db.rollback()
        raise HTTPException(404, {"code": "nao_encontrado", "message": "Espaço não encontrado."}) from None
    return {"espaco_atual_id": espaco.id, "papel": espaco.papel}
