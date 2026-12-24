"""Uso do sistema para a tela Uso do painel da equipe (migração 0023; docs/operacao/painel-admin.md).

Feito em casa: sem Google Analytics, sem cookie novo, sem IP, sem aparelho.

- ``usage_days``: em quais dias (horário de Cuiabá) cada pessoa usou o sistema logada. Uma linha por
  pessoa por dia, nada mais (nem hora, nem tela). Some junto com a conta (FK em cascata). Guardado
  13 meses (``services/uso.py``).
- ``screen_views_daily``: quantas vezes cada tela do app foi aberta em cada dia. Só o total: não diz
  quem abriu.
- ``site_visits_daily``: quantas vezes a página inicial (landing) e a de criar conta foram abertas
  em cada dia. Só o total, sem cookie: não separa pessoas novas de quem voltou.

As contas da equipe não são contadas. Os registros de acesso com IP (``access_records``, Marco Civil)
são outra coisa e não alimentam esta tela.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import Date, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UsageDay(Base):
    __tablename__ = "usage_days"
    __table_args__ = (Index("ix_usage_days_day", "day"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)


class ScreenViewDay(Base):
    __tablename__ = "screen_views_daily"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    screen: Mapped[str] = mapped_column(String(40), primary_key=True)
    views: Mapped[int] = mapped_column(Integer, nullable=False)


class SiteVisitDay(Base):
    __tablename__ = "site_visits_daily"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    page: Mapped[str] = mapped_column(String(40), primary_key=True)
    views: Mapped[int] = mapped_column(Integer, nullable=False)
