"""Importação de planilhas e cache da Visão geral

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-04

Tabelas novas (todas escopadas por workspace, com created_at/updated_at):
- import_files: arquivo recebido (original guardado em UPLOAD_DIR/importacoes, mesmo se recusado);
- import_file_corrections: correções da prévia por (arquivo, linha, campo);
- import_column_mappings: mapeamento lembrado por (dataset, erp);
- import_loads: recibo de cada confirmação (gravando | completed | blocked | failed);
- visao_geral_leituras: cache da Visão geral por (workspace_id, data_version).

Alterações:
- workspaces.data_version (contador, NOT NULL, default 0);
- materials.short_description e materials.unit passam a aceitar NULL (sem unidade não há padrão,
  decisão do Hugo de 04/12/2026); materials.unit_source;
- movements.import_load_id (FK composta para import_loads; NULL no que já existe) e índice único
  parcial (workspace_id, fingerprint) WHERE fingerprint IS NOT NULL;
- planning_parameters.lead_time_source (master_data | customer_manual | NULL).

O downgrade volta materials.unit/short_description a NOT NULL: falha (de propósito) se houver
posição sem unidade ou sem descrição, em vez de inventar um valor.
Sem GRANT: o DML do agro_app vem do DEFAULT PRIVILEGES da Fase A.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DATASETS = "('master_data', 'movements')"
ERPS = "('sap', 'totvs', 'senior', 'outro')"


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


def _usuario(table: str, coluna: str) -> list[sa.SchemaItem]:
    return [
        sa.Column(coluna, sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint([coluna], ["users.id"], name=op.f(f"fk_{table}_{coluna}_users"), ondelete="RESTRICT"),
    ]


def _fk_arquivo(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["workspace_id", "arquivo_id"], ["import_files.workspace_id", "import_files.id"],
        name=op.f(f"fk_{table}_workspace_id_arquivo_id_import_files"), ondelete="RESTRICT",
    )


def upgrade() -> None:
    op.add_column("workspaces", sa.Column("data_version", sa.Integer(), server_default=sa.text("0"), nullable=False))

    op.alter_column("materials", "short_description", existing_type=sa.String(length=180), nullable=True)
    op.alter_column("materials", "unit", existing_type=sa.String(length=20), nullable=True)
    op.add_column("materials", sa.Column("unit_source", sa.String(length=30), nullable=True))
    op.add_column("planning_parameters", sa.Column("lead_time_source", sa.String(length=30), nullable=True))

    op.create_table(
        "import_files",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("public_id", sa.String(length=36), nullable=False),
        sa.Column("dataset", sa.String(length=20), nullable=False),
        sa.Column("erp", sa.String(length=10), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("abas", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("colunas", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("total_linhas", sa.Integer(), nullable=True),
        sa.Column("estado", sa.String(length=12), nullable=False),
        sa.Column("motivo_recusa", sa.Text(), nullable=True),
        *_usuario("import_files", "enviado_por"),
        sa.Column("mapeamento", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        *_workspace("import_files"),
        *_timestamps(),
        sa.CheckConstraint(f"dataset IN {DATASETS}", name=op.f("ck_import_files_dataset_valido")),
        sa.CheckConstraint(f"erp IN {ERPS}", name=op.f("ck_import_files_erp_valido")),
        sa.CheckConstraint("estado IN ('lido', 'recusado', 'confirmado')", name=op.f("ck_import_files_estado_valido")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_files")),
        sa.UniqueConstraint("workspace_id", "public_id", name=op.f("uq_import_files_workspace_id_public_id")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_import_files_workspace_id_id")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_import_files_storage_key")),
    )
    op.create_index(op.f("ix_import_files_workspace_id"), "import_files", ["workspace_id"])

    op.create_table(
        "import_file_corrections",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("arquivo_id", sa.Integer(), nullable=False),
        sa.Column("linha", sa.Integer(), nullable=False),
        sa.Column("campo", sa.String(length=40), nullable=False),
        sa.Column("valor", sa.Text(), nullable=False),
        *_usuario("import_file_corrections", "corrigido_por"),
        *_workspace("import_file_corrections"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_file_corrections")),
        sa.UniqueConstraint("workspace_id", "arquivo_id", "linha", "campo",
                            name=op.f("uq_import_file_corrections_workspace_id_arquivo_id_linha_campo")),
        _fk_arquivo("import_file_corrections"),
    )
    op.create_index(op.f("ix_import_file_corrections_workspace_id"), "import_file_corrections", ["workspace_id"])

    op.create_table(
        "import_column_mappings",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("dataset", sa.String(length=20), nullable=False),
        sa.Column("erp", sa.String(length=10), nullable=False),
        sa.Column("mapeamento", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        *_usuario("import_column_mappings", "atualizado_por"),
        *_workspace("import_column_mappings"),
        *_timestamps(),
        sa.CheckConstraint(f"dataset IN {DATASETS}", name=op.f("ck_import_column_mappings_dataset_valido")),
        sa.CheckConstraint(f"erp IN {ERPS}", name=op.f("ck_import_column_mappings_erp_valido")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_column_mappings")),
        sa.UniqueConstraint("workspace_id", "dataset", "erp",
                            name=op.f("uq_import_column_mappings_workspace_id_dataset_erp")),
    )
    op.create_index(op.f("ix_import_column_mappings_workspace_id"), "import_column_mappings", ["workspace_id"])

    op.create_table(
        "import_loads",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("public_id", sa.String(length=36), nullable=False),
        sa.Column("arquivo_id", sa.Integer(), nullable=False),
        sa.Column("dataset", sa.String(length=20), nullable=False),
        sa.Column("modo", sa.String(length=10), nullable=False),
        sa.Column("estado", sa.String(length=12), nullable=False),
        sa.Column("linhas_recebidas", sa.Integer(), nullable=False),
        sa.Column("inseridas", sa.Integer(), nullable=False),
        sa.Column("atualizadas", sa.Integer(), nullable=False),
        sa.Column("duplicadas", sa.Integer(), nullable=False),
        sa.Column("recusadas", sa.Integer(), nullable=False),
        sa.Column("erros", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("resumo", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("motivo", sa.Text(), nullable=True),
        *_usuario("import_loads", "enviado_por"),
        sa.Column("iniciado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("terminado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("data_version_antes", sa.Integer(), nullable=False),
        sa.Column("data_version_depois", sa.Integer(), nullable=True),
        *_workspace("import_loads"),
        *_timestamps(),
        sa.CheckConstraint(f"dataset IN {DATASETS}", name=op.f("ck_import_loads_dataset_valido")),
        sa.CheckConstraint("modo IN ('append', 'replace')", name=op.f("ck_import_loads_modo_valido")),
        sa.CheckConstraint("estado IN ('gravando', 'completed', 'blocked', 'failed')",
                           name=op.f("ck_import_loads_estado_valido")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_loads")),
        sa.UniqueConstraint("workspace_id", "public_id", name=op.f("uq_import_loads_workspace_id_public_id")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_import_loads_workspace_id_id")),
        _fk_arquivo("import_loads"),
    )
    op.create_index(op.f("ix_import_loads_workspace_id"), "import_loads", ["workspace_id"])
    op.create_index("ix_import_loads_workspace_id_iniciado_em", "import_loads", ["workspace_id", "iniciado_em"])

    op.create_table(
        "visao_geral_leituras",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("data_version", sa.Integer(), nullable=False),
        sa.Column("calculado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("versao_calculo", sa.String(length=80), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        *_workspace("visao_geral_leituras"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visao_geral_leituras")),
        sa.UniqueConstraint("workspace_id", "data_version", name=op.f("uq_visao_geral_leituras_workspace_id_data_version")),
    )
    op.create_index(op.f("ix_visao_geral_leituras_workspace_id"), "visao_geral_leituras", ["workspace_id"])

    op.add_column("movements", sa.Column("import_load_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_movements_workspace_id_import_load_id_import_loads"), "movements", "import_loads",
        ["workspace_id", "import_load_id"], ["workspace_id", "id"], ondelete="RESTRICT",
    )
    op.create_index("uq_movements_workspace_id_fingerprint", "movements", ["workspace_id", "fingerprint"],
                    unique=True, postgresql_where=sa.text("fingerprint IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("uq_movements_workspace_id_fingerprint", table_name="movements")
    op.drop_constraint(op.f("fk_movements_workspace_id_import_load_id_import_loads"), "movements", type_="foreignkey")
    op.drop_column("movements", "import_load_id")
    for table in ("visao_geral_leituras", "import_loads", "import_column_mappings", "import_file_corrections",
                  "import_files"):
        op.drop_table(table)
    op.drop_column("planning_parameters", "lead_time_source")
    op.drop_column("materials", "unit_source")
    op.alter_column("materials", "unit", existing_type=sa.String(length=20), nullable=False)
    op.alter_column("materials", "short_description", existing_type=sa.String(length=180), nullable=False)
    op.drop_column("workspaces", "data_version")
