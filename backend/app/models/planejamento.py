"""Nível de serviço do espaço e Planejamento (migração 0008).

Nível de serviço (D09 service_level_rules; CONTEXTO §7):

- ``service_level_matrices``: uma linha por espaço que já mexeu na matriz. Sem linha = o espaço usa
  a matriz padrão V3 (origem "v3", versão 0). ``origem`` = "propria" quando o espaço tem matriz
  própria; ``versao`` sobe a cada escrita (concorrência: 409 se mudou).
- ``service_level_rules``: um caso declarado da matriz própria (PQR + ABC + XYZ). Caso sem linha
  na matriz própria = NC (D-P4-02, sem fallback silencioso). ``origem`` = "cliente" (meta
  digitada) ou "v3_adotada" (valor V3 copiado de propósito: na 1ª edição ou em "Adotar a V3").
- ``service_level_changes``: histórico de cada escrita (quem, quando, antes e depois).

Planejamento (D09 planning_cases / planning_events / planning_export_batches; CONTEXTO §10.7):

- ``planning_cases``: um caso por posição (SKU + Local). Estados do design: todo, analysis,
  testing, ready, validated, exported, applied, discarded. ``proposta`` guarda a simulação
  (antes → depois de ES/PP/EM, perfil, NS e a versão dos dados usada); ``data_version`` da
  simulação diz se ela ficou desatualizada. Simular não aplica, validar não aplica, exportar não
  confirma aplicação (D-17): nenhum destes muda planning_parameters.
- ``planning_events``: cada ação no caso (iniciar, simular, validar, exportar, aplicar).
- ``planning_export_batches``: lote do Excel de mudanças (id público UUID e quantos casos).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import Timestamps, WorkspaceScoped
from app.db.types import DataHoraUTC, Percentual

ORIGENS_MATRIZ = ("v3", "propria")
ORIGENS_CASO_NS = ("cliente", "v3_adotada")
ACOES_NS = ("salvar", "remover", "adotar_v3")
ESTADOS_CASO = ("todo", "analysis", "testing", "ready", "validated", "exported", "applied", "discarded")
ACOES_CASO = ("iniciar", "simular", "validar", "exportar", "aplicar")


def _em(valores: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in valores) + ")"


def _usuario(nullable: bool = False) -> Mapped[Any]:
    return mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=nullable)


class ServiceLevelMatrix(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "service_level_matrices"
    __table_args__ = (
        CheckConstraint(f"origem IN {_em(ORIGENS_MATRIZ)}", name="origem_valida"),
        UniqueConstraint("workspace_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    origem: Mapped[str] = mapped_column(String(10), nullable=False)
    versao: Mapped[int] = mapped_column(Integer, nullable=False)
    # Versão da referência V3 de onde os valores adotados vieram.
    referencia: Mapped[str] = mapped_column(String(80), nullable=False)


class ServiceLevelRule(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "service_level_rules"
    __table_args__ = (
        CheckConstraint("pqr IN ('P', 'Q', 'R', 'S', 'N')", name="pqr_valido"),
        CheckConstraint("abc IN ('A', 'B', 'C', 'D', 'N')", name="abc_valido"),
        CheckConstraint("xyz IN ('X', 'Y', 'Z')", name="xyz_valido"),
        CheckConstraint("case_code = pqr || abc || xyz", name="caso_coerente"),
        # Domínio do NS (CONTEXTO §7.2): 0 (decisão explícita) ou de 0,50 a menos de 1.
        CheckConstraint("service_level = 0 OR (service_level >= 0.5 AND service_level < 1)",
                        name="nivel_valido"),
        CheckConstraint(f"origem IN {_em(ORIGENS_CASO_NS)}", name="origem_valida"),
        UniqueConstraint("workspace_id", "case_code"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    case_code: Mapped[str] = mapped_column(String(3), nullable=False)
    pqr: Mapped[str] = mapped_column(String(1), nullable=False)
    abc: Mapped[str] = mapped_column(String(1), nullable=False)
    xyz: Mapped[str] = mapped_column(String(1), nullable=False)
    service_level: Mapped[Decimal] = mapped_column(Percentual, nullable=False)
    origem: Mapped[str] = mapped_column(String(12), nullable=False)
    versao: Mapped[int] = mapped_column(Integer, nullable=False)
    alterado_por: Mapped[int | None] = _usuario(nullable=True)


class ServiceLevelChange(WorkspaceScoped, Base):
    __tablename__ = "service_level_changes"
    __table_args__ = (
        CheckConstraint(f"acao IN {_em(ACOES_NS)}", name="acao_valida"),
        Index("ix_service_level_changes_workspace_id_em", "workspace_id", "em"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    acao: Mapped[str] = mapped_column(String(12), nullable=False)
    # NULL na adoção da V3 (vale para os 75 casos).
    case_code: Mapped[str | None] = mapped_column(String(3))
    antes: Mapped[Decimal | None] = mapped_column(Percentual)
    depois: Mapped[Decimal | None] = mapped_column(Percentual)
    versao_matriz: Mapped[int] = mapped_column(Integer, nullable=False)
    feito_por: Mapped[int] = _usuario()
    em: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)


class PlanningExportBatch(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "planning_export_batches"
    __table_args__ = (
        UniqueConstraint("workspace_id", "public_id"),
        UniqueConstraint("workspace_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), nullable=False)
    casos: Mapped[int] = mapped_column(Integer, nullable=False)
    emitido_por: Mapped[int] = _usuario()
    emitido_em: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)


class PlanningCase(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "planning_cases"
    __table_args__ = (
        CheckConstraint(f"status IN {_em(ESTADOS_CASO)}", name="status_valido"),
        # Um caso por posição (reabrir em novo ciclo fica para depois).
        UniqueConstraint("workspace_id", "material_id"),
        UniqueConstraint("workspace_id", "id"),
        ForeignKeyConstraint(["workspace_id", "material_id"], ["materials.workspace_id", "materials.id"],
                             ondelete="RESTRICT"),
        ForeignKeyConstraint(["workspace_id", "export_batch_id"],
                             ["planning_export_batches.workspace_id", "planning_export_batches.id"],
                             ondelete="RESTRICT"),
        Index("ix_planning_cases_workspace_id_status", "workspace_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    material_id: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    proposta: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # workspaces.data_version usada na simulação: diferente da atual = dados novos (stale).
    data_version: Mapped[int | None] = mapped_column(Integer)
    simulado_em: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    simulado_por: Mapped[int | None] = _usuario(nullable=True)
    validado_em: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    validado_por: Mapped[int | None] = _usuario(nullable=True)
    justificativa: Mapped[str | None] = mapped_column(Text)
    export_batch_id: Mapped[int | None] = mapped_column(Integer)
    exportado_em: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    aplicado_em: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    aplicado_por: Mapped[int | None] = _usuario(nullable=True)
    referencia_externa: Mapped[str | None] = mapped_column(String(120))
    criado_por: Mapped[int] = _usuario()


class PlanningEvent(WorkspaceScoped, Base):
    __tablename__ = "planning_events"
    __table_args__ = (
        CheckConstraint(f"acao IN {_em(ACOES_CASO)}", name="acao_valida"),
        ForeignKeyConstraint(["workspace_id", "case_id"], ["planning_cases.workspace_id", "planning_cases.id"],
                             ondelete="RESTRICT"),
        Index("ix_planning_events_workspace_id_case_id", "workspace_id", "case_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    case_id: Mapped[int] = mapped_column(Integer, nullable=False)
    acao: Mapped[str] = mapped_column(String(12), nullable=False)
    status_antes: Mapped[str | None] = mapped_column(String(12))
    status_depois: Mapped[str] = mapped_column(String(12), nullable=False)
    detalhes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    feito_por: Mapped[int] = _usuario()
    em: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
