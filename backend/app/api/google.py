"""Entrar com Google (públicas: a pessoa está sem sessão). Detalhes em app/services/google.py.

GET /api/v1/sessao/google/inicio?manter_conectado=true|false&volta=/app/...
    [&criar_conta=true&termos=<versão>]  (da tela Criar conta; 404 com o cadastro fechado;
    termos diferentes da versão publicada → 302 /criar-conta?erro=termos_desatualizados)
  302 para o Google + cookie agro_google (state; HttpOnly, SameSite=Lax, 10 min,
      Path=/api/v1/sessao/google). 404 recurso_desligado sem GOOGLE_CLIENT_ID/APP_URL_PUBLICA.
GET /api/v1/sessao/google/retorno?code=...&state=...   (o Google manda o navegador para cá)
  302 para a volta (/app/...) ou /escolher-espaco?volta=..., com o cookie agro_sessao;
  302 para /entrar?erro=google_<codigo> quando não deu (o cookie agro_google sempre é apagado).
  Códigos: cancelado, pedido_invalido, google_indisponivel, resposta_invalida,
  email_nao_verificado, sem_conta, outra_conta_google, sem_acesso, desligado, termos_desatualizados.

São GET (navegação de página inteira, não fetch): a proteção de CSRF das escritas não se aplica;
quem protege a volta é o state (cookie + banco, uso único) e o PKCE. A query string do retorno
(code, state) NÃO vai para log: a linha de acesso registra só o template da rota.
"""

from __future__ import annotations

import logging
import urllib.parse
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import relogio
from app.api.sessao import _gravar_cookie
from app.db.base import get_db
from app.services import autenticacao as auth
from app.services import google

router = APIRouter(prefix="/sessao/google", tags=["sessão"])
log = logging.getLogger("agro.auth")

COOKIE_GOOGLE = "agro_google"
CAMINHO_COOKIE = "/api/v1/sessao/google"

Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]


def _seguro(request: Request) -> bool:
    return request.app.state.settings.APP_ENV == "prod"


def _cliente(request: Request) -> google.ClienteGoogle:
    # Os testes trocam app.state.cliente_google por um falso (sem rede).
    return getattr(request.app.state, "cliente_google", None) or google.ClienteGoogleHttp()


def _para_entrar(request: Request, codigo: str) -> RedirectResponse:
    resposta = RedirectResponse(f"/entrar?erro=google_{codigo}", status_code=302)
    resposta.delete_cookie(COOKIE_GOOGLE, path=CAMINHO_COOKIE, httponly=True, samesite="lax",
                           secure=_seguro(request))
    return resposta


@router.get("/inicio")
def inicio(request: Request, db: Banco, agora: Agora, manter_conectado: bool = False,
           volta: str | None = None, criar_conta: bool = False, termos: str | None = None) -> RedirectResponse:
    settings = request.app.state.settings
    if not settings.google_ativo() or (criar_conta and not settings.cadastro_ativo()):
        raise HTTPException(404, {"code": "recurso_desligado", "message": "Recurso indisponível."})
    if criar_conta and termos != settings.TERMOS_VERSAO:
        return RedirectResponse("/criar-conta?erro=termos_desatualizados", status_code=302)
    state, url = google.iniciar(db, settings, persistente=manter_conectado, volta=volta, agora=agora,
                                criar_conta=criar_conta, termos=termos)
    db.commit()
    resposta = RedirectResponse(url, status_code=302)
    resposta.set_cookie(COOKIE_GOOGLE, state, httponly=True, samesite="lax", path=CAMINHO_COOKIE,
                        secure=_seguro(request), max_age=int(google.VALIDADE.total_seconds()))
    return resposta


@router.get("/retorno")
def retorno(request: Request, db: Banco, agora: Agora, code: str | None = None, state: str | None = None,
            error: str | None = None) -> RedirectResponse:
    settings = request.app.state.settings
    if not settings.google_ativo():
        return _para_entrar(request, "desligado")
    try:
        entrada = google.concluir(db, settings, _cliente(request), state_cookie=request.cookies.get(COOKIE_GOOGLE),
                                  state=state, codigo=None if error else code, agora=agora)
        auth.rotular_sessao(db, entrada.login.token, request.headers.get("user-agent"))
        db.commit()
    except google.GoogleRecusado as exc:
        db.rollback()
        log.warning("login google recusado motivo=%s", exc.codigo)
        return _para_entrar(request, exc.codigo)

    login = entrada.login
    log.info("login google ok user_id=%s vinculou=%s criou=%s", login.user_id,
             "sim" if entrada.vinculou else "nao", "sim" if entrada.criou else "nao", extra={"user_id": login.user_id})
    destino = (entrada.volta if login.espaco_atual_id is not None
               else "/escolher-espaco?volta=" + urllib.parse.quote(entrada.volta, safe=""))
    resposta = RedirectResponse(destino, status_code=302)
    resposta.delete_cookie(COOKIE_GOOGLE, path=CAMINHO_COOKIE, httponly=True, samesite="lax",
                           secure=_seguro(request))
    _gravar_cookie(request, resposta, login.token, entrada.persistente)
    return resposta
