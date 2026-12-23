"""Cobrança das assinaturas pelo Asaas (migração 0016). CONTEXTO §16.

- ``subscriptions``: a assinatura do espaço no gateway. No máximo UMA que não esteja cancelada por
  espaço (índice parcial). ``status``: ``criando`` (a linha nasce antes da chamada ao Asaas: se a
  resposta não chegar, a próxima tentativa procura no Asaas pelo ``external_reference`` em vez de
  criar outra; nunca há retentativa automática), ``aguardando_pagamento`` (criada, nenhuma fatura
  paga ainda), ``ativa`` (alguma fatura paga) e ``cancelada``. ``ativo_ate``: até quando o plano
  continua ativo depois do cancelamento (fim do período pago; depois, somente leitura — decisão
  do Hugo, 22/12/2026). Do CPF ou CNPJ (para a nota) guardamos só a versão mascarada; o número inteiro fica no Asaas.
- ``subscription_invoices``: as faturas (cobranças) da assinatura, como o webhook conta.
  ``invoice_url`` é a página de pagamento do Asaas (Pix, boleto ou cartão): nenhum dado de cartão
  passa pelo nosso servidor.
- ``payment_webhook_events``: cada evento recebido do Asaas, pelo ``id`` do evento (único: o Asaas
  entrega "pelo menos uma vez", então o repetido é ignorado). Sem o corpo do evento: só tipo,
  cobrança/assinatura e o que fizemos com ele. Fica fora do guarda de workspace (chega sem sessão;
  o espaço é achado pela assinatura).
- ``payment_records`` (0017): cópia mínima de cada fatura paga ou estornada, feita quando o espaço é
  apagado (exclusão da conta, limpeza da demonstração ou ``apagar-espaco``). Guardada 5 anos
  (decisão do Hugo, 12/12/2026: "pagamentos/NF 5 anos") e apagada depois pela tarefa diária. Sem
  nome, e-mail ou vínculo com usuário: só ids do Asaas, documento mascarado, valor e datas. Fica fora
  do guarda de workspace (o espaço já não existe).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import Timestamps, WorkspaceScoped
from app.db.types import DataHoraUTC

ESTADOS_ASSINATURA = ("criando", "aguardando_pagamento", "ativa", "cancelada")
ESTADOS_FATURA = ("pendente", "paga", "vencida", "estornada", "removida")
# Faturas que viram registro guardado 5 anos quando o espaço é apagado: houve dinheiro.
ESTADOS_GUARDADOS = ("paga", "estornada")


class Subscription(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint("status IN ('criando', 'aguardando_pagamento', 'ativa', 'cancelada')",
                        name="status_valido"),
        CheckConstraint("value > 0", name="valor_positivo"),
        Index("uq_subscriptions_uma_aberta_por_espaco", "workspace_id", unique=True,
              postgresql_where=text("status <> 'cancelada'")),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    gateway: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'asaas'"))
    # Referência nossa enviada ao Asaas (ws<espaço>-a<id>): acha a assinatura se a resposta se perder.
    external_reference: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    customer_id: Mapped[str | None] = mapped_column(Text)
    gateway_subscription_id: Mapped[str | None] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    document_masked: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    first_paid_at: Mapped[date | None] = mapped_column(Date)
    canceled_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    active_until: Mapped[date | None] = mapped_column(Date)


class SubscriptionInvoice(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "subscription_invoices"
    __table_args__ = (
        CheckConstraint("status IN ('pendente', 'paga', 'vencida', 'estornada', 'removida')",
                        name="status_valido"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    subscription_id: Mapped[int] = mapped_column(ForeignKey("subscriptions.id", ondelete="RESTRICT"),
                                                 nullable=False, index=True)
    gateway_payment_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    value: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    billing_type: Mapped[str | None] = mapped_column(Text)
    invoice_url: Mapped[str | None] = mapped_column(Text)
    paid_on: Mapped[date | None] = mapped_column(Date)


class PaymentWebhookEvent(Base):
    __tablename__ = "payment_webhook_events"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    gateway_event_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    event: Mapped[str] = mapped_column(Text, nullable=False)
    gateway_payment_id: Mapped[str | None] = mapped_column(Text)
    gateway_subscription_id: Mapped[str | None] = mapped_column(Text)
    # O que fizemos: aplicado, ignorado_desconhecida (assinatura que não é nossa), ignorado_evento.
    result: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DataHoraUTC, server_default=text("now()"), nullable=False)


class PaymentRecord(Base):
    __tablename__ = "payment_records"
    __table_args__ = (
        CheckConstraint("status IN ('paga', 'estornada')", name="status_valido"),
        Index("ix_payment_records_keep_until", "keep_until"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    gateway: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'asaas'"))
    gateway_payment_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    gateway_subscription_id: Mapped[str | None] = mapped_column(Text)
    gateway_customer_id: Mapped[str | None] = mapped_column(Text)
    # ws<espaço>-a<id>: liga o registro à cobrança no Asaas (o espaço em si já foi apagado).
    external_reference: Mapped[str] = mapped_column(Text, nullable=False)
    document_masked: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    paid_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    billing_type: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    keep_until: Mapped[date] = mapped_column(Date, nullable=False)
