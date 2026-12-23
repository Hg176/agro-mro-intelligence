"""Assinatura pelo Asaas: assinar, cancelar, webhook e o estado do plano (CONTEXTO §16.1).

Regras (decisões do Hugo, 22/12/2026):
- O cliente informa CPF ou CNPJ (para a nota) e paga na página da fatura do Asaas (Pix, boleto ou
  cartão). Nenhum dado de cartão passa por aqui.
- O plano libera quando o pagamento é CONFIRMADO (PAYMENT_CONFIRMED ou PAYMENT_RECEIVED), não
  quando o dinheiro fica disponível (no cartão são ~32 dias).
- Fatura vencida: somente leitura. Volta a ativo só quando não sobra nenhuma vencida (duas
  vencidas: precisa pagar as duas).
- Estorno ou contestação no cartão (PAYMENT_REFUNDED, PAYMENT_CHARGEBACK_REQUESTED,
  PAYMENT_CHARGEBACK_DISPUTE): bloqueado, desbloqueio manual (comando desbloquear-conta).
- Cancelar: o plano segue ativo até o fim do período pago (vencimento da última fatura paga + 1
  mês) e depois fica em somente leitura, sem prazo. A virada acontece no comando diário
  (limpar-demos) e a cada evento.
- O estado só muda pelo webhook validado ou por estas funções no servidor, nunca pelo front.
- Eventos de uma assinatura que não é a atual do espaço não mexem no estado (o bug do laboratório:
  evento de assinatura antiga rebaixava o cliente).
- Chamada ao Asaas sem resposta (AsaasIncerto): nada de nova tentativa automática. A linha fica
  ``criando`` e a próxima tentativa do cliente procura no Asaas pela referência antes de criar.
- Espaço apagado (exclusão da conta, limpeza da demonstração, ``apagar-espaco``): as faturas pagas
  ou estornadas viram ``payment_records`` antes de sumirem, guardadas 5 anos (decisão do Hugo,
  12/12/2026: "pagamentos/NF 5 anos"); a tarefa diária apaga as vencidas.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import PaymentRecord, PaymentWebhookEvent, Subscription, SubscriptionInvoice, User, Workspace
from app.models.cobranca import ESTADOS_GUARDADOS
from app.services import asaas
from app.services.plano import PRECO_INTELLIGENCE

DESCRICAO = "Agro MRO Intelligence - plano mensal"
ANOS_GUARDADOS = 5
EVENTOS_PAGO = frozenset({"PAYMENT_CONFIRMED", "PAYMENT_RECEIVED"})
EVENTOS_BLOQUEIO = frozenset({"PAYMENT_REFUNDED", "PAYMENT_CHARGEBACK_REQUESTED", "PAYMENT_CHARGEBACK_DISPUTE"})
EVENTOS_FIM_ASSINATURA = frozenset({"SUBSCRIPTION_DELETED", "SUBSCRIPTION_INACTIVATED"})
_STATUS_DO_ASAAS = {
    "PENDING": "pendente", "AWAITING_RISK_ANALYSIS": "pendente", "AUTHORIZED": "pendente",
    "CONFIRMED": "paga", "RECEIVED": "paga", "RECEIVED_IN_CASH": "paga",
    "OVERDUE": "vencida",
    "REFUNDED": "estornada", "REFUND_REQUESTED": "estornada", "REFUND_IN_PROGRESS": "estornada",
    "CHARGEBACK_REQUESTED": "estornada", "CHARGEBACK_DISPUTE": "estornada",
    "AWAITING_CHARGEBACK_REVERSAL": "estornada",
}


class DocumentoInvalido(ValueError):
    pass


class JaAssinante(Exception):
    pass


class SemAssinatura(Exception):
    pass


class CobrancaIncerta(Exception):
    """O Asaas não respondeu: pode ter feito ou não. Nada de nova tentativa automática."""


class CobrancaRecusada(Exception):
    def __init__(self, codigos: list[str]) -> None:
        super().__init__(",".join(codigos))
        self.codigos = codigos


# --- CPF / CNPJ ---------------------------------------------------------------------------------

def _digitos_cpf_ok(d: str) -> bool:
    if len(set(d)) == 1:
        return False
    for n in (9, 10):
        soma = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if (soma * 10 % 11) % 10 != int(d[n]):
            return False
    return True


def _digitos_cnpj_ok(d: str) -> bool:
    if len(set(d)) == 1:
        return False
    pesos = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    for n in (12, 13):
        p = pesos if n == 12 else [6, *pesos]
        resto = sum(int(d[i]) * p[i] for i in range(n)) % 11
        if (0 if resto < 2 else 11 - resto) != int(d[n]):
            return False
    return True


def validar_documento(texto: str) -> tuple[str, str]:
    """Devolve (só dígitos, mascarado). Com ou sem pontos. Erro: DocumentoInvalido."""
    if not isinstance(texto, str) or len(texto) > 30:
        raise DocumentoInvalido()
    d = "".join(c for c in texto if c.isdigit())
    if len(d) == 11 and _digitos_cpf_ok(d):
        return d, f"***.{d[3:6]}.{d[6:9]}-**"
    if len(d) == 14 and _digitos_cnpj_ok(d):
        return d, f"**.{d[2:5]}.{d[5:8]}/{d[8:12]}-**"
    raise DocumentoInvalido()


# --- datas ----------------------------------------------------------------------------------------

def mais_um_mes(d: date) -> date:
    ano, mes = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def mais_anos(d: date, anos: int) -> date:
    """29/02 cai em 28/02 quando o ano de destino não é bissexto."""
    ano = d.year + anos
    return date(ano, d.month, min(d.day, calendar.monthrange(ano, d.month)[1]))


def _data(valor: object) -> date | None:
    if not isinstance(valor, str):
        return None
    try:
        return date.fromisoformat(valor[:10])
    except ValueError:
        return None


def _valor(valor: object) -> Decimal | None:
    try:
        v = Decimal(str(valor)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    return v if v.is_finite() and v >= 0 else None


# --- consultas ------------------------------------------------------------------------------------

def assinatura_aberta(db: Session, ws: int) -> Subscription | None:
    return db.scalar(select(Subscription).where(Subscription.workspace_id == ws, Subscription.status != "cancelada"))


def assinatura_atual(db: Session, ws: int) -> Subscription | None:
    """A aberta; sem ela, a última cancelada (para o período pago que ainda vale)."""
    return assinatura_aberta(db, ws) or db.scalar(
        select(Subscription).where(Subscription.workspace_id == ws).order_by(Subscription.id.desc()).limit(1))


def faturas(db: Session, sub_id: int) -> list[SubscriptionInvoice]:
    return list(db.scalars(select(SubscriptionInvoice).where(SubscriptionInvoice.subscription_id == sub_id)
                           .order_by(SubscriptionInvoice.due_date.desc(), SubscriptionInvoice.id.desc())))


def fatura_para_pagar(db: Session, sub: Subscription) -> SubscriptionInvoice | None:
    """A vencida mais antiga; sem vencida, a pendente mais antiga."""
    em_aberto = [f for f in faturas(db, sub.id) if f.status in ("vencida", "pendente") and f.invoice_url]
    em_aberto.sort(key=lambda f: (f.status != "vencida", f.due_date))
    return em_aberto[0] if em_aberto else None


def pago_ate(db: Session, sub: Subscription) -> date | None:
    pagas = [f.due_date for f in faturas(db, sub.id) if f.status == "paga"]
    return mais_um_mes(max(pagas)) if pagas else None


# --- estado do plano ------------------------------------------------------------------------------

def recalcular_estado(db: Session, ws_id: int, *, hoje: date) -> str:
    """Estado do plano a partir da assinatura atual e das faturas dela. Bloqueado só sai à mão.
    Sem assinatura paga nenhuma vez (ex.: demonstração que ainda não pagou), o estado fica como está."""
    ws = db.scalar(select(Workspace).where(Workspace.id == ws_id).with_for_update())
    assert ws is not None
    if ws.plan_state == "bloqueado":
        return ws.plan_state
    sub = assinatura_atual(db, ws_id)
    if sub is None or sub.first_paid_at is None:
        return ws.plan_state
    lista = faturas(db, sub.id)
    vencida = any(f.status == "vencida" for f in lista)
    if vencida:
        novo = "somente_leitura"
    elif sub.status == "ativa":
        novo = "ativo"
    else:  # cancelada: vale até o fim do período pago
        novo = "ativo" if sub.active_until is not None and hoje < sub.active_until else "somente_leitura"
    ws.plan_state = novo
    return novo


def _marcar_cancelada(db: Session, sub: Subscription, *, agora: datetime) -> None:
    sub.status = "cancelada"
    sub.canceled_at = sub.canceled_at or agora
    sub.active_until = pago_ate(db, sub)
    # O Asaas apaga as pendentes e vencidas ao remover a assinatura; as pagas ficam.
    db.execute(update(SubscriptionInvoice)
               .where(SubscriptionInvoice.subscription_id == sub.id,
                      SubscriptionInvoice.status.in_(("pendente", "vencida")))
               .values(status="removida"))


def _gravar_fatura(db: Session, sub: Subscription, p: dict[str, Any], status: str | None) -> SubscriptionInvoice | None:
    pid = p.get("id")
    if not isinstance(pid, str) or not pid:
        return None
    fatura = db.scalar(select(SubscriptionInvoice).where(SubscriptionInvoice.gateway_payment_id == pid)
                       .with_for_update())
    valor = _valor(p.get("value"))
    vencimento = _data(p.get("dueDate"))
    novo_status = status or _STATUS_DO_ASAAS.get(str(p.get("status")), "pendente")
    if fatura is None:
        if valor is None or vencimento is None:
            return None
        fatura = SubscriptionInvoice(workspace_id=sub.workspace_id, subscription_id=sub.id, gateway_payment_id=pid,
                                     value=valor, due_date=vencimento, status=novo_status)
        db.add(fatura)
    else:
        if fatura.subscription_id != sub.id:
            return None
        fatura.status = novo_status
        if valor is not None:
            fatura.value = valor
        if vencimento is not None:
            fatura.due_date = vencimento
    tipo = p.get("billingType")
    if isinstance(tipo, str) and tipo in ("PIX", "BOLETO", "CREDIT_CARD", "DEBIT_CARD", "UNDEFINED"):
        fatura.billing_type = tipo
    url = asaas.url_da_fatura_segura(p.get("invoiceUrl"))
    if url:
        fatura.invoice_url = url
    if novo_status == "paga":
        fatura.paid_on = _data(p.get("paymentDate")) or _data(p.get("confirmedDate")) or fatura.paid_on
    db.flush()
    return fatura


# --- assinar e cancelar ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ResultadoAssinar:
    url_pagamento: str | None


def _sincronizar_cobrancas(db: Session, cliente: asaas.ClienteAsaas, sub: Subscription) -> None:
    assert sub.gateway_subscription_id is not None
    for p in cliente.cobrancas_da_assinatura(sub.gateway_subscription_id):
        if isinstance(p, dict):
            _gravar_fatura(db, sub, p, None)


def assinar(db: Session, cliente: asaas.ClienteAsaas, *, ws_id: int, user_id: int, documento: str,
            hoje: date) -> ResultadoAssinar:
    """Cria (ou retoma) a assinatura e devolve a página da fatura para pagar.
    Faz commit a cada passo que conversa com o Asaas: o que foi feito lá fica registrado aqui.
    Erros: DocumentoInvalido, JaAssinante, CobrancaIncerta, CobrancaRecusada."""
    digitos, mascarado = validar_documento(documento)
    db.scalar(select(Workspace.id).where(Workspace.id == ws_id).with_for_update())  # um pedido por vez
    sub = assinatura_aberta(db, ws_id)
    if sub is not None and sub.status in ("aguardando_pagamento", "ativa"):
        fatura = fatura_para_pagar(db, sub)
        if fatura is None and sub.status == "ativa":
            db.rollback()
            raise JaAssinante()
        if fatura is None and sub.gateway_subscription_id is not None:
            try:  # só leitura no Asaas: a primeira fatura ainda não tinha chegado aqui
                _sincronizar_cobrancas(db, cliente, sub)
                db.commit()
            except (asaas.AsaasIncerto, asaas.AsaasRecusou):
                db.rollback()
                raise CobrancaIncerta() from None
            fatura = fatura_para_pagar(db, sub)
        url = fatura.invoice_url if fatura else None
        db.rollback()
        return ResultadoAssinar(url)
    usuario = db.get(User, user_id)
    assert usuario is not None
    if sub is None:
        sub = Subscription(workspace_id=ws_id, external_reference=f"pendente-{ws_id}-{hoje.isoformat()}",
                           status="criando", value=PRECO_INTELLIGENCE, document_masked=mascarado,
                           created_by=user_id)
        db.add(sub)
        db.flush()
        sub.external_reference = f"ws{ws_id}-a{sub.id}"
        db.commit()
        retomando = False
    else:  # "criando": uma tentativa anterior ficou sem resposta do Asaas
        sub.document_masked = mascarado
        db.commit()
        retomando = True
    ref = sub.external_reference
    try:
        if sub.customer_id is None:
            achados = cliente.buscar_clientes(referencia=ref) if retomando else []
            criado = achados[0] if achados else cliente.criar_cliente(
                nome=usuario.name, documento=digitos, email=usuario.email, referencia=ref)
            sub.customer_id = str(criado["id"])
            db.commit()
        if sub.gateway_subscription_id is None:
            achadas = cliente.buscar_assinaturas(referencia=ref) if retomando else []
            nova = achadas[0] if achadas else cliente.criar_assinatura(
                cliente=sub.customer_id, valor=str(PRECO_INTELLIGENCE), vencimento=hoje.isoformat(),
                descricao=DESCRICAO, referencia=ref)
            sub.gateway_subscription_id = str(nova["id"])
            sub.status = "aguardando_pagamento"
            db.commit()
        _sincronizar_cobrancas(db, cliente, sub)
        db.commit()
    except asaas.AsaasIncerto:
        db.rollback()
        raise CobrancaIncerta() from None
    except asaas.AsaasRecusou as exc:
        db.rollback()
        sub = db.get(Subscription, sub.id)
        if sub is not None and sub.gateway_subscription_id is None:
            db.delete(sub)  # nada foi criado no Asaas além, talvez, do cliente: pode recomeçar
            db.commit()
        raise CobrancaRecusada(exc.codigos) from None
    except (KeyError, TypeError):
        db.rollback()
        raise CobrancaIncerta() from None
    fatura = fatura_para_pagar(db, sub)
    db.rollback()
    return ResultadoAssinar(fatura.invoice_url if fatura else None)


def cancelar(db: Session, cliente: asaas.ClienteAsaas, *, ws_id: int, agora: datetime, hoje: date) -> date | None:
    """Remove a assinatura no Asaas e devolve até quando o plano fica ativo (None = nada pago).
    Erros: SemAssinatura, CobrancaIncerta (o webhook SUBSCRIPTION_DELETED acerta depois se o
    Asaas tiver removido), CobrancaRecusada."""
    db.scalar(select(Workspace.id).where(Workspace.id == ws_id).with_for_update())
    sub = assinatura_aberta(db, ws_id)
    if sub is None:
        raise SemAssinatura()
    if sub.gateway_subscription_id is not None:
        try:
            cliente.remover_assinatura(sub.gateway_subscription_id)
        except asaas.AsaasIncerto:
            db.rollback()
            raise CobrancaIncerta() from None
        except asaas.AsaasRecusou as exc:
            if exc.status != 404:  # 404: já não existe lá; segue e cancela aqui
                db.rollback()
                raise CobrancaRecusada(exc.codigos) from None
    _marcar_cancelada(db, sub, agora=agora)
    recalcular_estado(db, ws_id, hoje=hoje)
    ate = sub.active_until
    db.commit()
    return ate


# --- webhook --------------------------------------------------------------------------------------

def processar_evento(db: Session, corpo: dict[str, Any], *, agora: datetime, hoje: date) -> str:
    """Aplica um evento do Asaas. Não faz commit (quem chama faz, e só então responde 200).
    Devolve o resultado gravado: aplicado, repetido, ignorado_evento ou ignorado_desconhecida."""
    evento_id, evento = corpo.get("id"), corpo.get("event")
    if not isinstance(evento_id, str) or not isinstance(evento, str) or not evento_id or len(evento_id) > 200:
        return "ignorado_evento"
    pagamento = corpo.get("payment") if isinstance(corpo.get("payment"), dict) else None
    assinatura = corpo.get("subscription") if isinstance(corpo.get("subscription"), dict) else None
    pid = pagamento.get("id") if pagamento else None
    sid = pagamento.get("subscription") if pagamento else (assinatura.get("id") if assinatura else None)
    novo = db.scalar(insert(PaymentWebhookEvent)
                     .values(gateway_event_id=evento_id, event=evento[:80],
                             gateway_payment_id=pid if isinstance(pid, str) else None,
                             gateway_subscription_id=sid if isinstance(sid, str) else None,
                             result="recebido", received_at=agora)
                     .on_conflict_do_nothing(index_elements=["gateway_event_id"])
                     .returning(PaymentWebhookEvent.id))
    if novo is None:
        return "repetido"
    resultado = _aplicar(db, evento, pagamento, assinatura, sid, agora=agora, hoje=hoje)
    db.execute(update(PaymentWebhookEvent).where(PaymentWebhookEvent.id == novo).values(result=resultado))
    return resultado


def _assinatura_do_evento(db: Session, sid: object, assinatura: dict[str, Any] | None) -> Subscription | None:
    sub = None
    if isinstance(sid, str) and sid:
        sub = db.scalar(select(Subscription).where(Subscription.gateway_subscription_id == sid).with_for_update())
    if sub is None and assinatura is not None:
        ref = assinatura.get("externalReference")
        if isinstance(ref, str) and ref:
            sub = db.scalar(select(Subscription).where(Subscription.external_reference == ref,
                                                       Subscription.status == "criando").with_for_update())
            if sub is not None and isinstance(sid, str) and sid:
                # A resposta da criação se perdeu, mas o evento conta qual é: liga as duas.
                sub.gateway_subscription_id = sid
                sub.status = "aguardando_pagamento"
                if isinstance(assinatura.get("customer"), str):
                    sub.customer_id = sub.customer_id or assinatura["customer"]
    return sub


def _aplicar(db: Session, evento: str, pagamento: dict[str, Any] | None, assinatura: dict[str, Any] | None,
             sid: object, *, agora: datetime, hoje: date) -> str:
    if not (evento.startswith("PAYMENT_") or evento.startswith("SUBSCRIPTION_")):
        return "ignorado_evento"
    sub = _assinatura_do_evento(db, sid, assinatura)
    if sub is None:
        return "ignorado_desconhecida"
    ws = sub.workspace_id
    if evento.startswith("SUBSCRIPTION_"):
        if evento in EVENTOS_FIM_ASSINATURA and sub.status != "cancelada":
            _marcar_cancelada(db, sub, agora=agora)
        recalcular_estado(db, ws, hoje=hoje)
        return "aplicado"
    if pagamento is None:
        return "ignorado_evento"
    status = ("paga" if evento in EVENTOS_PAGO else "vencida" if evento == "PAYMENT_OVERDUE"
              else "removida" if evento == "PAYMENT_DELETED" else "estornada" if evento in EVENTOS_BLOQUEIO
              else None)
    fatura = _gravar_fatura(db, sub, pagamento, status)
    if fatura is None:
        return "ignorado_evento"
    from app.services import notificacoes  # aviso no sino: fatura vencida ou paga (chave única por fatura)

    notificacoes.avisar_fatura(db, ws, fatura, agora=agora)
    if fatura.status == "paga" and sub.first_paid_at is None:
        sub.first_paid_at = fatura.paid_on or hoje
    if fatura.status == "paga" and sub.status in ("criando", "aguardando_pagamento"):
        sub.status = "ativa"
    if evento in EVENTOS_BLOQUEIO:
        trava = db.scalar(select(Workspace).where(Workspace.id == ws).with_for_update())
        assert trava is not None
        trava.plan_state = "bloqueado"
        return "aplicado"
    recalcular_estado(db, ws, hoje=hoje)
    return "aplicado"


# --- rotinas --------------------------------------------------------------------------------------

def encerrar_periodos_pagos(db: Session, *, hoje: date) -> int:
    """Diário: canceladas cujo período pago acabou viram somente leitura. Devolve quantas mudaram."""
    candidatos = list(db.scalars(select(Workspace.id).where(Workspace.plan_state == "ativo")))
    mudaram = 0
    for ws in candidatos:
        sub = assinatura_atual(db, ws)
        if sub is None or sub.status != "cancelada":
            continue
        if recalcular_estado(db, ws, hoje=hoje) != "ativo":
            mudaram += 1
    return mudaram


def desbloquear(db: Session, ws_id: int, *, hoje: date) -> str | None:
    """Pelo suporte (comando desbloquear-conta): tira o bloqueio e recalcula. None = não estava bloqueado."""
    ws = db.scalar(select(Workspace).where(Workspace.id == ws_id).with_for_update())
    if ws is None or ws.plan_state != "bloqueado":
        return None
    ws.plan_state = "somente_leitura"
    return recalcular_estado(db, ws_id, hoje=hoje)


def tem_assinatura_aberta(db: Session, ws_ids: list[int]) -> bool:
    if not ws_ids:
        return False
    return db.scalar(select(Subscription.id).where(Subscription.workspace_id.in_(ws_ids),
                                                   Subscription.status != "cancelada").limit(1)) is not None


def guardar_pagamentos(db: Session, ws_id: int, *, agora: datetime) -> int:
    """Antes de apagar o espaço: copia as faturas pagas ou estornadas para ``payment_records``,
    guardadas 5 anos. Sem nome, e-mail ou usuário. Não faz commit. Devolve quantas copiou."""
    linhas = db.execute(
        select(SubscriptionInvoice, Subscription)
        .join(Subscription, Subscription.id == SubscriptionInvoice.subscription_id)
        .where(SubscriptionInvoice.workspace_id == ws_id, SubscriptionInvoice.status.in_(ESTADOS_GUARDADOS))
        .order_by(SubscriptionInvoice.id)
    ).all()
    if not linhas:
        return 0
    guardar_ate = mais_anos(agora.date(), ANOS_GUARDADOS)
    db.execute(insert(PaymentRecord).values([
        {"gateway": sub.gateway, "gateway_payment_id": fatura.gateway_payment_id,
         "gateway_subscription_id": sub.gateway_subscription_id, "gateway_customer_id": sub.customer_id,
         "external_reference": sub.external_reference, "document_masked": sub.document_masked,
         "value": fatura.value, "due_date": fatura.due_date, "paid_on": fatura.paid_on,
         "status": fatura.status, "billing_type": fatura.billing_type,
         "archived_at": agora, "keep_until": guardar_ate}
        for fatura, sub in linhas
    ]).on_conflict_do_nothing(index_elements=["gateway_payment_id"]))
    return len(linhas)


def apagar_pagamentos_vencidos(db: Session, *, hoje: date) -> int:
    """Diário (limpar-demos): apaga os registros cujos 5 anos já passaram. Não faz commit."""
    return db.execute(delete(PaymentRecord).where(PaymentRecord.keep_until < hoje)).rowcount or 0
