"""Fila de cálculo da Visão geral

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-16

- calculo_fila: pedido de recálculo da Visão geral, uma linha por (espaço, tipo). A API põe o
  pedido; o serviço "calculo" (app/calculo/worker.py) calcula um espaço por vez.
Nenhum dado existente muda. Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0011'
down_revision: str | Sequence[str] | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('calculo_fila',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('data_version', sa.Integer(), nullable=False),
    sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('next_attempt_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('visao_geral')", name=op.f('ck_calculo_fila_kind_valido')),
    sa.CheckConstraint("status IN ('pendente', 'calculando', 'pronto', 'falhou')", name=op.f('ck_calculo_fila_status_valido')),
    sa.CheckConstraint('attempts >= 0', name=op.f('ck_calculo_fila_attempts_nao_negativo')),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_calculo_fila_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_calculo_fila')),
    sa.UniqueConstraint('workspace_id', 'kind', name=op.f('uq_calculo_fila_workspace_id_kind'))
    )
    op.create_index('ix_calculo_fila_pendentes', 'calculo_fila', ['next_attempt_at', 'requested_at'], unique=False, postgresql_where=sa.text("status = 'pendente'"))
    op.create_index(op.f('ix_calculo_fila_workspace_id'), 'calculo_fila', ['workspace_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_calculo_fila_workspace_id'), table_name='calculo_fila')
    op.drop_index('ix_calculo_fila_pendentes', table_name='calculo_fila', postgresql_where=sa.text("status = 'pendente'"))
    op.drop_table('calculo_fila')
