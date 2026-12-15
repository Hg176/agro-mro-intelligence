"""Pedidos em aberto (pipeline)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-15

- pipeline_orders: pedido de compra ainda não entregue, por posição (SKU + Local). Presa ao
  material e ao recibo da carga por (workspace_id, id). Não entra no saldo nem no motor.
- import_files, import_column_mappings e import_loads aceitam o dataset "pipeline".
Nenhum dado existente muda. Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

TABELAS_COM_DATASET = ("import_files", "import_column_mappings", "import_loads")


def _dataset(tabela: str, valores: str) -> None:
    nome = op.f(f"ck_{tabela}_dataset_valido")
    op.drop_constraint(nome, tabela, type_="check")
    op.create_check_constraint(nome, tabela, f"dataset IN {valores}")


revision: str = '0010'
down_revision: str | Sequence[str] | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('pipeline_orders',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('material_id', sa.Integer(), nullable=False),
    sa.Column('expected_on', sa.Date(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('reference', sa.String(length=60), nullable=True),
    sa.Column('supplier', sa.String(length=160), nullable=True),
    sa.Column('supply_value', sa.Numeric(precision=18, scale=4), nullable=True),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('import_load_id', sa.Integer(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('quantity > 0', name=op.f('ck_pipeline_orders_quantidade_positiva')),
    sa.CheckConstraint('supply_value IS NULL OR supply_value >= 0', name=op.f('ck_pipeline_orders_valor_nao_negativo')),
    sa.ForeignKeyConstraint(['workspace_id', 'import_load_id'], ['import_loads.workspace_id', 'import_loads.id'], name=op.f('fk_pipeline_orders_workspace_id_import_load_id_import_loads'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id', 'material_id'], ['materials.workspace_id', 'materials.id'], name=op.f('fk_pipeline_orders_workspace_id_material_id_materials'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_pipeline_orders_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pipeline_orders')),
    sa.UniqueConstraint('workspace_id', 'fingerprint', name=op.f('uq_pipeline_orders_workspace_id_fingerprint'))
    )
    op.create_index(op.f('ix_pipeline_orders_workspace_id'), 'pipeline_orders', ['workspace_id'], unique=False)
    op.create_index('ix_pipeline_orders_workspace_material_dia', 'pipeline_orders', ['workspace_id', 'material_id', 'expected_on'], unique=False)
    for tabela in TABELAS_COM_DATASET:
        _dataset(tabela, "('master_data', 'movements', 'pipeline')")


def downgrade() -> None:
    # Volta só com nenhum arquivo, mapeamento ou carga de pedidos (a checagem antiga recusaria).
    for tabela in TABELAS_COM_DATASET:
        _dataset(tabela, "('master_data', 'movements')")
    op.drop_index('ix_pipeline_orders_workspace_material_dia', table_name='pipeline_orders')
    op.drop_index(op.f('ix_pipeline_orders_workspace_id'), table_name='pipeline_orders')
    op.drop_table('pipeline_orders')
