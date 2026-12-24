"""Painel da equipe (/admin no front; docs/operacao/painel-admin.md). Formatos: frontend/src/api/admin.ts.

Acesso (services/equipe.py): marca de equipe dada só por comando + link enviado ao e-mail, válido
para a sessão que pediu. Quem não é da equipe recebe 404 em TODAS as rotas daqui.

GET    /admin/acesso                          {confirmado, vale_ate, email, email_ligado}
POST   /admin/acesso/link                     manda o link para o e-mail da conta. 202.
POST   /admin/acesso/confirmar                {token}: abre o painel nesta sessão por 12 h.
DELETE /admin/acesso                          sai do painel (a sessão do app continua).

Daqui para baixo, tudo exige a confirmação (403 confirmar_acesso):
GET    /admin/contadores                      números do menu: o que pede ação.
GET    /admin/chamados?estado=&pagina=        a fila (aberto) ou o histórico.
GET    /admin/chamados/{id}                   a conversa e o cartão da conta.
POST   /admin/chamados/{id}/respostas         {mensagem}: responde; avisa no sino e por e-mail.
POST   /admin/chamados/{id}/resolvido
GET    /admin/clientes?busca=&filtro=&pagina=
GET    /admin/clientes/{conta_id}
POST   /admin/clientes/{conta_id}/desbloquear
POST   /admin/clientes/{conta_id}/cancelar-exclusao
GET    /admin/cobranca · /admin/saude · /admin/numeros · /admin/registro?pagina=
GET    /admin/uso                             online agora, ativos, telas, quem parou, landing → assinatura.
GET    /admin/novidades · POST /admin/novidades {titulo, texto, link} · DELETE /admin/novidades/{id}

Não existe rota para ver dado de estoque de cliente, entrar como o cliente, apagar conta, trocar
senha ou dar a marca de equipe: isso fica fora do painel de propósito.
Abrir tela com dado de cliente e toda ação ficam em ``staff_log``, na mesma transação da ação.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import SessaoAtual, da_equipe, equipe_confirmada, relogio
from app.core.config import AppSettings
from app.db.base import get_db
from app.models import News
from app.models.suporte import TAMANHO_MENSAGEM
from app.services import cobranca, conta, equipe, notificacoes, painel, suporte, uso
from app.services.importacao import iso_utc

router = APIRouter(prefix="/admin", tags=["painel da equipe"])
log = logging.getLogger("agro_mro.painel")

DaEquipe = Annotated[SessaoAtual, Depends(da_equipe)]
Quem = Annotated[SessaoAtual, Depends(equipe_confirmada)]
Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]
Ident = Annotated[int, Path(ge=1, le=2_147_483_647)]
Pagina = Annotated[int, Query(ge=1, le=10_000)]


def _config(request: Request) -> AppSettings:
    return request.app.state.settings


def _fuso(request: Request) -> ZoneInfo:
    return ZoneInfo(_config(request).APP_DISPLAY_TIMEZONE)


def _hoje(request: Request, agora: datetime) -> date:
    return agora.astimezone(_fuso(request)).date()


def _nao_encontrado(mensagem: str) -> HTTPException:
    return HTTPException(404, {"code": "nao_encontrado", "message": mensagem})


def _lendo[T](db: Session, quem: SessaoAtual, acao: str, agora: datetime, ler: Callable[[], T], *,
              conta_id: int | None = None, item: int | None = None) -> T:
    """Lê e anota no registro quem leu. Se a leitura falhar, nada é anotado."""
    try:
        dados = ler()
    except painel.NaoEncontrado:
        db.rollback()
        raise _nao_encontrado("Cliente não encontrado.") from None
    except suporte.NaoEncontrado:
        db.rollback()
        raise _nao_encontrado("Chamado não encontrado.") from None
    if equipe.registrar_leitura(db, quem.user_id, quem.nome, acao, agora=agora, conta=conta_id, item=item):
        db.commit()
    else:
        db.rollback()
    return dados


def _feito(db: Session, quem: SessaoAtual, acao: str, agora: datetime, *, conta_id: int | None = None,
           item: int | None = None) -> None:
    """Grava a ação e o registro juntos."""
    equipe.registrar(db, quem.user_id, quem.nome, acao, agora=agora, conta=conta_id, item=item)
    db.commit()
    log.info("painel: %s user_id=%s conta=%s item=%s", acao, quem.user_id, conta_id, item,
             extra={"user_id": quem.user_id})


# --- acesso ---------------------------------------------------------------------------------------

class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=200)


@router.get("/acesso")
def acesso(request: Request, quem: DaEquipe, agora: Agora) -> dict[str, Any]:
    aberto = quem.painel_ate is not None and quem.painel_ate > agora
    return {"confirmado": aberto, "vale_ate": iso_utc(quem.painel_ate) if aberto else None, "nome": quem.nome,
            "email": conta.mascarar_email(quem.email), "email_ligado": _config(request).recuperar_senha_ativa()}


@router.post("/acesso/link", status_code=202)
def pedir_link(request: Request, quem: DaEquipe, db: Banco, agora: Agora) -> dict[str, Any]:
    if not _config(request).recuperar_senha_ativa():
        raise HTTPException(409, {"code": "email_desligado", "message": (
            "O envio de e-mail está desligado neste servidor, então não dá para confirmar o acesso.")})
    try:
        equipe.pedir_link(db, quem.user_id, quem.sessao_id, agora=agora)
    except equipe.MuitosPedidos as exc:
        db.rollback()
        minutos = -(-exc.espera_s // 60)
        raise HTTPException(429, {"code": "muitas_tentativas", "message": (
            f"Você pediu o link muitas vezes. Espere {minutos} min e tente de novo.")},
            headers={"Retry-After": str(exc.espera_s)}) from None
    db.commit()
    log.info("painel: link pedido user_id=%s", quem.user_id, extra={"user_id": quem.user_id})
    return {"email": conta.mascarar_email(quem.email),
            "minutos": int(equipe.VALIDADE_LINK.total_seconds() // 60)}


@router.post("/acesso/confirmar")
def confirmar(corpo: TokenIn, quem: DaEquipe, db: Banco, agora: Agora) -> dict[str, Any]:
    try:
        ate = equipe.confirmar(db, corpo.token, quem.user_id, quem.sessao_id, agora=agora)
    except equipe.LinkInvalido:
        db.rollback()
        raise HTTPException(400, {"code": "link_invalido", "message": (
            "Este link venceu, já foi usado ou foi trocado por um mais novo. Peça outro.")}) from None
    except equipe.OutroNavegador:
        db.rollback()
        log.warning("painel: link aberto em outra sessao user_id=%s", quem.user_id,
                    extra={"user_id": quem.user_id})
        raise HTTPException(409, {"code": "outro_navegador", "message": (
            "Abra o link no mesmo navegador em que você pediu, ou peça um novo aqui.")}) from None
    _feito(db, quem, "entrou", agora)
    return {"confirmado": True, "vale_ate": iso_utc(ate)}


@router.delete("/acesso", status_code=204)
def sair(quem: DaEquipe, db: Banco, agora: Agora) -> Response:
    if quem.painel_ate is not None:
        equipe.fechar(db, quem.sessao_id)
        _feito(db, quem, "saiu", agora)
    return Response(status_code=204)


# --- menu -----------------------------------------------------------------------------------------

@router.get("/contadores")
def contadores(request: Request, _quem: Quem, db: Banco, agora: Agora) -> dict[str, int]:
    s = _config(request)
    try:
        return painel.contadores(db, email_ligado=s.EMAIL_ATIVO, estado_dir=s.ESTADO_DIR, upload_dir=s.UPLOAD_DIR,
                                 agora=agora)
    finally:
        db.rollback()


# --- chamados -------------------------------------------------------------------------------------

class RespostaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mensagem: str = Field(max_length=TAMANHO_MENSAGEM)


@router.get("/chamados")
def listar_chamados(request: Request, quem: Quem, db: Banco, agora: Agora,
                    estado: Literal["aberto", "respondido", "resolvido"] = "aberto",
                    pagina: Pagina = 1) -> dict[str, Any]:
    return _lendo(db, quem, "viu_chamados", agora, lambda: painel.listar_chamados(
        db, estado=estado, pagina=pagina, agora=agora, fuso=_fuso(request)))


def _chamado(request: Request, db: Session, chamado_id: int, agora: datetime) -> dict[str, Any]:
    return painel.ler_chamado(db, chamado_id, agora=agora, fuso=_fuso(request))


@router.get("/chamados/{chamado_id}")
def ler_chamado(chamado_id: Ident, request: Request, quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    try:
        dados = _chamado(request, db, chamado_id, agora)
    except suporte.NaoEncontrado:
        db.rollback()
        raise _nao_encontrado("Chamado não encontrado.") from None
    return _lendo(db, quem, "viu_chamado", agora, lambda: dados, conta_id=dados["conta_id"], item=chamado_id)


@router.post("/chamados/{chamado_id}/respostas")
def responder(chamado_id: Ident, corpo: RespostaIn, request: Request, quem: Quem, db: Banco,
              agora: Agora) -> dict[str, Any]:
    try:
        t = suporte.responder(db, chamado_id, texto=corpo.mensagem, por_email=_config(request).EMAIL_ATIVO, agora=agora)
    except suporte.NaoEncontrado:
        db.rollback()
        raise _nao_encontrado("Chamado não encontrado.") from None
    except suporte.EntradaInvalida as exc:
        db.rollback()
        raise HTTPException(422, {"code": "validacao", "message": str(exc)}) from None
    _feito(db, quem, "respondeu_chamado", agora, conta_id=t.workspace_id, item=chamado_id)
    return _chamado(request, db, chamado_id, agora)


@router.post("/chamados/{chamado_id}/resolvido")
def resolver(chamado_id: Ident, request: Request, quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    try:
        t = suporte.resolver_pela_equipe(db, chamado_id, agora=agora)
    except suporte.NaoEncontrado:
        db.rollback()
        raise _nao_encontrado("Chamado não encontrado.") from None
    _feito(db, quem, "resolveu_chamado", agora, conta_id=t.workspace_id, item=chamado_id)
    return _chamado(request, db, chamado_id, agora)


# --- clientes -------------------------------------------------------------------------------------

@router.get("/clientes")
def listar_clientes(quem: Quem, db: Banco, agora: Agora,
                    busca: Annotated[str, Query(max_length=120)] = "",
                    filtro: Literal["todos", "demonstracao", "ativo", "somente_leitura", "bloqueado",
                                    "exclusao_pedida"] = "todos",
                    pagina: Pagina = 1) -> dict[str, Any]:
    return _lendo(db, quem, "viu_clientes", agora, lambda: painel.listar_clientes(
        db, busca=busca, filtro=filtro, pagina=pagina))


@router.get("/clientes/{conta_id}")
def ler_cliente(conta_id: Ident, quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    return _lendo(db, quem, "viu_cliente", agora, lambda: painel.ler_cliente(db, conta_id), conta_id=conta_id)


@router.post("/clientes/{conta_id}/desbloquear")
def desbloquear(conta_id: Ident, request: Request, quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    """Tira o bloqueio por estorno ou contestação; o plano volta ao que as faturas dizem."""
    if cobranca.desbloquear(db, conta_id, hoje=_hoje(request, agora)) is None:
        db.rollback()
        try:
            painel.cartao(db, conta_id)
        except painel.NaoEncontrado:
            raise _nao_encontrado("Cliente não encontrado.") from None
        finally:
            db.rollback()
        raise HTTPException(409, {"code": "nao_bloqueada", "message": "Esta conta não está bloqueada."})
    _feito(db, quem, "desbloqueou_conta", agora, conta_id=conta_id)
    return painel.ler_cliente(db, conta_id)


@router.post("/clientes/{conta_id}/cancelar-exclusao")
def cancelar_exclusao(conta_id: Ident, quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    """A conta volta a entrar. Só antes de ela ser apagada (15 dias depois do pedido)."""
    try:
        dono = painel.dono_com_exclusao(db, conta_id)
    except painel.NaoEncontrado:
        db.rollback()
        raise _nao_encontrado("Cliente não encontrado.") from None
    if dono is None or not conta.cancelar_exclusao(db, dono):
        db.rollback()
        raise HTTPException(409, {"code": "sem_exclusao", "message": "Esta conta não tem exclusão pedida."})
    _feito(db, quem, "cancelou_exclusao", agora, conta_id=conta_id)
    return painel.ler_cliente(db, conta_id)


# --- cobrança, saúde, números e registro ----------------------------------------------------------

@router.get("/cobranca")
def ler_cobranca(request: Request, quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    s = _config(request)
    dados = _lendo(db, quem, "viu_cobranca", agora, lambda: painel.cobranca(db, hoje=_hoje(request, agora)))
    # No sandbox do Asaas o dinheiro é de mentira: a tela avisa.
    return {**dados, "ligada": s.cobranca_ativa(), "de_teste": s.cobranca_ativa() and s.ASAAS_AMBIENTE == "sandbox"}


@router.get("/saude")
def ler_saude(request: Request, _quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    s = _config(request)
    try:
        return painel.saude(db, email_ligado=s.EMAIL_ATIVO, estado_dir=s.ESTADO_DIR, upload_dir=s.UPLOAD_DIR,
                            agora=agora)
    finally:
        db.rollback()


@router.get("/numeros")
def ler_numeros(request: Request, _quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    try:
        return painel.numeros(db, hoje=_hoje(request, agora), fuso=_fuso(request))
    finally:
        db.rollback()


@router.get("/uso")
def ler_uso(request: Request, quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    # Mostra nome e e-mail de clientes (online e quem parou): fica no registro, como Clientes.
    return _lendo(db, quem, "viu_uso", agora, lambda: uso.resumo(db, agora=agora, fuso=_fuso(request)))


@router.get("/registro")
def ler_registro(_quem: Quem, db: Banco, pagina: Pagina = 1) -> dict[str, Any]:
    try:
        return painel.ler_registro(db, pagina=pagina)
    finally:
        db.rollback()


# --- novidades ------------------------------------------------------------------------------------

class NovidadeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titulo: str = Field(max_length=1000)
    texto: str = Field(max_length=5000)
    link: str | None = Field(default=None, max_length=1000)


def _novidade(n: News) -> dict[str, Any]:
    return {"id": n.id, "titulo": n.title, "texto": n.body, "link": n.link, "publicada_em": iso_utc(n.published_at)}


@router.get("/novidades")
def listar_novidades(_quem: Quem, db: Banco) -> dict[str, Any]:
    try:
        return {"itens": [_novidade(n) for n in notificacoes.listar_novidades_publicadas(db)]}
    finally:
        db.rollback()


@router.post("/novidades", status_code=201)
def publicar_novidade(corpo: NovidadeIn, quem: Quem, db: Banco, agora: Agora) -> dict[str, Any]:
    try:
        n = notificacoes.publicar_novidade(db, titulo=corpo.titulo, texto=corpo.texto, link=corpo.link, agora=agora)
    except notificacoes.EntradaInvalida as exc:
        db.rollback()
        raise HTTPException(422, {"code": "validacao", "message": str(exc)}) from None
    dados = _novidade(n)
    _feito(db, quem, "publicou_novidade", agora, item=n.id)
    return dados


@router.delete("/novidades/{novidade_id}", status_code=204)
def remover_novidade(novidade_id: Ident, quem: Quem, db: Banco, agora: Agora) -> Response:
    try:
        notificacoes.remover_novidade(db, novidade_id, agora=agora)
    except notificacoes.NaoEncontrada:
        db.rollback()
        raise _nao_encontrado("Novidade não encontrada. Talvez já tenha sido tirada do sino.") from None
    _feito(db, quem, "removeu_novidade", agora, item=novidade_id)
    return Response(status_code=204)
