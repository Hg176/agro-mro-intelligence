"""Aparelho da sessão (lista "Aparelhos conectados" da tela Minha conta)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-17

- user_sessions.device_label: rótulo curto tirado do User-Agent no login ("Chrome no Windows").
  Só o rótulo, nunca o User-Agent inteiro. NULL nas sessões abertas antes desta migração e quando
  o navegador não se identifica ("Aparelho não identificado" na tela). Pedido do Hugo, 17/12/2026.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0013'
down_revision: str | Sequence[str] | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('user_sessions', sa.Column('device_label', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('user_sessions', 'device_label')
