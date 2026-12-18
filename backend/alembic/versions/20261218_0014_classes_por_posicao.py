"""Classes da coorte por posição

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-18

- posicao_classes: classes da coorte (ABC/PQR/N) de cada posição, gravadas pelo cálculo da Visão
  geral junto com a leitura em cache, por (workspace_id, data_version, material_id). A ficha e a
  análise de uma posição leem a classe daqui e o resto só da própria posição, em vez de carregar
  e reclassificar o espaço inteiro a cada abertura (17 s com 15 mil posições na VPS).
É cache de cálculo: nada é migrado; o próximo cálculo de cada espaço preenche.
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '0014'
down_revision: str | Sequence[str] | None = '0013'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('posicao_classes',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('data_version', sa.Integer(), nullable=False),
    sa.Column('material_id', sa.Integer(), nullable=False),
    sa.Column('classes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_posicao_classes_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_posicao_classes')),
    sa.UniqueConstraint('workspace_id', 'data_version', 'material_id', name=op.f('uq_posicao_classes_workspace_id_data_version_material_id'))
    )
    op.create_index(op.f('ix_posicao_classes_workspace_id'), 'posicao_classes', ['workspace_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_posicao_classes_workspace_id'), table_name='posicao_classes')
    op.drop_table('posicao_classes')
