"""Casos de controle: ação e observação interna do espaço para cada alerta (migração 0015).

D09 ``control_case_preferences`` (CONTEXTO §9 e §10.2). Uma linha por espaço e alerta (AM-*) que
o cliente mudou. Sem linha = o alerta usa a ação padrão Agro MRO (app.services.casos_controle).
Só texto: o diagnóstico, a gravidade e o limite de cada alerta continuam fixos nas regras Agro
MRO e não passam por aqui (nada disto entra no cálculo).
"""

from __future__ import annotations

from sqlalchemy import CheckConstraint, ForeignKey, Identity, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import Timestamps, WorkspaceScoped

TAMANHO_ACAO = 300
TAMANHO_OBSERVACAO = 500


class ControlCasePreference(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "control_case_preferences"
    __table_args__ = (
        CheckConstraint(f"char_length(action) BETWEEN 1 AND {TAMANHO_ACAO}", name="acao_tamanho"),
        CheckConstraint(f"note IS NULL OR char_length(note) BETWEEN 1 AND {TAMANHO_OBSERVACAO}",
                        name="observacao_tamanho"),
        UniqueConstraint("workspace_id", "case_code"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    case_code: Mapped[str] = mapped_column(String(12), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    alterado_por: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
