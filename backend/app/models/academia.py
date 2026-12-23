"""Academia: aulas que a pessoa marcou como concluídas (migração 0018).

O catálogo das aulas (título, resumo, ordem, vídeo) NÃO fica no banco: é o arquivo versionado
app/data/academia.json. Aqui só fica o progresso. Uma linha = aula concluída; sem linha = não
concluída. A aula é guardada pelo ``slug``, que por isso nunca muda depois de publicado.
Base: D09 ``lesson_progress`` do protótipo do Sander.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Identity, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import WorkspaceScoped
from app.db.types import DataHoraUTC


class LessonCompletion(WorkspaceScoped, Base):
    __tablename__ = "lesson_completions"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", "lesson_slug"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    lesson_slug: Mapped[str] = mapped_column(String(80), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
