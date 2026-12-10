"""Fila de e-mail, recuperação de senha e entrada com Google

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-10

Tabelas novas (identidade da pessoa, fora de workspace; allowlist em tests/scope_guard.py):
- email_outbox: fila de e-mails (outbox no Postgres + worker). Destinatário e conteúdo são
  apagados quando o envio termina; fica o registro sem conteúdo.
- password_reset_tokens: sha256 do token do link "redefinir senha", uso único, 30 min.
- password_reset_requests: pedidos de "esqueci a senha" (sha256 do e-mail + IP) para o limite.
- google_login_requests: sha256 do "state" da ida ao Google, nonce e code_verifier (PKCE).

Alteração: users.google_sub (texto, único, NULL = sem Google).
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("google_sub", sa.Text(), nullable=True))
    op.create_unique_constraint(op.f("uq_users_google_sub"), "users", ["google_sub"])

    op.create_table(
        "email_outbox",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("to_email", sa.Text(), nullable=True),
        sa.Column("to_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('redefinir_senha', 'senha_alterada', 'google_vinculado')",
                           name=op.f("ck_email_outbox_kind_valido")),
        sa.CheckConstraint("status IN ('pendente', 'enviando', 'enviado', 'falhou', 'expirado')",
                           name=op.f("ck_email_outbox_status_valido")),
        sa.CheckConstraint(
            "status NOT IN ('pendente', 'enviando') OR (to_email IS NOT NULL AND payload IS NOT NULL)",
            name=op.f("ck_email_outbox_conteudo_ate_enviar"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_email_outbox_user_id_users"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_outbox")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_email_outbox_idempotency_key")),
    )
    op.create_index("ix_email_outbox_fila", "email_outbox", ["next_attempt_at"],
                    postgresql_where=sa.text("status IN ('pendente', 'enviando')"))
    op.create_index("ix_email_outbox_created_at", "email_outbox", ["created_at"])
    op.create_index(op.f("ix_email_outbox_user_id"), "email_outbox", ["user_id"])

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_password_reset_tokens_user_id_users"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_password_reset_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_password_reset_tokens_token_hash")),
    )
    op.create_index(op.f("ix_password_reset_tokens_user_id"), "password_reset_tokens", ["user_id"])

    op.create_table(
        "password_reset_requests",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("email_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("ip", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_password_reset_requests")),
    )
    op.create_index("ix_password_reset_requests_email_hash_created_at", "password_reset_requests",
                    ["email_hash", "created_at"])
    op.create_index("ix_password_reset_requests_ip_created_at", "password_reset_requests", ["ip", "created_at"])

    op.create_table(
        "google_login_requests",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("state_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("nonce", sa.Text(), nullable=False),
        sa.Column("code_verifier", sa.Text(), nullable=False),
        sa.Column("persistent", sa.Boolean(), nullable=False),
        sa.Column("return_to", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_google_login_requests")),
        sa.UniqueConstraint("state_hash", name=op.f("uq_google_login_requests_state_hash")),
    )


def downgrade() -> None:
    op.drop_table("google_login_requests")
    op.drop_table("password_reset_requests")
    op.drop_table("password_reset_tokens")
    op.drop_table("email_outbox")
    op.drop_constraint(op.f("uq_users_google_sub"), "users", type_="unique")
    op.drop_column("users", "google_sub")
