"""Casos de controle: ação e observação por alerta

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-22

- control_case_preferences: ação para a operação e observação interna que o espaço definiu para
  um alerta (AM-*). Sem linha = ação padrão Agro MRO. Só texto: diagnóstico, gravidade e limite
  de cada alerta continuam fixos. Nenhum dado existente muda.
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0015'
down_revision: str | Sequence[str] | None = '0014'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('control_case_preferences',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('case_code', sa.String(length=12), nullable=False),
    sa.Column('action', sa.Text(), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('alterado_por', sa.Integer(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('char_length(action) BETWEEN 1 AND 300', name=op.f('ck_control_case_preferences_acao_tamanho')),
    sa.CheckConstraint('note IS NULL OR char_length(note) BETWEEN 1 AND 500', name=op.f('ck_control_case_preferences_observacao_tamanho')),
    sa.ForeignKeyConstraint(['alterado_por'], ['users.id'], name=op.f('fk_control_case_preferences_alterado_por_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_control_case_preferences_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_control_case_preferences')),
    sa.UniqueConstraint('workspace_id', 'case_code', name=op.f('uq_control_case_preferences_workspace_id_case_code'))
    )
    op.create_index(op.f('ix_control_case_preferences_workspace_id'), 'control_case_preferences', ['workspace_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_control_case_preferences_workspace_id'), table_name='control_case_preferences')
    op.drop_table('control_case_preferences')
