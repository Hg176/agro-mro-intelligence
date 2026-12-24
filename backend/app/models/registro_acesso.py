"""Registros de acesso guardados por 6 meses (migração 0022; docs/operacao/registros-acesso.md).

O Marco Civil (Lei 12.965/2014, art. 5º, VIII, e art. 15) manda guardar a data e a hora de uso do
sistema a partir de um IP, sob sigilo, por 6 meses. O Decreto 8.771/2016 (art. 13) pede o mínimo de
dados, apagar no fim do prazo e um inventário de quem consultou os registros.

- ``access_records``: uma linha por sessão, IP e hora do relógio, com o primeiro e o último uso
  dentro dela. ``user_ref`` e ``session_ref`` não têm FK de propósito: o registro continua quando a
  conta é apagada, e aí só o ``email_hash`` (sha256) diz de quem era. Não guarda página, ação,
  aparelho, nome nem e-mail em claro.
- ``access_record_views``: o inventário. Cada consulta pelo comando ``consultar-acessos`` fica aqui:
  quem, por quê, o que pediu, quantas linhas saíram, quando e por quanto tempo.

As tentativas de entrada recusadas não ficam aqui: continuam em ``login_attempts`` por 24 h.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CHAR, BigInteger, Identity, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import DataHoraUTC


class AccessRecord(Base):
    __tablename__ = "access_records"
    __table_args__ = (
        UniqueConstraint("session_ref", "ip", "hour"),
        Index("ix_access_records_email_hash_first_at", "email_hash", "first_at"),
        Index("ix_access_records_user_ref_first_at", "user_ref", "first_at"),
        Index("ix_access_records_last_at", "last_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_ref: Mapped[int] = mapped_column(Integer, nullable=False)
    user_ref: Mapped[int] = mapped_column(Integer, nullable=False)
    email_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    ip: Mapped[str] = mapped_column(Text, nullable=False)
    # Porta de origem do primeiro uso da hora. Várias pessoas saem com o mesmo IPv4 (celular, CGNAT):
    # sem a porta, o provedor de internet não sabe qual delas era. NULL = o proxy não informou.
    port: Mapped[int | None] = mapped_column(Integer)
    hour: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    first_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    last_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)


class AccessRecordView(Base):
    __tablename__ = "access_record_views"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    viewed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    # O que foi pedido: a conta (hash, nunca o e-mail) e o período.
    email_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    period_from: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    period_to: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    viewed_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
