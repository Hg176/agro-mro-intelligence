"""Notificações do sino: avisos por pessoa, estado dos alertas e novidades do Agro MRO

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-23

- notifications: aviso de uma pessoa num espaço (casos de controle, plano), com chave única;
- alert_states: posições em cada alerta no último cálculo (para saber quais entraram);
- notification_preferences: alerta desligado no sino por pessoa (sem linha = ligado);
- news e news_reads: novidades para todas as pessoas (globais, fora do escopo de espaço).
Tabelas novas e vazias: nenhum dado existente muda.
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op


revision: str = '0019'
down_revision: str | Sequence[str] | None = '0018'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('news',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('title', sa.String(length=120), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('link', sa.Text(), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('removed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('char_length(body) BETWEEN 1 AND 1000', name=op.f('ck_news_texto_tamanho')),
    sa.CheckConstraint('char_length(title) BETWEEN 1 AND 120', name=op.f('ck_news_titulo_tamanho')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_news'))
    )
    op.create_index('ix_news_published_at', 'news', ['published_at'], unique=False)
    op.create_table('alert_states',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('case_code', sa.String(length=12), nullable=False),
    sa.Column('material_ids', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('data_version', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_alert_states_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_alert_states')),
    sa.UniqueConstraint('workspace_id', 'case_code', name=op.f('uq_alert_states_workspace_id_case_code'))
    )
    op.create_index(op.f('ix_alert_states_workspace_id'), 'alert_states', ['workspace_id'], unique=False)
    op.create_table('news_reads',
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('news_id', sa.Integer(), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['news_id'], ['news.id'], name=op.f('fk_news_reads_news_id_news'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_news_reads_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'news_id', name=op.f('pk_news_reads'))
    )
    op.create_table('notification_preferences',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('case_code', sa.String(length=12), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_notification_preferences_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_notification_preferences_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notification_preferences')),
    sa.UniqueConstraint('workspace_id', 'user_id', 'case_code', name=op.f('uq_notification_preferences_workspace_id_user_id_case_code'))
    )
    op.create_index(op.f('ix_notification_preferences_workspace_id'), 'notification_preferences', ['workspace_id'], unique=False)
    op.create_table('notifications',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('key', sa.String(length=120), nullable=False),
    sa.Column('title', sa.String(length=120), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('link', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.CheckConstraint("kind IN ('casos', 'plano')", name=op.f('ck_notifications_tipo_valido')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_notifications_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_notifications_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications')),
    sa.UniqueConstraint('workspace_id', 'user_id', 'key', name=op.f('uq_notifications_workspace_id_user_id_key'))
    )
    op.create_index(op.f('ix_notifications_workspace_id'), 'notifications', ['workspace_id'], unique=False)
    op.create_index('ix_notifications_workspace_id_user_id_created_at', 'notifications', ['workspace_id', 'user_id', 'created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_notifications_workspace_id_user_id_created_at', table_name='notifications')
    op.drop_index(op.f('ix_notifications_workspace_id'), table_name='notifications')
    op.drop_table('notifications')
    op.drop_index(op.f('ix_notification_preferences_workspace_id'), table_name='notification_preferences')
    op.drop_table('notification_preferences')
    op.drop_table('news_reads')
    op.drop_index(op.f('ix_alert_states_workspace_id'), table_name='alert_states')
    op.drop_table('alert_states')
    op.drop_index('ix_news_published_at', table_name='news')
    op.drop_table('news')
