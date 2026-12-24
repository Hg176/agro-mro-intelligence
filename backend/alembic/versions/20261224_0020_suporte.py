"""Suporte: chamados e conversa, com aviso no sino e por e-mail

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-24

- support_tickets e support_messages: tabelas novas e vazias;
- notifications.kind passa a aceitar 'suporte'; email_outbox.kind, 'suporte_equipe' e
  'suporte_resposta'. Nenhum dado existente muda.
Voltar (downgrade) apaga os chamados e os avisos e e-mails de suporte.
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


revision: str = '0020'
down_revision: str | Sequence[str] | None = '0019'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMAIL_0012 = ("kind IN ('redefinir_senha', 'senha_alterada', 'google_vinculado', 'confirmar_cadastro', "
              "'conta_existente', 'demo_aviso', 'demo_apagada', 'confirmar_email', 'email_alterado', "
              "'exclusao_pedida', 'conta_apagada'")
EMAIL_0020 = EMAIL_0012 + ", 'suporte_equipe', 'suporte_resposta')"


def _trocar(tabela: str, nome: str, condicao: str) -> None:
    op.drop_constraint(op.f(nome), tabela, type_="check")
    op.create_check_constraint(op.f(nome), tabela, condicao)


def upgrade() -> None:
    op.create_table('support_tickets',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('topic', sa.String(length=20), nullable=False),
    sa.Column('title', sa.String(length=120), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.CheckConstraint("topic IN ('importacao', 'calculo', 'cobranca', 'acesso', 'sugestao', 'outro')", name=op.f('ck_support_tickets_assunto_valido')),
    sa.CheckConstraint("status IN ('aberto', 'respondido', 'resolvido')", name=op.f('ck_support_tickets_status_valido')),
    sa.CheckConstraint('char_length(title) BETWEEN 1 AND 120', name=op.f('ck_support_tickets_titulo_tamanho')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_support_tickets_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_support_tickets_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_support_tickets'))
    )
    op.create_index(op.f('ix_support_tickets_workspace_id'), 'support_tickets', ['workspace_id'], unique=False)
    op.create_index('ix_support_tickets_workspace_id_user_id_updated_at', 'support_tickets', ['workspace_id', 'user_id', 'updated_at'], unique=False)
    op.create_index('ix_support_tickets_status_updated_at', 'support_tickets', ['status', 'updated_at'], unique=False)
    op.create_table('support_messages',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('ticket_id', sa.Integer(), nullable=False),
    sa.Column('author', sa.String(length=10), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.CheckConstraint("author IN ('cliente', 'equipe')", name=op.f('ck_support_messages_autor_valido')),
    sa.CheckConstraint('char_length(body) BETWEEN 1 AND 4000', name=op.f('ck_support_messages_texto_tamanho')),
    sa.ForeignKeyConstraint(['ticket_id'], ['support_tickets.id'], name=op.f('fk_support_messages_ticket_id_support_tickets'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_support_messages_workspace_id_workspaces'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_support_messages'))
    )
    op.create_index(op.f('ix_support_messages_workspace_id'), 'support_messages', ['workspace_id'], unique=False)
    op.create_index('ix_support_messages_ticket_id_id', 'support_messages', ['ticket_id', 'id'], unique=False)
    _trocar('notifications', 'ck_notifications_tipo_valido', "kind IN ('casos', 'plano', 'suporte')")
    _trocar('email_outbox', 'ck_email_outbox_kind_valido', EMAIL_0020)


def downgrade() -> None:
    op.execute("DELETE FROM email_outbox WHERE kind IN ('suporte_equipe', 'suporte_resposta')")
    op.execute("DELETE FROM notifications WHERE kind = 'suporte'")
    _trocar('email_outbox', 'ck_email_outbox_kind_valido', EMAIL_0012 + ")")
    _trocar('notifications', 'ck_notifications_tipo_valido', "kind IN ('casos', 'plano')")
    op.drop_index('ix_support_messages_ticket_id_id', table_name='support_messages')
    op.drop_index(op.f('ix_support_messages_workspace_id'), table_name='support_messages')
    op.drop_table('support_messages')
    op.drop_index('ix_support_tickets_status_updated_at', table_name='support_tickets')
    op.drop_index('ix_support_tickets_workspace_id_user_id_updated_at', table_name='support_tickets')
    op.drop_index(op.f('ix_support_tickets_workspace_id'), table_name='support_tickets')
    op.drop_table('support_tickets')
