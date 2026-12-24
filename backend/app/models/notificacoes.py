"""Notificações do sino (migração 0019). Escopo escolhido pelo Hugo em 23/12/2026: só no app, sem e-mail.

- ``notifications``: o aviso de UMA pessoa dentro de UM espaço (casos de controle, plano,
  resposta do suporte desde a 0020). A
  ``key`` impede o mesmo aviso duas vezes (webhook repetido, recálculo da mesma versão).
- ``alert_states``: as posições (material_id) que estavam em cada alerta no último cálculo do
  espaço. O próximo cálculo compara com isto para saber quais posições ENTRARAM no alerta.
- ``notification_preferences``: alerta que a pessoa desligou no sino. Sem linha = ligado.
- ``news`` e ``news_reads``: novidades do Agro MRO publicadas pela equipe (comando
  ``python -m app.cli publicar-novidade``) para todas as pessoas. Não são dado de espaço nenhum:
  ficam na allowlist do guarda de workspace (tests/scope_guard.py).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Identity, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import WorkspaceScoped
from app.db.types import DataHoraUTC

TIPOS_NOTIFICACAO = ("casos", "plano", "suporte")
TAMANHO_TITULO = 120
TAMANHO_TEXTO = 1000


class Notification(WorkspaceScoped, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("kind IN ('casos', 'plano', 'suporte')", name="tipo_valido"),
        UniqueConstraint("workspace_id", "user_id", "key"),
        Index("ix_notifications_workspace_id_user_id_created_at", "workspace_id", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(TAMANHO_TITULO), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    link: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class AlertState(WorkspaceScoped, Base):
    __tablename__ = "alert_states"
    __table_args__ = (UniqueConstraint("workspace_id", "case_code"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    case_code: Mapped[str] = mapped_column(String(12), nullable=False)
    # Lista ordenada dos material_id com o alerta ativo.
    material_ids: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    data_version: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)


class NotificationPreference(WorkspaceScoped, Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", "case_code"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    case_code: Mapped[str] = mapped_column(String(12), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)


class News(Base):
    __tablename__ = "news"
    __table_args__ = (
        CheckConstraint(f"char_length(title) BETWEEN 1 AND {TAMANHO_TITULO}", name="titulo_tamanho"),
        CheckConstraint(f"char_length(body) BETWEEN 1 AND {TAMANHO_TEXTO}", name="texto_tamanho"),
        Index("ix_news_published_at", "published_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    title: Mapped[str] = mapped_column(String(TAMANHO_TITULO), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    link: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    removed_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)


class NewsRead(Base):
    __tablename__ = "news_reads"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    news_id: Mapped[int] = mapped_column(ForeignKey("news.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
