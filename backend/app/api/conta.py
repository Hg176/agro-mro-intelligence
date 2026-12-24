"""Tela Minha conta (regras em services/conta.py e services/exportacao_conta.py).

GET    /api/v1/conta
  200  {nome, email, google_ligado, outras_sessoes, aparelhos: [{id, nome | null, atual, entrou_em,
        ultimo_uso_em}], email_pendente: {email, expira_em} | null,
        troca_email_disponivel, exclusao: {pode_excluir, motivo,
        prazo_dias}, pode_exportar}
PATCH  /api/v1/conta                       {nome}
  200  {nome}; 422 nome_invalido
POST   /api/v1/conta/senha                 {senha_atual, senha_nova}
  200  {outras_sessoes_encerradas}; 400 senha_atual_incorreta; 422 senha_invalida; 429 muitas_tentativas
POST   /api/v1/conta/sessoes/encerrar-outras
  200  {encerradas}
POST   /api/v1/conta/sessoes/{id}/encerrar   (sai de UM outro aparelho)
  204; 404 nao_encontrado (de outra pessoa, já encerrado ou inexistente); 422 sessao_atual
POST   /api/v1/conta/email                 {email, senha_atual}
  202  {message, email, expira_em} SEMPRE igual (o e-mail novo ter conta ou não)
  400  senha_atual_incorreta; 404 recurso_desligado (sem e-mail ligado); 422 email_invalido | email_igual;
  429  muitas_tentativas | muitos_pedidos
DELETE /api/v1/conta/email                 (desiste da troca pendente)
  204
POST   /api/v1/conta/email/confirmar       {token}   (PÚBLICA: o link pode abrir em outro aparelho)
  204  e-mail trocado; 400 link_invalido
GET    /api/v1/conta/exportar              (só o dono; na equipe interna, analista/leitura não)
  200  application/zip; 403 sem_permissao; 429 muitos_pedidos (1 a cada 5 min por pessoa)
POST   /api/v1/conta/excluir               {senha_atual, confirmacao: "EXCLUIR"}
  200  {apagar_em} + cookie apagado (todas as sessões encerradas)
  400  senha_atual_incorreta; 409 espaco_com_outras_pessoas, assinatura_aberta; 422 confirmacao_invalida; 429 muitas_tentativas

O cliente não vê "espaço": cada pessoa tem um só (assinatura por CPF, Hugo 02/12 e 17/12/2026), então a
tela não mostra nem renomeia o espaço. O workspace vem só da sessão (nada de id no corpo ou na URL). Escritas passam pelo CSRF como as
outras. Log em "agro.auth" sem e-mail, senha ou token.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import COOKIE_SESSAO, Contexto, relogio, workspace_atual
from app.core import senhas
from app.db.base import get_db
from app.services import autenticacao as auth
from app.services import conta as servico
from app.services import exportacao_conta

router = APIRouter(prefix="/conta", tags=["conta"])
log = logging.getLogger("agro.auth")

Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]
Ctx = Annotated[Contexto, Depends(workspace_atual)]

MENSAGEM_SENHA_ATUAL = "A senha atual não confere."
MENSAGEM_BLOQUEIO = "Muitas tentativas. Espere 15 minutos e tente de novo."
MENSAGEM_LINK = "Este link venceu ou já foi usado. Peça a troca de novo na tela Minha conta."
MENSAGEM_TROCA = "Enviamos um link para o e-mail novo. Até você clicar nele, continue entrando com o e-mail atual."
# Só a equipe interna cai aqui (espaço com mais de uma pessoa); cliente tem espaço próprio.
MENSAGEM_COMPARTILHADO = "Esta conta é da equipe Agro MRO. A exclusão dela é feita pelo suporte."
MENSAGEM_ASSINATURA = "Cancele a assinatura em Seu plano antes de excluir a conta."
INTERVALO_EXPORTAR = timedelta(minutes=5)

# Uma cópia a cada 5 min por pessoa, neste processo (a API roda com 1 worker na VPS).
_ultima_copia: dict[int, datetime] = {}
_trava_copia = threading.Lock()


def zerar_limites() -> None:
    """Para os testes (o limite vive na memória do processo)."""
    with _trava_copia:
        _ultima_copia.clear()


class NomeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: str = Field(min_length=1, max_length=300)


class SenhaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    senha_atual: str = Field(min_length=1, max_length=1024)
    senha_nova: str = Field(min_length=1, max_length=1024)


class EmailIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=320)
    senha_atual: str = Field(min_length=1, max_length=1024)


class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=200)


class ExcluirIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    senha_atual: str = Field(min_length=1, max_length=1024)
    confirmacao: str = Field(min_length=1, max_length=50)


def _ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def _email_ligado(request: Request) -> bool:
    return request.app.state.settings.recuperar_senha_ativa()


def _invalido(exc: servico.DadosInvalidos) -> HTTPException:
    return HTTPException(422, {"code": exc.codigo, "message": exc.mensagem})


def _bloqueado(exc: auth.Bloqueado) -> JSONResponse:
    return JSONResponse({"detail": {"code": "muitas_tentativas", "message": MENSAGEM_BLOQUEIO}},
                        status_code=429, headers={"Retry-After": str(exc.segundos)})


def _daqui_a(segundos: int) -> str:
    """'daqui a 47 minutos' (arredonda para cima; menos de 1 minuto vira 1)."""
    minutos = max(1, -(-segundos // 60))
    return "daqui a 1 minuto" if minutos == 1 else f"daqui a {minutos} minutos"


def _senha_atual_incorreta() -> HTTPException:
    return HTTPException(400, {"code": "senha_atual_incorreta", "message": MENSAGEM_SENHA_ATUAL})


@router.get("")
def ler(request: Request, ctx: Ctx, db: Banco, agora: Agora) -> dict:
    try:
        dados = servico.ler(db, ctx.user_id, ctx.sessao.sessao_id, agora=agora)
    finally:
        db.rollback()
    compartilhado = dados.espacos_com_outras_pessoas > 0
    return {
        "nome": dados.nome,
        "email": dados.email,
        "google_ligado": dados.google_ligado,
        "outras_sessoes": dados.outras_sessoes,
        "aparelhos": [{"id": a.sessao_id, "nome": a.rotulo, "atual": a.atual,
                       "entrou_em": a.entrou_em.isoformat(), "ultimo_uso_em": a.ultimo_uso_em.isoformat()}
                      for a in dados.aparelhos],
        "email_pendente": ({"email": dados.email_pendente, "expira_em": dados.email_pendente_expira_em.isoformat()}
                           if dados.email_pendente and dados.email_pendente_expira_em else None),
        "troca_email_disponivel": _email_ligado(request),
        "exclusao": {"pode_excluir": not compartilhado,
                     "motivo": MENSAGEM_COMPARTILHADO if compartilhado else None,
                     "prazo_dias": servico.PRAZO_EXCLUSAO.days},
        "pode_exportar": ctx.papel == "dono",
    }


@router.patch("")
def alterar_nome(corpo: NomeIn, ctx: Ctx, db: Banco) -> dict:
    try:
        nome = servico.alterar_nome(db, ctx.user_id, corpo.nome)
        db.commit()
    except servico.DadosInvalidos as exc:
        db.rollback()
        raise _invalido(exc) from None
    log.info("conta: nome alterado user_id=%s", ctx.user_id, extra={"user_id": ctx.user_id})
    return {"nome": nome}


@router.post("/senha")
def trocar_senha(corpo: SenhaIn, request: Request, ctx: Ctx, db: Banco, agora: Agora):
    try:
        encerradas = servico.trocar_senha(db, ctx.user_id, ctx.sessao.sessao_id, corpo.senha_atual,
                                          corpo.senha_nova, _ip(request), agora=agora)
        db.commit()
    except senhas.SenhaInvalida as exc:
        db.rollback()
        raise HTTPException(422, {"code": "senha_invalida", "message": str(exc)}) from None
    except auth.Bloqueado as exc:
        db.rollback()
        return _bloqueado(exc)
    except servico.SenhaAtualIncorreta:
        db.commit()  # a tentativa errada fica gravada (conta para o bloqueio)
        raise _senha_atual_incorreta() from None
    log.info("conta: senha trocada user_id=%s", ctx.user_id, extra={"user_id": ctx.user_id})
    return {"outras_sessoes_encerradas": encerradas}


@router.post("/sessoes/encerrar-outras")
def encerrar_outras(ctx: Ctx, db: Banco, agora: Agora) -> dict:
    total = servico.encerrar_outras_sessoes(db, ctx.user_id, ctx.sessao.sessao_id, agora=agora)
    db.commit()
    log.info("conta: outras sessões encerradas user_id=%s total=%s", ctx.user_id, total,
             extra={"user_id": ctx.user_id})
    return {"encerradas": total}


@router.post("/sessoes/{sessao_id}/encerrar", status_code=204)
def encerrar_uma(sessao_id: int, ctx: Ctx, db: Banco, agora: Agora) -> Response:
    try:
        servico.encerrar_sessao(db, ctx.user_id, ctx.sessao.sessao_id, sessao_id, agora=agora)
        db.commit()
    except servico.SessaoAtual:
        db.rollback()
        raise HTTPException(422, {"code": "sessao_atual",
                                  "message": "Este é o aparelho que você está usando. Para sair dele, use Sair."}) from None
    except servico.SessaoNaoEncontrada:
        db.rollback()
        raise HTTPException(404, {"code": "nao_encontrado",
                                  "message": "Este aparelho já saiu da conta."}) from None
    log.info("conta: um aparelho encerrado user_id=%s", ctx.user_id, extra={"user_id": ctx.user_id})
    return Response(status_code=204)


@router.post("/email", status_code=202)
def pedir_troca_email(corpo: EmailIn, request: Request, ctx: Ctx, db: Banco, agora: Agora):
    if not _email_ligado(request):
        raise HTTPException(404, {"code": "recurso_desligado", "message": "Recurso indisponível."})
    try:
        enviou = servico.pedir_troca_email(db, ctx.user_id, corpo.email, corpo.senha_atual, _ip(request),
                                           agora=agora)
        db.commit()
    except servico.DadosInvalidos as exc:
        db.rollback()
        raise _invalido(exc) from None
    except servico.ContaDaEquipe:
        db.rollback()
        raise HTTPException(409, {"code": "conta_da_equipe", "message": (
            "Esta conta abre o painel da equipe, então o e-mail dela não muda por aqui. Tire a marca de "
            "equipe no servidor (desmarcar-equipe), troque o e-mail e marque de novo.")}) from None
    except auth.Bloqueado as exc:
        db.rollback()
        return _bloqueado(exc)
    except servico.SenhaAtualIncorreta:
        db.commit()
        raise _senha_atual_incorreta() from None
    except servico.MuitosPedidos as exc:
        db.rollback()
        return JSONResponse({"detail": {"code": "muitos_pedidos",
                                        "message": "Muitos pedidos de troca (até 3 por hora). "
                                                   f"Tente de novo {_daqui_a(exc.segundos)}."}},
                            status_code=429, headers={"Retry-After": str(exc.segundos)})
    log.info("conta: troca de e-mail pedida user_id=%s enfileirado=%s", ctx.user_id, "sim" if enviou else "nao",
             extra={"user_id": ctx.user_id})
    return {"message": MENSAGEM_TROCA, "email": corpo.email.strip(),
            "expira_em": (agora + servico.VALIDADE_TROCA_EMAIL).isoformat()}


@router.delete("/email", status_code=204)
def cancelar_troca_email(ctx: Ctx, db: Banco, agora: Agora) -> Response:
    servico.cancelar_troca_email(db, ctx.user_id, agora=agora)
    db.commit()
    return Response(status_code=204)


@router.post("/email/confirmar", status_code=204)
def confirmar_troca_email(corpo: TokenIn, db: Banco, agora: Agora) -> Response:
    try:
        user_id = servico.confirmar_troca_email(db, corpo.token, agora=agora)
        db.commit()
    except servico.LinkInvalido:
        db.rollback()
        raise HTTPException(400, {"code": "link_invalido", "message": MENSAGEM_LINK}) from None
    log.info("conta: e-mail trocado user_id=%s", user_id, extra={"user_id": user_id})
    return Response(status_code=204)


@router.get("/exportar")
def exportar(ctx: Ctx, db: Banco, agora: Agora):
    if ctx.papel != "dono":
        raise HTTPException(403, {"code": "sem_permissao",
                                  "message": "Esta conta não pode baixar a cópia dos dados."})
    with _trava_copia:
        ultima = _ultima_copia.get(ctx.user_id)
        if ultima is not None and agora - ultima < INTERVALO_EXPORTAR:
            espera = int((ultima + INTERVALO_EXPORTAR - agora).total_seconds()) + 1
            return JSONResponse({"detail": {"code": "muitos_pedidos",
                                            "message": "Você acabou de baixar uma cópia. "
                                                       f"Baixe outra {_daqui_a(espera)}."}},
                                status_code=429, headers={"Retry-After": str(espera)})
        _ultima_copia[ctx.user_id] = agora
    try:
        arquivo = exportacao_conta.gerar(db, user_id=ctx.user_id, workspace_id=ctx.workspace_id, papel=ctx.papel,
                                         agora=agora)
    finally:
        db.rollback()
    log.info("conta: cópia dos dados gerada user_id=%s", ctx.user_id, extra={"user_id": ctx.user_id})

    def _pedacos():
        try:
            while bloco := arquivo.read(256 * 1024):
                yield bloco
        finally:
            arquivo.close()

    nome = exportacao_conta.nome_do_arquivo(agora)
    return StreamingResponse(_pedacos(), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.post("/excluir")
def excluir(corpo: ExcluirIn, request: Request, response: Response, ctx: Ctx, db: Banco, agora: Agora):
    try:
        apagar_em = servico.pedir_exclusao(db, ctx.user_id, corpo.senha_atual, corpo.confirmacao, _ip(request),
                                           agora=agora)
        db.commit()
    except servico.DadosInvalidos as exc:
        db.rollback()
        raise _invalido(exc) from None
    except auth.Bloqueado as exc:
        db.rollback()
        return _bloqueado(exc)
    except servico.SenhaAtualIncorreta:
        db.commit()
        raise _senha_atual_incorreta() from None
    except servico.EspacoCompartilhado:
        db.rollback()
        raise HTTPException(409, {"code": "espaco_com_outras_pessoas", "message": MENSAGEM_COMPARTILHADO}) from None
    except servico.AssinaturaAberta:
        db.rollback()
        raise HTTPException(409, {"code": "assinatura_aberta", "message": MENSAGEM_ASSINATURA}) from None
    log.info("conta: exclusão pedida user_id=%s", ctx.user_id, extra={"user_id": ctx.user_id})
    response.delete_cookie(COOKIE_SESSAO, path="/api", httponly=True, samesite="lax",
                           secure=request.app.state.settings.APP_ENV == "prod")
    return {"apagar_em": apagar_em.isoformat()}
