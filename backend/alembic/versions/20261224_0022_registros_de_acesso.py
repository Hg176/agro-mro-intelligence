"""Registros de acesso por 6 meses (Marco Civil, art. 15) e inventário de consultas

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-24

- access_records: sessão, conta, IP, porta, primeiro e último uso em cada hora. Sem FK: o registro
  sobrevive à conta apagada;
- access_record_views: quem consultou os registros, quando e por quê (Decreto 8.771/2016, art. 13, III).
Duas tabelas novas e vazias: os acessos de antes desta migração não têm como ser recuperados.
Voltar (downgrade) apaga os registros guardados.
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


revision: str = '0022'
down_revision: str | Sequence[str] | None = '0021'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('access_records',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('session_ref', sa.Integer(), nullable=False),
    sa.Column('user_ref', sa.Integer(), nullable=False),
    sa.Column('email_hash', sa.CHAR(length=64), nullable=False),
    sa.Column('ip', sa.Text(), nullable=False),
    sa.Column('port', sa.Integer(), nullable=True),
    sa.Column('hour', sa.DateTime(timezone=True), nullable=False),
    sa.Column('first_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_access_records')),
    sa.UniqueConstraint('session_ref', 'ip', 'hour', name=op.f('uq_access_records_session_ref_ip_hour'))
    )
    op.create_index('ix_access_records_email_hash_first_at', 'access_records', ['email_hash', 'first_at'], unique=False)
    op.create_index('ix_access_records_user_ref_first_at', 'access_records', ['user_ref', 'first_at'], unique=False)
    op.create_index('ix_access_records_last_at', 'access_records', ['last_at'], unique=False)

    op.create_table('access_record_views',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('viewed_by', sa.String(length=120), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('email_hash', sa.CHAR(length=64), nullable=False),
    sa.Column('period_from', sa.DateTime(timezone=True), nullable=True),
    sa.Column('period_to', sa.DateTime(timezone=True), nullable=True),
    sa.Column('row_count', sa.Integer(), nullable=False),
    sa.Column('viewed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('duration_ms', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_access_record_views'))
    )


def downgrade() -> None:
    op.drop_table('access_record_views')
    op.drop_index('ix_access_records_last_at', table_name='access_records')
    op.drop_index('ix_access_records_user_ref_first_at', table_name='access_records')
    op.drop_index('ix_access_records_email_hash_first_at', table_name='access_records')
    op.drop_table('access_records')
