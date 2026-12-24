"""Uso do sistema para a tela Uso do painel da equipe

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-24

- usage_days: em quais dias cada pessoa usou o sistema logada (sem hora, sem tela, sem IP). Some
  com a conta (FK em cascata);
- screen_views_daily e site_visits_daily: só totais por dia, sem dizer quem;
- staff_log.action passa a aceitar 'viu_uso'.
Três tabelas novas e vazias: o uso de antes desta migração não tem como ser recuperado.
Voltar (downgrade) apaga o que foi contado.
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


revision: str = '0023'
down_revision: str | Sequence[str] | None = '0022'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACOES_0021 = ("action IN ('entrou', 'saiu', 'viu_chamados', 'viu_chamado', 'respondeu_chamado', "
              "'resolveu_chamado', 'viu_clientes', 'viu_cliente', 'desbloqueou_conta', 'cancelou_exclusao', "
              "'viu_cobranca', 'publicou_novidade', 'removeu_novidade'")


def _trocar_acoes(condicao: str) -> None:
    op.drop_constraint(op.f('ck_staff_log_acao_valida'), 'staff_log', type_='check')
    op.create_check_constraint(op.f('ck_staff_log_acao_valida'), 'staff_log', condicao)


def upgrade() -> None:
    op.create_table('usage_days',
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_usage_days_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'day', name=op.f('pk_usage_days'))
    )
    op.create_index('ix_usage_days_day', 'usage_days', ['day'], unique=False)
    op.create_table('screen_views_daily',
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('screen', sa.String(length=40), nullable=False),
    sa.Column('views', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('day', 'screen', name=op.f('pk_screen_views_daily'))
    )
    op.create_table('site_visits_daily',
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('page', sa.String(length=40), nullable=False),
    sa.Column('views', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('day', 'page', name=op.f('pk_site_visits_daily'))
    )
    _trocar_acoes(ACOES_0021 + ", 'viu_uso')")


def downgrade() -> None:
    op.execute("DELETE FROM staff_log WHERE action = 'viu_uso'")
    _trocar_acoes(ACOES_0021 + ")")
    op.drop_table('site_visits_daily')
    op.drop_table('screen_views_daily')
    op.drop_index('ix_usage_days_day', table_name='usage_days')
    op.drop_table('usage_days')
