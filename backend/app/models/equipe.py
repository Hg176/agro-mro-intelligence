"""Painel da equipe (migração 0021, 24/12/2026; docs/operacao/painel-admin.md).

Quem é da equipe: ``users.is_staff``, marcado SÓ por comando na VPS (``marcar-equipe``). Ser dono do
próprio espaço não dá acesso. A confirmação por e-mail vale para uma sessão
(``user_sessions.staff_until``).

- ``staff_access_tokens``: o link de confirmação. O banco guarda só o sha256 do token; uso único, 15
  minutos, e só vale na MESMA sessão (navegador) que pediu.
- ``staff_log``: quem da equipe abriu ou fez o quê, quando e em qual cliente. ``account_ref`` é o
  número do espaço, sem FK de propósito: o registro continua quando a conta do cliente é apagada, e
  aí o número não leva a ninguém. Nunca guarda nome, e-mail ou texto de cliente. Guardado 1 ano.
- ``closed_accounts``: o que os números do negócio precisam de uma conta que foi apagada (datas, sem
  nada da pessoa). Sem isto, a demonstração apagada sumiria da conta de "quantas viram assinatura".

Nenhuma das três é dado de um espaço: ficam na allowlist do guarda de workspace, com motivo.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import CHAR, CheckConstraint, Date, ForeignKey, Identity, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import DataHoraUTC

ACOES_EQUIPE = (
    "entrou", "saiu", "viu_chamados", "viu_chamado", "respondeu_chamado", "resolveu_chamado", "viu_clientes",
    "viu_cliente", "desbloqueou_conta", "cancelou_exclusao", "viu_cobranca", "publicou_novidade",
    "removeu_novidade", "viu_uso",
)


class StaffAccessToken(Base):
    __tablename__ = "staff_access_tokens"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("user_sessions.id", ondelete="CASCADE"), nullable=False,
                                            index=True)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    # Usado OU substituído por um pedido mais novo (o link antigo deixa de valer).
    used_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class StaffLog(Base):
    __tablename__ = "staff_log"
    __table_args__ = (
        CheckConstraint(
            "action IN ('entrou', 'saiu', 'viu_chamados', 'viu_chamado', 'respondeu_chamado', 'resolveu_chamado', "
            "'viu_clientes', 'viu_cliente', 'desbloqueou_conta', 'cancelou_exclusao', 'viu_cobranca', "
            "'publicou_novidade', 'removeu_novidade', 'viu_uso')", name="acao_valida"),
        Index("ix_staff_log_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    # Nome de quem é da equipe no momento: continua legível se a conta sair da equipe.
    user_name: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    account_ref: Mapped[int | None] = mapped_column(Integer)
    # Número do chamado ou da novidade. Nunca o texto.
    item_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)


class ClosedAccount(Base):
    __tablename__ = "closed_accounts"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    account_ref: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    opened_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    first_paid_on: Mapped[date | None] = mapped_column(Date)
    # Cancelou a assinatura, ou a conta paga foi apagada sem cancelar antes. NULL = nunca pagou.
    canceled_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    closed_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
