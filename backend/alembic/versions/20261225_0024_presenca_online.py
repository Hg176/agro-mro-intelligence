"""Online agora quase ao vivo: user_sessions.presence_at

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-25

- user_sessions.presence_at: último sinal da aba aberta e visível (a cada 30 s). NULL nas sessões de
  hoje até o primeiro sinal. Não renova a sessão.
Voltar (downgrade) apaga a coluna.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


revision: str = '0024'
down_revision: str | Sequence[str] | None = '0023'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('user_sessions', sa.Column('presence_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('user_sessions', 'presence_at')
