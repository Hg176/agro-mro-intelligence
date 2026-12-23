"""Registros de pagamento guardados 5 anos

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-23

- payment_records: cópia mínima de cada fatura paga ou estornada, feita quando o espaço é apagado
  (app/models/cobranca.py). Guardada 5 anos (decisão do Hugo, 12/12/2026) e apagada depois pela
  tarefa diária (limpar-demos). Sem nome, e-mail ou vínculo com usuário.
Nenhum dado existente muda. Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


revision: str = '0017'
down_revision: str | Sequence[str] | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('payment_records',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('gateway', sa.Text(), server_default=sa.text("'asaas'"), nullable=False),
    sa.Column('gateway_payment_id', sa.Text(), nullable=False),
    sa.Column('gateway_subscription_id', sa.Text(), nullable=True),
    sa.Column('gateway_customer_id', sa.Text(), nullable=True),
    sa.Column('external_reference', sa.Text(), nullable=False),
    sa.Column('document_masked', sa.Text(), nullable=False),
    sa.Column('value', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('due_date', sa.Date(), nullable=False),
    sa.Column('paid_on', sa.Date(), nullable=True),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('billing_type', sa.Text(), nullable=True),
    sa.Column('archived_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('keep_until', sa.Date(), nullable=False),
    sa.CheckConstraint("status IN ('paga', 'estornada')", name=op.f('ck_payment_records_status_valido')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_payment_records')),
    sa.UniqueConstraint('gateway_payment_id', name=op.f('uq_payment_records_gateway_payment_id'))
    )
    op.create_index('ix_payment_records_keep_until', 'payment_records', ['keep_until'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_payment_records_keep_until', table_name='payment_records')
    op.drop_table('payment_records')
