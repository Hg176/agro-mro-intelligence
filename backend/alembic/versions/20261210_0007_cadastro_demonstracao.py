"""Cadastro aberto com demonstração

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-10

- signup_requests (nova, fora de workspace; allowlist em tests/scope_guard.py): cadastro por
  e-mail esperando confirmação (sha256 do token, nome, e-mail, hash da senha, versão dos termos).
- users.terms_version / terms_accepted_at: aceite dos termos e da privacidade.
- workspaces.last_access_at / demo_warnings_sent / demo_warned_at: apagar a demonstração depois
  de 180 dias sem acesso, com avisos 15 e 1 dia antes (Hugo e Sander, 10/12/2026).
- google_login_requests.create_account / terms_version: ida ao Google vinda de "Criar conta".
- email_outbox.kind aceita confirmar_cadastro, conta_existente, demo_aviso e demo_apagada.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIPOS_0006 = "kind IN ('redefinir_senha', 'senha_alterada', 'google_vinculado')"
TIPOS_0007 = ("kind IN ('redefinir_senha', 'senha_alterada', 'google_vinculado', 'confirmar_cadastro', "
              "'conta_existente', 'demo_aviso', 'demo_apagada')")


def upgrade() -> None:
    op.add_column("users", sa.Column("terms_version", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("terms_accepted_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("workspaces", sa.Column("last_access_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("workspaces", sa.Column("demo_warnings_sent", sa.Integer(), server_default=sa.text("0"),
                                          nullable=False))
    op.add_column("workspaces", sa.Column("demo_warned_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("google_login_requests", sa.Column("create_account", sa.Boolean(),
                                                     server_default=sa.text("false"), nullable=False))
    op.add_column("google_login_requests", sa.Column("terms_version", sa.Text(), nullable=True))

    op.drop_constraint(op.f("ck_email_outbox_kind_valido"), "email_outbox", type_="check")
    op.create_check_constraint(op.f("ck_email_outbox_kind_valido"), "email_outbox", TIPOS_0007)

    op.create_table(
        "signup_requests",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("token_hash", sa.CHAR(64), nullable=True),
        sa.Column("email_hash", sa.CHAR(64), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("terms_version", sa.Text(), nullable=False),
        sa.Column("ip", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signup_requests")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_signup_requests_token_hash")),
    )
    op.create_index("ix_signup_requests_email_hash_created_at", "signup_requests", ["email_hash", "created_at"])
    op.create_index("ix_signup_requests_ip_created_at", "signup_requests", ["ip", "created_at"])
    op.create_index("ix_signup_requests_expires_at", "signup_requests", ["expires_at"])


def downgrade() -> None:
    op.drop_table("signup_requests")
    op.execute("DELETE FROM email_outbox WHERE kind IN ('confirmar_cadastro', 'conta_existente', "
               "'demo_aviso', 'demo_apagada')")
    op.drop_constraint(op.f("ck_email_outbox_kind_valido"), "email_outbox", type_="check")
    op.create_check_constraint(op.f("ck_email_outbox_kind_valido"), "email_outbox", TIPOS_0006)
    op.drop_column("google_login_requests", "terms_version")
    op.drop_column("google_login_requests", "create_account")
    op.drop_column("workspaces", "demo_warned_at")
    op.drop_column("workspaces", "demo_warnings_sent")
    op.drop_column("workspaces", "last_access_at")
    op.drop_column("users", "terms_accepted_at")
    op.drop_column("users", "terms_version")
