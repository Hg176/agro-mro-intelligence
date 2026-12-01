"""Fotos do material: material_images

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-30

Até 3 fotos por posição (material_id = SKU + Local, D09 material_images do protótipo). A capa é
position = 1. Arquivos em UPLOAD_DIR; aqui só as chaves (nunca expostas na API), o nome original
(só para exibir) e os dados do arquivo gravado (WebP). A unicidade da posição é DEFERRABLE
INITIALLY DEFERRED para a reordenação trocar posições numa transação. Escopada por workspace e
presa ao material por (workspace_id, material_id), como as tabelas da 0002. Sem GRANT.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "material_images",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("material_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("thumb_key", sa.String(length=255), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("position BETWEEN 1 AND 3", name=op.f("ck_material_images_position_1_a_3")),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"],
            name=op.f("fk_material_images_workspace_id_workspaces"), ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "material_id"], ["materials.workspace_id", "materials.id"],
            name=op.f("fk_material_images_workspace_id_material_id_materials"), ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_material_images")),
        sa.UniqueConstraint(
            "workspace_id", "material_id", "position",
            name=op.f("uq_material_images_workspace_id_material_id_position"),
            deferrable=True, initially="DEFERRED",
        ),
        sa.UniqueConstraint("storage_key", name=op.f("uq_material_images_storage_key")),
        sa.UniqueConstraint("thumb_key", name=op.f("uq_material_images_thumb_key")),
    )
    op.create_index(op.f("ix_material_images_workspace_id"), "material_images", ["workspace_id"])


def downgrade() -> None:
    op.drop_table("material_images")
