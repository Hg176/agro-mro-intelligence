"""Tela Minha conta

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-17

- email_change_requests (nova, fora de workspace; allowlist em tests/scope_guard.py): troca de
  e-mail esperando o clique no link enviado ao e-mail novo (sha256 do token, 24 h, uso único).
- account_deletions (nova, fora de workspace): registro mínimo de conta excluída, guardado 5 anos
  (sha256 do e-mail, termos aceitos, datas). Decisão do Hugo, 12/12/2026.
- users.deletion_requested_at: exclusão pedida (conta bloqueada na hora, apagada em 15 dias).
- email_outbox.kind aceita confirmar_email, email_alterado, exclusao_pedida e conta_apagada.
Nenhum dado existente muda. Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0012'
down_revision: str | Sequence[str] | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIPOS_0007 = ("kind IN ('redefinir_senha', 'senha_alterada', 'google_vinculado', 'confirmar_cadastro', "
              "'conta_existente', 'demo_aviso', 'demo_apagada')")
TIPOS_0012 = ("kind IN ('redefinir_senha', 'senha_alterada', 'google_vinculado', 'confirmar_cadastro', "
              "'conta_existente', 'demo_aviso', 'demo_apagada', 'confirmar_email', 'email_alterado', "
              "'exclusao_pedida', 'conta_apagada')")


def upgrade() -> None:
    op.create_table('account_deletions',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('email_hash', sa.CHAR(length=64), nullable=False),
    sa.Column('terms_version', sa.Text(), nullable=True),
    sa.Column('terms_accepted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_account_deletions'))
    )
    op.create_index('ix_account_deletions_deleted_at', 'account_deletions', ['deleted_at'], unique=False)
    op.create_table('email_change_requests',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('token_hash', sa.CHAR(length=64), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('new_email', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_email_change_requests_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_email_change_requests')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_email_change_requests_token_hash'))
    )
    op.create_index('ix_email_change_requests_expires_at', 'email_change_requests', ['expires_at'], unique=False)
    op.create_index('ix_email_change_requests_user_id_created_at', 'email_change_requests', ['user_id', 'created_at'], unique=False)
    op.add_column('users', sa.Column('deletion_requested_at', sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f("ck_email_outbox_kind_valido"), "email_outbox", type_="check")
    op.create_check_constraint(op.f("ck_email_outbox_kind_valido"), "email_outbox", TIPOS_0012)


def downgrade() -> None:
    op.execute("DELETE FROM email_outbox WHERE kind IN "
               "('confirmar_email', 'email_alterado', 'exclusao_pedida', 'conta_apagada')")
    op.drop_constraint(op.f("ck_email_outbox_kind_valido"), "email_outbox", type_="check")
    op.create_check_constraint(op.f("ck_email_outbox_kind_valido"), "email_outbox", TIPOS_0007)
    op.drop_column('users', 'deletion_requested_at')
    op.drop_index('ix_email_change_requests_user_id_created_at', table_name='email_change_requests')
    op.drop_index('ix_email_change_requests_expires_at', table_name='email_change_requests')
    op.drop_table('email_change_requests')
    op.drop_index('ix_account_deletions_deleted_at', table_name='account_deletions')
    op.drop_table('account_deletions')
