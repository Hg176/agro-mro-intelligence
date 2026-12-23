"""Academia: aulas concluídas por pessoa

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-23

- lesson_completions: uma linha por aula que a pessoa marcou como concluída. O catálogo das aulas
  fica no código (app/data/academia.json), não no banco. Nenhum dado existente muda.
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


revision: str = '0018'
down_revision: str | Sequence[str] | None = '0017'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('lesson_completions',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('lesson_slug', sa.String(length=80), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_lesson_completions_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_lesson_completions_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_lesson_completions')),
    sa.UniqueConstraint('workspace_id', 'user_id', 'lesson_slug', name=op.f('uq_lesson_completions_workspace_id_user_id_lesson_slug'))
    )
    op.create_index(op.f('ix_lesson_completions_workspace_id'), 'lesson_completions', ['workspace_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_lesson_completions_workspace_id'), table_name='lesson_completions')
    op.drop_table('lesson_completions')
