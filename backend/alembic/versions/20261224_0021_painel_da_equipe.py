"""Painel da equipe: marca de equipe, confirmação por e-mail, registro e números do negócio

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-24

- users.is_staff (padrão false: ninguém entra no painel até o comando marcar-equipe) e
  user_sessions.staff_until;
- staff_access_tokens, staff_log e closed_accounts: tabelas novas e vazias;
- support_tickets.waiting_since: desde quando a pessoa espera. Nos chamados abertos de hoje vira
  updated_at (o melhor que existe gravado);
- email_outbox.kind passa a aceitar 'painel_acesso'.
Voltar (downgrade) apaga a marca de equipe, o registro e as contas encerradas.
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


revision: str = '0021'
down_revision: str | Sequence[str] | None = '0020'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMAIL_0020 = ("kind IN ('redefinir_senha', 'senha_alterada', 'google_vinculado', 'confirmar_cadastro', "
              "'conta_existente', 'demo_aviso', 'demo_apagada', 'confirmar_email', 'email_alterado', "
              "'exclusao_pedida', 'conta_apagada', 'suporte_equipe', 'suporte_resposta'")
ACOES = ("action IN ('entrou', 'saiu', 'viu_chamados', 'viu_chamado', 'respondeu_chamado', 'resolveu_chamado', "
         "'viu_clientes', 'viu_cliente', 'desbloqueou_conta', 'cancelou_exclusao', 'viu_cobranca', "
         "'publicou_novidade', 'removeu_novidade')")


def _trocar_email(condicao: str) -> None:
    op.drop_constraint(op.f('ck_email_outbox_kind_valido'), 'email_outbox', type_='check')
    op.create_check_constraint(op.f('ck_email_outbox_kind_valido'), 'email_outbox', condicao)


def upgrade() -> None:
    op.add_column('users', sa.Column('is_staff', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('user_sessions', sa.Column('staff_until', sa.DateTime(timezone=True), nullable=True))

    op.create_table('staff_access_tokens',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('token_hash', sa.CHAR(length=64), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('session_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['session_id'], ['user_sessions.id'], name=op.f('fk_staff_access_tokens_session_id_user_sessions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_staff_access_tokens_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff_access_tokens')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_staff_access_tokens_token_hash'))
    )
    op.create_index(op.f('ix_staff_access_tokens_session_id'), 'staff_access_tokens', ['session_id'], unique=False)
    op.create_index(op.f('ix_staff_access_tokens_user_id'), 'staff_access_tokens', ['user_id'], unique=False)

    op.create_table('staff_log',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('user_name', sa.String(length=120), nullable=False),
    sa.Column('action', sa.Text(), nullable=False),
    sa.Column('account_ref', sa.Integer(), nullable=True),
    sa.Column('item_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint(ACOES, name=op.f('ck_staff_log_acao_valida')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_staff_log_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff_log'))
    )
    op.create_index(op.f('ix_staff_log_user_id'), 'staff_log', ['user_id'], unique=False)
    op.create_index('ix_staff_log_created_at', 'staff_log', ['created_at'], unique=False)

    op.create_table('closed_accounts',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('account_ref', sa.Integer(), nullable=False),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('first_paid_on', sa.Date(), nullable=True),
    sa.Column('canceled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_closed_accounts')),
    sa.UniqueConstraint('account_ref', name=op.f('uq_closed_accounts_account_ref'))
    )

    op.add_column('support_tickets', sa.Column('waiting_since', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE support_tickets SET waiting_since = updated_at WHERE status = 'aberto'")
    op.create_check_constraint(op.f('ck_support_tickets_espera_so_aberto'), 'support_tickets',
                               "(status = 'aberto') = (waiting_since IS NOT NULL)")
    op.create_index('ix_support_tickets_waiting_since', 'support_tickets', ['waiting_since'], unique=False,
                    postgresql_where=sa.text('waiting_since IS NOT NULL'))
    _trocar_email(EMAIL_0020 + ", 'painel_acesso')")


def downgrade() -> None:
    op.execute("DELETE FROM email_outbox WHERE kind = 'painel_acesso'")
    _trocar_email(EMAIL_0020 + ")")
    op.drop_index('ix_support_tickets_waiting_since', table_name='support_tickets',
                  postgresql_where=sa.text('waiting_since IS NOT NULL'))
    op.drop_constraint(op.f('ck_support_tickets_espera_so_aberto'), 'support_tickets', type_='check')
    op.drop_column('support_tickets', 'waiting_since')
    op.drop_table('closed_accounts')
    op.drop_index('ix_staff_log_created_at', table_name='staff_log')
    op.drop_index(op.f('ix_staff_log_user_id'), table_name='staff_log')
    op.drop_table('staff_log')
    op.drop_index(op.f('ix_staff_access_tokens_user_id'), table_name='staff_access_tokens')
    op.drop_index(op.f('ix_staff_access_tokens_session_id'), table_name='staff_access_tokens')
    op.drop_table('staff_access_tokens')
    op.drop_column('user_sessions', 'staff_until')
    op.drop_column('users', 'is_staff')
