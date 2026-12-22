"""Tabela workspaces: uma linha por tenant (espaço do cliente).

Só identidade nesta etapa. Plano, sku_limit e estado do workspace (ativo,
somente leitura etc.) entram no passo de limites/cobrança.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, Identity, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import DataHoraUTC


class Workspace(Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint(
            "plan_state IN ('demonstracao', 'ativo', 'somente_leitura', 'bloqueado')", name="plan_state_valido"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Estado do plano (CONTEXTO §16.1). SEM padrão: quem cria o workspace diz o estado. Depois,
    # muda pela cobrança (app/services/cobranca.py, só pelo webhook validado). bloqueado (0016):
    # estorno ou contestação no cartão; sem acesso aos dados, desbloqueio manual.
    plan_state: Mapped[str] = mapped_column(Text, nullable=False)
    # Versão dos dados do espaço: sobe 1 a cada carga completed (chave do cache da Visão geral).
    data_version: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DataHoraUTC, server_default=func.now(), nullable=False
    )
    # Último acesso de um membro (0007; gravado no máximo 1 vez por hora). A demonstração sem
    # acesso há 180 dias é apagada (Hugo e Sander, 10/12/2026). NULL = nunca acessado: vale
    # created_at.
    last_access_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    # Avisos de "sua demonstração vai ser apagada" já enviados desde o último acesso: 0, 1 (15
    # dias antes) ou 2 (1 dia antes). Volta a 0 quando alguém entra.
    demo_warnings_sent: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    demo_warned_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
