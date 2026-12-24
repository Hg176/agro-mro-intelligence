"""Fila de e-mail, recuperação de senha e entrada com Google (migração 0006).

Nenhuma destas tabelas é dado de um espaço: tudo acontece antes de escolher o espaço ou é da
pessoa (assinatura por CPF). Por isso ficam na allowlist do guarda de workspace, com motivo.

- ``email_outbox``: a fila de e-mails (padrão "outbox"). A API só grava a linha na MESMA
  transação do que gerou o e-mail (ex.: o token de redefinição); o worker
  (``python -m app.email.worker``) pega as pendentes com ``FOR UPDATE SKIP LOCKED``, envia e marca.
  ``idempotency_key`` única: o mesmo evento nunca vira dois e-mails. Depois de enviado (ou de
  desistir), o destinatário e o conteúdo são apagados (``to_email`` e ``payload`` = NULL) e fica
  só o registro sem conteúdo (tipo, estado, tentativas, datas, sha256 do destinatário).
- ``password_reset_tokens``: o link de redefinição. O banco guarda só sha256 do token; uso único;
  vale 30 minutos; pedir de novo invalida o anterior.
- ``password_reset_requests``: cada pedido de "esqueci a senha" (sha256 do e-mail + IP), para o
  limite de pedidos. Apagado depois de 24 h.
- ``google_login_requests``: o "state" de cada ida ao Google (só sha256), com o nonce e o
  code_verifier do PKCE. Uso único, vale 10 minutos. Migração 0007: ``create_account`` e
  ``terms_version`` quando a ida ao Google veio de "Criar conta" (aceite dos termos já dado).
- ``email_change_requests`` (0012): a troca de e-mail pela tela Minha conta esperando o clique no
  link enviado ao e-mail NOVO. O banco guarda o sha256 do token e o e-mail novo. Vale 24 h, uso
  único; pedir de novo invalida o anterior. Apagado 1 dia depois de vencer (limpeza do worker).
- ``account_deletions`` (0012): o registro mínimo de cada conta excluída, guardado 5 anos (decisão
  do Hugo, 12/12/2026): sha256 do e-mail (o "e-mail embaralhado"), versão e data do aceite dos
  termos, quando a exclusão foi pedida e quando foi feita. Nada mais da pessoa.
- ``signup_requests`` (0007): o cadastro por e-mail esperando a confirmação. O banco guarda o
  sha256 do token do link, o nome, o e-mail, o hash Argon2id da senha e a versão dos termos
  aceita. Vale 24 h, uso único. Apagado 1 dia depois de vencer (limpeza do worker).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import DataHoraUTC

TIPOS_EMAIL = ("redefinir_senha", "senha_alterada", "google_vinculado", "confirmar_cadastro", "conta_existente",
               "demo_aviso", "demo_apagada", "confirmar_email", "email_alterado", "exclusao_pedida", "conta_apagada",
               "suporte_equipe", "suporte_resposta", "painel_acesso")
ESTADOS_EMAIL = ("pendente", "enviando", "enviado", "falhou", "expirado")


class EmailOutbox(Base):
    __tablename__ = "email_outbox"
    __table_args__ = (
        CheckConstraint("kind IN ('redefinir_senha', 'senha_alterada', 'google_vinculado', 'confirmar_cadastro', "
                        "'conta_existente', 'demo_aviso', 'demo_apagada', 'confirmar_email', 'email_alterado', "
                        "'exclusao_pedida', 'conta_apagada', 'suporte_equipe', 'suporte_resposta', "
                        "'painel_acesso')", name="kind_valido"),
        CheckConstraint("status IN ('pendente', 'enviando', 'enviado', 'falhou', 'expirado')",
                        name="status_valido"),
        # Enquanto vai ser enviado, precisa do destinatário e do conteúdo.
        CheckConstraint("status NOT IN ('pendente', 'enviando') OR (to_email IS NOT NULL AND payload IS NOT NULL)",
                        name="conteudo_ate_enviar"),
        # O worker só procura pendentes e "enviando" com prazo vencido: índice parcial pequeno.
        Index("ix_email_outbox_fila", "next_attempt_at",
              postgresql_where=text("status IN ('pendente', 'enviando')")),
        Index("ix_email_outbox_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    to_email: Mapped[str | None] = mapped_column(Text)
    to_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    # Depois disso o e-mail não serve mais (ex.: o link venceu): vira "expirado" sem enviar.
    expires_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    # Só um código curto (ex.: smtp_4xx, timeout), nunca a resposta do servidor nem o conteúdo.
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    finished_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    # Usado OU substituído por um pedido mais novo (o link antigo deixa de valer).
    used_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class PasswordResetRequest(Base):
    __tablename__ = "password_reset_requests"
    __table_args__ = (
        Index("ix_password_reset_requests_email_hash_created_at", "email_hash", "created_at"),
        Index("ix_password_reset_requests_ip_created_at", "ip", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    email_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    ip: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)


class GoogleLoginRequest(Base):
    __tablename__ = "google_login_requests"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    state_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    nonce: Mapped[str] = mapped_column(Text, nullable=False)
    code_verifier: Mapped[str] = mapped_column(Text, nullable=False)
    persistent: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Para onde voltar depois de entrar (só /app/...; conferido de novo na volta).
    return_to: Mapped[str | None] = mapped_column(Text)
    # Veio de "Criar conta" (0007): sem conta com esse Google/e-mail, cria a conta e a demonstração.
    create_account: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    terms_version: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class SignupRequest(Base):
    __tablename__ = "signup_requests"
    __table_args__ = (
        Index("ix_signup_requests_email_hash_created_at", "email_hash", "created_at"),
        Index("ix_signup_requests_ip_created_at", "ip", "created_at"),
        Index("ix_signup_requests_expires_at", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    # NULL quando o e-mail já tem conta (não há link; o pedido fica só para o limite).
    token_hash: Mapped[str | None] = mapped_column(CHAR(64), unique=True)
    email_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    email: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    password_hash: Mapped[str | None] = mapped_column(Text)
    terms_version: Mapped[str] = mapped_column(Text, nullable=False)
    ip: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class EmailChangeRequest(Base):
    __tablename__ = "email_change_requests"
    __table_args__ = (
        Index("ix_email_change_requests_user_id_created_at", "user_id", "created_at"),
        Index("ix_email_change_requests_expires_at", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    new_email: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    # Usado OU substituído por um pedido mais novo (o link antigo deixa de valer).
    used_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class AccountDeletion(Base):
    __tablename__ = "account_deletions"
    __table_args__ = (Index("ix_account_deletions_deleted_at", "deleted_at"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    email_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    terms_version: Mapped[str | None] = mapped_column(Text)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    requested_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    deleted_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
