"""Chamados de suporte (migração 0020, 24/12/2026).

- ``support_tickets``: o chamado de UMA pessoa dentro de UM espaço. ``status`` diz de quem é a vez:
  ``aberto`` (esperando a equipe), ``respondido`` (a equipe respondeu) e ``resolvido``. Mensagem
  nova da pessoa volta o chamado para ``aberto``.
- ``support_messages``: a conversa, em ordem de id. ``author`` é ``cliente`` ou ``equipe``; a equipe
  escreve pelo painel (/admin) ou pelo comando ``python -m app.cli responder-chamado``.

Tudo tem ``workspace_id``: some junto quando a conta é apagada e vai na cópia dos dados.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Identity, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import WorkspaceScoped
from app.db.types import DataHoraUTC

ASSUNTOS = ("importacao", "calculo", "cobranca", "acesso", "sugestao", "outro")
ESTADOS_CHAMADO = ("aberto", "respondido", "resolvido")
TAMANHO_TITULO_CHAMADO = 120
TAMANHO_MENSAGEM = 4000


class SupportTicket(WorkspaceScoped, Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        CheckConstraint("topic IN ('importacao', 'calculo', 'cobranca', 'acesso', 'sugestao', 'outro')",
                        name="assunto_valido"),
        CheckConstraint("status IN ('aberto', 'respondido', 'resolvido')", name="status_valido"),
        CheckConstraint("(status = 'aberto') = (waiting_since IS NOT NULL)", name="espera_so_aberto"),
        CheckConstraint(f"char_length(title) BETWEEN 1 AND {TAMANHO_TITULO_CHAMADO}", name="titulo_tamanho"),
        Index("ix_support_tickets_workspace_id_user_id_updated_at", "workspace_id", "user_id", "updated_at"),
        Index("ix_support_tickets_status_updated_at", "status", "updated_at"),
        Index("ix_support_tickets_waiting_since", "waiting_since",
              postgresql_where=text("waiting_since IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    topic: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(TAMANHO_TITULO_CHAMADO), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    # Desde quando a pessoa espera a equipe (0021). Só no "aberto". Mensagem nova de quem já espera não
    # mexe aqui: insistir não joga o chamado para o fim da fila.
    waiting_since: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class SupportMessage(WorkspaceScoped, Base):
    __tablename__ = "support_messages"
    __table_args__ = (
        CheckConstraint("author IN ('cliente', 'equipe')", name="autor_valido"),
        CheckConstraint(f"char_length(body) BETWEEN 1 AND {TAMANHO_MENSAGEM}", name="texto_tamanho"),
        Index("ix_support_messages_ticket_id_id", "ticket_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False)
    author: Mapped[str] = mapped_column(String(10), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
