"""Nível de serviço do espaço e Planejamento

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12

Tabelas novas (todas com workspace_id; detalhes em app/models/planejamento.py):
- service_level_matrices / service_level_rules / service_level_changes: matriz de nível de
  serviço própria do espaço (sem linha = matriz padrão V3), casos declarados e histórico.
- planning_cases / planning_events / planning_export_batches: casos do "Meu plano de estoque"
  (um por SKU + Local), eventos de cada ação e lotes do Excel de mudanças.
Nenhum dado existente muda.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0008'
down_revision: str | Sequence[str] | None = '0007'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('planning_export_batches',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('public_id', sa.String(length=36), nullable=False),
    sa.Column('casos', sa.Integer(), nullable=False),
    sa.Column('emitido_por', sa.Integer(), nullable=False),
    sa.Column('emitido_em', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['emitido_por'], ['users.id'], name=op.f('fk_planning_export_batches_emitido_por_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_planning_export_batches_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_planning_export_batches')),
    sa.UniqueConstraint('workspace_id', 'id', name=op.f('uq_planning_export_batches_workspace_id_id')),
    sa.UniqueConstraint('workspace_id', 'public_id', name=op.f('uq_planning_export_batches_workspace_id_public_id'))
    )
    op.create_index(op.f('ix_planning_export_batches_workspace_id'), 'planning_export_batches', ['workspace_id'], unique=False)
    op.create_table('service_level_changes',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('acao', sa.String(length=12), nullable=False),
    sa.Column('case_code', sa.String(length=3), nullable=True),
    sa.Column('antes', sa.Numeric(precision=5, scale=4), nullable=True),
    sa.Column('depois', sa.Numeric(precision=5, scale=4), nullable=True),
    sa.Column('versao_matriz', sa.Integer(), nullable=False),
    sa.Column('feito_por', sa.Integer(), nullable=False),
    sa.Column('em', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.CheckConstraint("acao IN ('salvar', 'remover', 'adotar_v3')", name=op.f('ck_service_level_changes_acao_valida')),
    sa.ForeignKeyConstraint(['feito_por'], ['users.id'], name=op.f('fk_service_level_changes_feito_por_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_service_level_changes_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_service_level_changes'))
    )
    op.create_index(op.f('ix_service_level_changes_workspace_id'), 'service_level_changes', ['workspace_id'], unique=False)
    op.create_index('ix_service_level_changes_workspace_id_em', 'service_level_changes', ['workspace_id', 'em'], unique=False)
    op.create_table('service_level_matrices',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('origem', sa.String(length=10), nullable=False),
    sa.Column('versao', sa.Integer(), nullable=False),
    sa.Column('referencia', sa.String(length=80), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origem IN ('v3', 'propria')", name=op.f('ck_service_level_matrices_origem_valida')),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_service_level_matrices_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_service_level_matrices')),
    sa.UniqueConstraint('workspace_id', name=op.f('uq_service_level_matrices_workspace_id'))
    )
    op.create_index(op.f('ix_service_level_matrices_workspace_id'), 'service_level_matrices', ['workspace_id'], unique=False)
    op.create_table('service_level_rules',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('case_code', sa.String(length=3), nullable=False),
    sa.Column('pqr', sa.String(length=1), nullable=False),
    sa.Column('abc', sa.String(length=1), nullable=False),
    sa.Column('xyz', sa.String(length=1), nullable=False),
    sa.Column('service_level', sa.Numeric(precision=5, scale=4), nullable=False),
    sa.Column('origem', sa.String(length=12), nullable=False),
    sa.Column('versao', sa.Integer(), nullable=False),
    sa.Column('alterado_por', sa.Integer(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("abc IN ('A', 'B', 'C', 'D', 'N')", name=op.f('ck_service_level_rules_abc_valido')),
    sa.CheckConstraint("origem IN ('cliente', 'v3_adotada')", name=op.f('ck_service_level_rules_origem_valida')),
    sa.CheckConstraint("pqr IN ('P', 'Q', 'R', 'S', 'N')", name=op.f('ck_service_level_rules_pqr_valido')),
    sa.CheckConstraint("xyz IN ('X', 'Y', 'Z')", name=op.f('ck_service_level_rules_xyz_valido')),
    sa.CheckConstraint('case_code = pqr || abc || xyz', name=op.f('ck_service_level_rules_caso_coerente')),
    sa.CheckConstraint('service_level = 0 OR (service_level >= 0.5 AND service_level < 1)', name=op.f('ck_service_level_rules_nivel_valido')),
    sa.ForeignKeyConstraint(['alterado_por'], ['users.id'], name=op.f('fk_service_level_rules_alterado_por_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_service_level_rules_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_service_level_rules')),
    sa.UniqueConstraint('workspace_id', 'case_code', name=op.f('uq_service_level_rules_workspace_id_case_code'))
    )
    op.create_index(op.f('ix_service_level_rules_workspace_id'), 'service_level_rules', ['workspace_id'], unique=False)
    op.create_table('planning_cases',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('material_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('proposta', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('data_version', sa.Integer(), nullable=True),
    sa.Column('simulado_em', sa.DateTime(timezone=True), nullable=True),
    sa.Column('simulado_por', sa.Integer(), nullable=True),
    sa.Column('validado_em', sa.DateTime(timezone=True), nullable=True),
    sa.Column('validado_por', sa.Integer(), nullable=True),
    sa.Column('justificativa', sa.Text(), nullable=True),
    sa.Column('export_batch_id', sa.Integer(), nullable=True),
    sa.Column('exportado_em', sa.DateTime(timezone=True), nullable=True),
    sa.Column('aplicado_em', sa.DateTime(timezone=True), nullable=True),
    sa.Column('aplicado_por', sa.Integer(), nullable=True),
    sa.Column('referencia_externa', sa.String(length=120), nullable=True),
    sa.Column('criado_por', sa.Integer(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('todo', 'analysis', 'testing', 'ready', 'validated', 'exported', 'applied', 'discarded')", name=op.f('ck_planning_cases_status_valido')),
    sa.ForeignKeyConstraint(['aplicado_por'], ['users.id'], name=op.f('fk_planning_cases_aplicado_por_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['criado_por'], ['users.id'], name=op.f('fk_planning_cases_criado_por_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['simulado_por'], ['users.id'], name=op.f('fk_planning_cases_simulado_por_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['validado_por'], ['users.id'], name=op.f('fk_planning_cases_validado_por_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id', 'export_batch_id'], ['planning_export_batches.workspace_id', 'planning_export_batches.id'], name=op.f('fk_planning_cases_workspace_id_export_batch_id_planning_export_batches'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id', 'material_id'], ['materials.workspace_id', 'materials.id'], name=op.f('fk_planning_cases_workspace_id_material_id_materials'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_planning_cases_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_planning_cases')),
    sa.UniqueConstraint('workspace_id', 'id', name=op.f('uq_planning_cases_workspace_id_id')),
    sa.UniqueConstraint('workspace_id', 'material_id', name=op.f('uq_planning_cases_workspace_id_material_id'))
    )
    op.create_index(op.f('ix_planning_cases_workspace_id'), 'planning_cases', ['workspace_id'], unique=False)
    op.create_index('ix_planning_cases_workspace_id_status', 'planning_cases', ['workspace_id', 'status'], unique=False)
    op.create_table('planning_events',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('case_id', sa.Integer(), nullable=False),
    sa.Column('acao', sa.String(length=12), nullable=False),
    sa.Column('status_antes', sa.String(length=12), nullable=True),
    sa.Column('status_depois', sa.String(length=12), nullable=False),
    sa.Column('detalhes', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('feito_por', sa.Integer(), nullable=False),
    sa.Column('em', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.CheckConstraint("acao IN ('iniciar', 'simular', 'validar', 'exportar', 'aplicar')", name=op.f('ck_planning_events_acao_valida')),
    sa.ForeignKeyConstraint(['feito_por'], ['users.id'], name=op.f('fk_planning_events_feito_por_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id', 'case_id'], ['planning_cases.workspace_id', 'planning_cases.id'], name=op.f('fk_planning_events_workspace_id_case_id_planning_cases'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_planning_events_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_planning_events'))
    )
    op.create_index(op.f('ix_planning_events_workspace_id'), 'planning_events', ['workspace_id'], unique=False)
    op.create_index('ix_planning_events_workspace_id_case_id', 'planning_events', ['workspace_id', 'case_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_planning_events_workspace_id_case_id', table_name='planning_events')
    op.drop_index(op.f('ix_planning_events_workspace_id'), table_name='planning_events')
    op.drop_table('planning_events')
    op.drop_index('ix_planning_cases_workspace_id_status', table_name='planning_cases')
    op.drop_index(op.f('ix_planning_cases_workspace_id'), table_name='planning_cases')
    op.drop_table('planning_cases')
    op.drop_index(op.f('ix_service_level_rules_workspace_id'), table_name='service_level_rules')
    op.drop_table('service_level_rules')
    op.drop_index(op.f('ix_service_level_matrices_workspace_id'), table_name='service_level_matrices')
    op.drop_table('service_level_matrices')
    op.drop_index('ix_service_level_changes_workspace_id_em', table_name='service_level_changes')
    op.drop_index(op.f('ix_service_level_changes_workspace_id'), table_name='service_level_changes')
    op.drop_table('service_level_changes')
    op.drop_index(op.f('ix_planning_export_batches_workspace_id'), table_name='planning_export_batches')
    op.drop_table('planning_export_batches')
