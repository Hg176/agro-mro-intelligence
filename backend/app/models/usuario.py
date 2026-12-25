"""Usuários, membros com papel, sessões e tentativas de login (migração 0004).

Não porta o ``users`` do protótipo (models.py:23, um usuário → um workspace anulável, CPF) nem o
security.py (token HMAC próprio e PBKDF2). Aqui:

- ``users``: identidade global; um usuário pode pertencer a vários workspaces. E-mail único sem
  diferenciar maiúsculas (índice em lower(email)). Sem CPF: entra com a tela Minha conta e a base
  legal definida (LGPD).
- ``workspace_members``: o vínculo usuário × workspace com papel (dono | analista | leitura).
  É dado do workspace (WorkspaceScoped).
- ``user_sessions``: sessão no servidor. O banco guarda só sha256 do token do cookie. workspace_id
  é NULL até o usuário escolher o espaço. Sem IP e sem user agent (o IP fica em
  ``access_records``, por 6 meses).
- ``login_attempts``: tentativas para o bloqueio (5 por e-mail, 30 por IP, em 15 min). O e-mail é
  guardado só como sha256 do e-mail normalizado, nunca em claro.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import Timestamps, WorkspaceScoped
from app.db.types import DataHoraUTC

PAPEIS = ("dono", "analista", "leitura")


class User(Timestamps, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    # "sub" da conta Google ligada (migração 0006). Único; NULL = sem Google. Ligado no primeiro
    # "Entrar com Google" de quem já tem conta com o mesmo e-mail (não há cadastro aberto).
    google_sub: Mapped[str | None] = mapped_column(Text, unique=True)
    # Aceite dos termos de uso e da política de privacidade (0007). NULL = conta criada pelo
    # comando criar-usuario (antes do cadastro aberto).
    terms_version: Mapped[str | None] = mapped_column(Text)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    # Exclusão pedida na tela Minha conta (0012): a conta fica bloqueada (is_active = false) na hora
    # e tudo é apagado 15 dias depois (python -m app.cli limpar-demos). NULL = sem pedido.
    deletion_requested_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    # Da equipe Agro MRO (0021): abre o painel /admin. Marcado SÓ pelo comando marcar-equipe na VPS;
    # nenhuma rota liga isto.
    is_staff: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


# E-mail único sem diferenciar maiúsculas (índice funcional).
Index("uq_users_email_lower", func.lower(User.email), unique=True)


class WorkspaceMember(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "workspace_members"
    __table_args__ = (
        CheckConstraint("role IN ('dono', 'analista', 'leitura')", name="role_valido"),
        UniqueConstraint("workspace_id", "user_id"),
        Index("ix_workspace_members_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    # Espaço escolhido; NULL até escolher (o usuário pode ter vários).
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    persistent: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    idle_expires_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    absolute_expires_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    # Rótulo do aparelho tirado do User-Agent no login ("Chrome no Windows"); nunca o UA inteiro.
    device_label: Mapped[str | None] = mapped_column(Text)
    # Painel da equipe (0021): até quando o acesso confirmado pelo link do e-mail vale NESTA sessão.
    staff_until: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    # "Online agora" (0024): último sinal da aba aberta e visível (a cada 30 s). Não renova a sessão.
    presence_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    __table_args__ = (
        Index("ix_login_attempts_email_hash_created_at", "email_hash", "created_at"),
        Index("ix_login_attempts_ip_created_at", "ip", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    email_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    ip: Mapped[str] = mapped_column(Text, nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
