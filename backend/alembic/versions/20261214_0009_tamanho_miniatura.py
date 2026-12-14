"""Tamanho da miniatura da foto (cota por espaço)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-14

material_images.thumb_size_bytes: bytes da miniatura WebP gravada. Entra na conta da cota do
espaço junto com size_bytes (foto completa) e as planilhas guardadas (app/services/cota.py).
Fotos que já existem ficam com 0 (a miniatura tem dezenas de KB; a próxima troca acerta).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0009'
down_revision: str | Sequence[str] | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('material_images', sa.Column('thumb_size_bytes', sa.Integer(), server_default=sa.text('0'),
                                               nullable=False))
    op.create_check_constraint(op.f('ck_material_images_thumb_size_bytes_nao_negativo'), 'material_images', 'thumb_size_bytes >= 0')


def downgrade() -> None:
    op.drop_constraint(op.f('ck_material_images_thumb_size_bytes_nao_negativo'), 'material_images', type_='check')
    op.drop_column('material_images', 'thumb_size_bytes')
