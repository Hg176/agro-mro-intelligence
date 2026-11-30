"""P-7 mínimo: materials, material_master_data, movements e planning_parameters

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30

Tabelas que o motor V3 lê para a análise do material. Todas escopadas por workspace
(WorkspaceScoped); as filhas apontam para materials por (workspace_id, material_id).
LT, R, NS e cenário sem default (MAPA-DE-PORTE §4.1). Sem GRANT: o DML do agro_app
vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _q() -> sa.Numeric:
    return sa.Numeric(precision=18, scale=4)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _workspace(table: str) -> list[sa.SchemaItem]:
    return [
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"],
            name=op.f(f"fk_{table}_workspace_id_workspaces"), ondelete="RESTRICT",
        ),
    ]


def _fk_material(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["workspace_id", "material_id"], ["materials.workspace_id", "materials.id"],
        name=op.f(f"fk_{table}_workspace_id_material_id_materials"), ondelete="RESTRICT",
    )


def upgrade() -> None:
    op.create_table(
        "materials",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("code", sa.String(length=80), nullable=False),
        sa.Column("location", sa.String(length=80), nullable=False),
        sa.Column("short_description", sa.String(length=180), nullable=False),
        sa.Column("unit", sa.String(length=20), nullable=False),
        *_workspace("materials"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_materials")),
        sa.UniqueConstraint("workspace_id", "code", "location", name=op.f("uq_materials_workspace_id_code_location")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_materials_workspace_id_id")),
    )
    op.create_index(op.f("ix_materials_workspace_id"), "materials", ["workspace_id"])

    op.create_table(
        "material_master_data",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("material_id", sa.Integer(), nullable=False),
        sa.Column("registered_on", sa.Date(), nullable=True),
        sa.Column("initial_stock", _q(), nullable=True),
        sa.Column("initial_stock_date", sa.Date(), nullable=True),
        sa.Column("opening_balance_timing", sa.String(length=24), nullable=True),
        sa.Column("final_stock", _q(), nullable=True),
        sa.Column("final_stock_date", sa.Date(), nullable=True),
        sa.Column("maximum_stock", _q(), nullable=True),
        sa.Column("average_price", _q(), nullable=True),
        sa.Column("customer_abc", sa.String(length=10), nullable=True),
        sa.Column("xyz_criticality", sa.String(length=10), nullable=True),
        sa.Column("xyz_source", sa.String(length=30), nullable=True),
        sa.Column("purchasability", sa.Integer(), nullable=True),
        sa.Column("purchasability_source", sa.String(length=30), nullable=True),
        sa.Column("lead_time_days", sa.Integer(), nullable=True),
        *_workspace("material_master_data"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_material_master_data")),
        sa.UniqueConstraint("workspace_id", "material_id", name=op.f("uq_material_master_data_workspace_id_material_id")),
        _fk_material("material_master_data"),
    )
    op.create_index(op.f("ix_material_master_data_workspace_id"), "material_master_data", ["workspace_id"])

    op.create_table(
        "movements",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("material_id", sa.Integer(), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("direction", sa.String(length=3), nullable=False),
        sa.Column("quantity", _q(), nullable=False),
        sa.Column("unit_price", _q(), nullable=True),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("external_system", sa.String(length=30), nullable=True),
        sa.Column("external_type", sa.String(length=60), nullable=True),
        sa.Column("mapping_version", sa.Integer(), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=True),
        *_workspace("movements"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_movements")),
        _fk_material("movements"),
    )
    op.create_index(op.f("ix_movements_workspace_id"), "movements", ["workspace_id"])
    op.create_index(
        "ix_movements_workspace_material_day", "movements", ["workspace_id", "material_id", "occurred_on"]
    )

    op.create_table(
        "planning_parameters",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("material_id", sa.Integer(), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=True),
        sa.Column("service_level", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("service_level_source", sa.String(length=30), nullable=True),
        sa.Column("review_period_days", sa.Integer(), nullable=True),
        sa.Column("package_multiple", _q(), nullable=True),
        sa.Column("lead_time_std_dev", _q(), nullable=True),
        sa.Column("manual_safety_stock", _q(), nullable=True),
        sa.Column("manual_reorder_point", _q(), nullable=True),
        sa.Column("manual_maximum_stock", _q(), nullable=True),
        sa.Column("selected_scenario", sa.String(length=30), nullable=True),
        *_workspace("planning_parameters"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_planning_parameters")),
        sa.UniqueConstraint("workspace_id", "material_id", name=op.f("uq_planning_parameters_workspace_id_material_id")),
        _fk_material("planning_parameters"),
    )
    op.create_index(op.f("ix_planning_parameters_workspace_id"), "planning_parameters", ["workspace_id"])


def downgrade() -> None:
    for table in ("planning_parameters", "movements", "material_master_data"):
        op.drop_table(table)
    op.drop_table("materials")
