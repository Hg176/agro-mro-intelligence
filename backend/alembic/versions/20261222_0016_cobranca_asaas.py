"""Cobrança das assinaturas pelo Asaas

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-22

- subscriptions, subscription_invoices: a assinatura do espaço no Asaas e as faturas dela
  (app/models/cobranca.py). No máximo uma assinatura não cancelada por espaço.
- payment_webhook_events: cada evento do webhook pelo id do evento (único), sem o corpo.
- workspaces.plan_state ganha 'bloqueado' (estorno ou contestação no cartão; CONTEXTO §16.1).
Nenhum dado existente muda. Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


revision: str = '0016'
down_revision: str | Sequence[str] | None = '0015'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_workspaces_plan_state_valido"), "workspaces", type_="check")
    op.create_check_constraint(
        op.f("ck_workspaces_plan_state_valido"), "workspaces",
        "plan_state IN ('demonstracao', 'ativo', 'somente_leitura', 'bloqueado')",
    )
    op.create_table('payment_webhook_events',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('gateway_event_id', sa.Text(), nullable=False),
    sa.Column('event', sa.Text(), nullable=False),
    sa.Column('gateway_payment_id', sa.Text(), nullable=True),
    sa.Column('gateway_subscription_id', sa.Text(), nullable=True),
    sa.Column('result', sa.Text(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_payment_webhook_events')),
    sa.UniqueConstraint('gateway_event_id', name=op.f('uq_payment_webhook_events_gateway_event_id'))
    )
    op.create_table('subscriptions',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('gateway', sa.Text(), server_default=sa.text("'asaas'"), nullable=False),
    sa.Column('external_reference', sa.Text(), nullable=False),
    sa.Column('customer_id', sa.Text(), nullable=True),
    sa.Column('gateway_subscription_id', sa.Text(), nullable=True),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('value', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('document_masked', sa.Text(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('first_paid_at', sa.Date(), nullable=True),
    sa.Column('canceled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('active_until', sa.Date(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('criando', 'aguardando_pagamento', 'ativa', 'cancelada')", name=op.f('ck_subscriptions_status_valido')),
    sa.CheckConstraint('value > 0', name=op.f('ck_subscriptions_valor_positivo')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_subscriptions_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_subscriptions_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_subscriptions')),
    sa.UniqueConstraint('external_reference', name=op.f('uq_subscriptions_external_reference')),
    sa.UniqueConstraint('gateway_subscription_id', name=op.f('uq_subscriptions_gateway_subscription_id'))
    )
    op.create_index(op.f('ix_subscriptions_workspace_id'), 'subscriptions', ['workspace_id'], unique=False)
    op.create_index('uq_subscriptions_uma_aberta_por_espaco', 'subscriptions', ['workspace_id'], unique=True, postgresql_where=sa.text("status <> 'cancelada'"))
    op.create_table('subscription_invoices',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('subscription_id', sa.Integer(), nullable=False),
    sa.Column('gateway_payment_id', sa.Text(), nullable=False),
    sa.Column('value', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('due_date', sa.Date(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('billing_type', sa.Text(), nullable=True),
    sa.Column('invoice_url', sa.Text(), nullable=True),
    sa.Column('paid_on', sa.Date(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('pendente', 'paga', 'vencida', 'estornada', 'removida')", name=op.f('ck_subscription_invoices_status_valido')),
    sa.ForeignKeyConstraint(['subscription_id'], ['subscriptions.id'], name=op.f('fk_subscription_invoices_subscription_id_subscriptions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_subscription_invoices_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_subscription_invoices')),
    sa.UniqueConstraint('gateway_payment_id', name=op.f('uq_subscription_invoices_gateway_payment_id'))
    )
    op.create_index(op.f('ix_subscription_invoices_subscription_id'), 'subscription_invoices', ['subscription_id'], unique=False)
    op.create_index(op.f('ix_subscription_invoices_workspace_id'), 'subscription_invoices', ['workspace_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_subscription_invoices_workspace_id'), table_name='subscription_invoices')
    op.drop_index(op.f('ix_subscription_invoices_subscription_id'), table_name='subscription_invoices')
    op.drop_table('subscription_invoices')
    op.drop_index('uq_subscriptions_uma_aberta_por_espaco', table_name='subscriptions', postgresql_where=sa.text("status <> 'cancelada'"))
    op.drop_index(op.f('ix_subscriptions_workspace_id'), table_name='subscriptions')
    op.drop_table('subscriptions')
    op.drop_table('payment_webhook_events')
    # Bloqueado não existe antes da 0016: vira somente leitura (vê tudo, não altera).
    op.execute("UPDATE workspaces SET plan_state = 'somente_leitura' WHERE plan_state = 'bloqueado'")
    op.drop_constraint(op.f("ck_workspaces_plan_state_valido"), "workspaces", type_="check")
    op.create_check_constraint(
        op.f("ck_workspaces_plan_state_valido"), "workspaces",
        "plan_state IN ('demonstracao', 'ativo', 'somente_leitura')",
    )
