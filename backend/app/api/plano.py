"""Tela Seu plano e a assinatura pelo Asaas (formato de frontend/src/api/tipos.ts → ResumoPlano).

  GET  /api/v1/plano                       estado, uso, preço, limites, assinatura e faturas
  POST /api/v1/plano/assinatura            {documento}  → {url_pagamento}  (só o dono)
  POST /api/v1/plano/assinatura/cancelar   → {ativo_ate}                   (só o dono)

Erros: 400 documento_invalido; 403 so_o_dono; 409 cobranca_desligada, ja_assinante,
sem_assinatura, conta_bloqueada; 502 cobranca_recusada; 503 cobranca_incerta (o Asaas não
respondeu: nada de nova tentativa automática; a próxima tentativa do cliente retoma sem duplicar).
Lê e escreve só no espaço da sessão. O estado do plano nunca vem do front.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Contexto, relogio, workspace_atual
from app.db.base import get_db
from app.models import Material, MaterialMasterData, Subscription, SubscriptionInvoice
from app.services import asaas, cobranca
from app.services.plano import resumo_do_plano

router = APIRouter(tags=["plano"])
log = logging.getLogger("agro_mro.cobranca")

Ctx = Annotated[Contexto, Depends(workspace_atual)]
Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]

MENSAGEM_INCERTA = ("Não conseguimos confirmar com o sistema de pagamento. Tente de novo em alguns minutos: "
                    "nada será cobrado em dobro.")


def cliente_asaas(request: Request) -> asaas.ClienteAsaas:
    falso = getattr(request.app.state, "cliente_asaas", None)
    if falso is not None:
        return falso
    s = request.app.state.settings
    assert s.ASAAS_API_KEY is not None
    return asaas.ClienteAsaasHttp(s.ASAAS_API_KEY.get_secret_value().strip(), ambiente=s.ASAAS_AMBIENTE)


def hoje_local(request: Request, agora: datetime):  # noqa: ANN201
    return agora.astimezone(ZoneInfo(request.app.state.settings.APP_DISPLAY_TIMEZONE)).date()


def _assinatura(db: Session, ws: int) -> tuple[dict | None, list[dict]]:
    sub = cobranca.assinatura_atual(db, ws)
    sub_dict = None
    if sub is not None:
        para_pagar = cobranca.fatura_para_pagar(db, sub)
        pendentes = [f.due_date for f in cobranca.faturas(db, sub.id) if f.status == "pendente"]
        sub_dict = {
            "estado": sub.status,
            "documento": sub.document_masked,
            "valor": str(sub.value),
            "assinante_desde": sub.first_paid_at.isoformat() if sub.first_paid_at else None,
            "ativo_ate": sub.active_until.isoformat() if sub.active_until else None,
            "proxima_cobranca": min(pendentes).isoformat() if pendentes else None,
            "pagar_url": para_pagar.invoice_url if para_pagar else None,
        }
    linhas = db.scalars(select(SubscriptionInvoice)
                        .join(Subscription, Subscription.id == SubscriptionInvoice.subscription_id)
                        .where(SubscriptionInvoice.workspace_id == ws, Subscription.workspace_id == ws,
                               SubscriptionInvoice.status != "removida")
                        .order_by(SubscriptionInvoice.due_date.desc(), SubscriptionInvoice.id.desc()).limit(24))
    lista = [{"id": f.id, "vencimento": f.due_date.isoformat(), "valor": str(f.value), "forma": f.billing_type,
              "situacao": f.status, "pago_em": f.paid_on.isoformat() if f.paid_on else None,
              "url": f.invoice_url if f.status in ("pendente", "vencida") else None} for f in linhas]
    return sub_dict, lista


@router.get("/plano")
def plano(request: Request, contexto: Ctx, db: Banco) -> dict:
    ws = contexto.workspace_id
    try:
        posicoes = db.scalar(select(func.count()).select_from(Material).where(Material.workspace_id == ws)) or 0
        com_md = db.scalar(select(func.count()).select_from(MaterialMasterData)
                           .where(MaterialMasterData.workspace_id == ws)) or 0
        assinatura, faturas = _assinatura(db, ws)
    finally:
        db.rollback()
    resumo = resumo_do_plano(contexto.plan_state, posicoes, com_md,
                             cobranca_ativa=request.app.state.settings.cobranca_ativa())
    return {**resumo, "assinatura": assinatura, "faturas": faturas}


class AssinarIn(BaseModel):
    documento: str = Field(min_length=1, max_length=30)


def _conferir_dono(request: Request, contexto: Contexto) -> None:
    if contexto.papel != "dono":
        raise HTTPException(403, {"code": "so_o_dono", "message": "Só o dono da conta cuida da assinatura."})
    if contexto.plan_state == "bloqueado":
        raise HTTPException(409, {"code": "conta_bloqueada",
                                  "message": "Seu acesso está bloqueado. Fale com o suporte para liberar."})
    if not request.app.state.settings.cobranca_ativa():
        raise HTTPException(409, {"code": "cobranca_desligada",
                                  "message": "A assinatura pelo sistema ainda não está disponível."})


@router.post("/plano/assinatura")
def assinar(corpo: AssinarIn, request: Request, contexto: Ctx, db: Banco, agora: Agora) -> dict:
    _conferir_dono(request, contexto)
    try:
        r = cobranca.assinar(db, cliente_asaas(request), ws_id=contexto.workspace_id, user_id=contexto.user_id,
                             documento=corpo.documento, hoje=hoje_local(request, agora))
    except cobranca.DocumentoInvalido:
        db.rollback()
        raise HTTPException(400, {"code": "documento_invalido",
                                  "message": "Confira o CPF ou CNPJ: os dígitos não batem."}) from None
    except cobranca.JaAssinante:
        raise HTTPException(409, {"code": "ja_assinante", "message": "Sua assinatura já está ativa."}) from None
    except cobranca.CobrancaIncerta:
        log.warning("cobranca: assinar sem resposta do Asaas workspace_id=%s", contexto.workspace_id)
        raise HTTPException(503, {"code": "cobranca_incerta", "message": MENSAGEM_INCERTA}) from None
    except cobranca.CobrancaRecusada as exc:
        log.warning("cobranca: Asaas recusou assinar workspace_id=%s codigos=%s", contexto.workspace_id,
                    ",".join(exc.codigos))
        raise HTTPException(502, {"code": "cobranca_recusada",
                                  "message": "O sistema de pagamento recusou o pedido. Confira o CPF ou CNPJ "
                                             "ou fale com o suporte."}) from None
    log.info("cobranca: assinatura pedida workspace_id=%s", contexto.workspace_id)
    return {"url_pagamento": r.url_pagamento}


@router.post("/plano/assinatura/cancelar")
def cancelar(request: Request, contexto: Ctx, db: Banco, agora: Agora) -> dict:
    _conferir_dono(request, contexto)
    try:
        ate = cobranca.cancelar(db, cliente_asaas(request), ws_id=contexto.workspace_id, agora=agora,
                                hoje=hoje_local(request, agora))
    except cobranca.SemAssinatura:
        db.rollback()
        raise HTTPException(409, {"code": "sem_assinatura", "message": "Não há assinatura para cancelar."}) from None
    except cobranca.CobrancaIncerta:
        log.warning("cobranca: cancelar sem resposta do Asaas workspace_id=%s", contexto.workspace_id)
        raise HTTPException(503, {"code": "cobranca_incerta", "message": MENSAGEM_INCERTA}) from None
    except cobranca.CobrancaRecusada as exc:
        log.warning("cobranca: Asaas recusou cancelar workspace_id=%s codigos=%s", contexto.workspace_id,
                    ",".join(exc.codigos))
        raise HTTPException(502, {"code": "cobranca_recusada",
                                  "message": "O sistema de pagamento recusou o cancelamento. Fale com o suporte."}) from None
    log.info("cobranca: assinatura cancelada workspace_id=%s", contexto.workspace_id)
    return {"ativo_ate": ate.isoformat() if ate else None}
