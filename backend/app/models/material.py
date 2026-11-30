"""P-7 mínimo: posição (SKU + Local), Dados Mestres, movimentos e parâmetros de planejamento.

Só as colunas que o motor V3 lê (analysis_context.MASTER_FIELDS, PARAMETER_FIELDS e
MOVEMENT_FIELDS) mais a identidade da posição. Base: models.py do protótipo (6b83059), com as
correções do MAPA-DE-PORTE §4:

- 4.1: lead_time_days, review_period_days, selected_scenario e service_level nascem anuláveis e
  SEM default. Ausente continua ausente; o motor devolve NC com motivo. Padrão, se houver, é
  regra do Sander.
- 4.6: toda tabela usa WorkspaceScoped (NOT NULL, FK RESTRICT, índice). Além disso, as tabelas
  filhas apontam para materials por (workspace_id, material_id): um movimento não consegue
  pertencer a um material de outro workspace.

SKU (code) e Local (location) são texto: zeros à esquerda são preservados. As demais colunas do
cadastro do protótipo (grupos, aplicação, criticidade, obsoleto...) entram com a importação.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Date,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import Timestamps, WorkspaceScoped
from app.db.types import Percentual, Quantidade


def _fk_material() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["workspace_id", "material_id"],
        ["materials.workspace_id", "materials.id"],
        ondelete="RESTRICT",
    )


class Material(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "materials"
    __table_args__ = (
        UniqueConstraint("workspace_id", "code", "location"),
        # Alvo das FKs compostas das tabelas filhas.
        UniqueConstraint("workspace_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    location: Mapped[str] = mapped_column(String(80), nullable=False)
    short_description: Mapped[str] = mapped_column(String(180), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)


class MaterialMasterData(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "material_master_data"
    __table_args__ = (
        UniqueConstraint("workspace_id", "material_id"),
        _fk_material(),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    material_id: Mapped[int] = mapped_column(Integer, nullable=False)
    registered_on: Mapped[date | None] = mapped_column(Date)
    initial_stock: Mapped[Decimal | None] = mapped_column(Quantidade)
    initial_stock_date: Mapped[date | None] = mapped_column(Date)
    opening_balance_timing: Mapped[str | None] = mapped_column(String(24))
    final_stock: Mapped[Decimal | None] = mapped_column(Quantidade)
    final_stock_date: Mapped[date | None] = mapped_column(Date)
    maximum_stock: Mapped[Decimal | None] = mapped_column(Quantidade)
    average_price: Mapped[Decimal | None] = mapped_column(Quantidade)
    customer_abc: Mapped[str | None] = mapped_column(String(10))
    xyz_criticality: Mapped[str | None] = mapped_column(String(10))
    xyz_source: Mapped[str | None] = mapped_column(String(30))
    purchasability: Mapped[int | None] = mapped_column(Integer)
    purchasability_source: Mapped[str | None] = mapped_column(String(30))
    lead_time_days: Mapped[int | None] = mapped_column(Integer)


class Movement(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "movements"
    __table_args__ = (
        _fk_material(),
        Index("ix_movements_workspace_material_day", "workspace_id", "material_id", "occurred_on"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    material_id: Mapped[int] = mapped_column(Integer, nullable=False)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    # IN/OUT. Sem CHECK, como no protótipo: direção desconhecida vira motivo no motor
    # (unrecognized_direction), não erro de banco que esconderia a linha.
    direction: Mapped[str] = mapped_column(String(3), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Quantidade, nullable=False)
    unit_price: Mapped[Decimal | None] = mapped_column(Quantidade)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    external_system: Mapped[str | None] = mapped_column(String(30))
    external_type: Mapped[str | None] = mapped_column(String(60))
    mapping_version: Mapped[int | None] = mapped_column(Integer)
    fingerprint: Mapped[str | None] = mapped_column(String(64))


class PlanningParameter(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "planning_parameters"
    __table_args__ = (
        UniqueConstraint("workspace_id", "material_id"),
        _fk_material(),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    material_id: Mapped[int] = mapped_column(Integer, nullable=False)
    lead_time_days: Mapped[int | None] = mapped_column(Integer)
    service_level: Mapped[Decimal | None] = mapped_column(Percentual)
    service_level_source: Mapped[str | None] = mapped_column(String(30))
    review_period_days: Mapped[int | None] = mapped_column(Integer)
    package_multiple: Mapped[Decimal | None] = mapped_column(Quantidade)
    lead_time_std_dev: Mapped[Decimal | None] = mapped_column(Quantidade)
    manual_safety_stock: Mapped[Decimal | None] = mapped_column(Quantidade)
    manual_reorder_point: Mapped[Decimal | None] = mapped_column(Quantidade)
    manual_maximum_stock: Mapped[Decimal | None] = mapped_column(Quantidade)
    selected_scenario: Mapped[str | None] = mapped_column(String(30))
