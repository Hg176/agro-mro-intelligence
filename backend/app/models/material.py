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

MaterialImage (migração 0003, D09 material_images): até 3 fotos por POSIÇÃO (material_id = SKU +
Local, como no protótipo). Os arquivos ficam em UPLOAD_DIR; aqui só as chaves de armazenamento.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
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
    # Anuláveis desde a 0005: posição criada por movimento sem Dados mestres fica sem descrição e
    # sem unidade; unidade ausente no MD fica NULL, SEM padrão (decisão do Hugo, 04/12/2026).
    short_description: Mapped[str | None] = mapped_column(String(180))
    unit: Mapped[str | None] = mapped_column(String(20))
    # Origem da unidade: customer (declarada na importação) ou NULL (sem unidade).
    unit_source: Mapped[str | None] = mapped_column(String(30))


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
        ForeignKeyConstraint(
            ["workspace_id", "import_load_id"], ["import_loads.workspace_id", "import_loads.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_movements_workspace_material_day", "workspace_id", "material_id", "occurred_on"),
        # Reimportar o mesmo arquivo não duplica (fingerprint por linha, D03-A04).
        Index("uq_movements_workspace_id_fingerprint", "workspace_id", "fingerprint", unique=True,
              postgresql_where=text("fingerprint IS NOT NULL")),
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
    # Recibo da carga que inseriu o movimento (NULL nos anteriores à 0005).
    import_load_id: Mapped[int | None] = mapped_column(Integer)


class PlanningParameter(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "planning_parameters"
    __table_args__ = (
        UniqueConstraint("workspace_id", "material_id"),
        _fk_material(),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    material_id: Mapped[int] = mapped_column(Integer, nullable=False)
    lead_time_days: Mapped[int | None] = mapped_column(Integer)
    # Origem do LT: master_data (propagado da importação) ou customer_manual (prevalece). NULL:
    # origem não registrada (anterior à 0005) ou sem LT.
    lead_time_source: Mapped[str | None] = mapped_column(String(30))
    service_level: Mapped[Decimal | None] = mapped_column(Percentual)
    service_level_source: Mapped[str | None] = mapped_column(String(30))
    review_period_days: Mapped[int | None] = mapped_column(Integer)
    package_multiple: Mapped[Decimal | None] = mapped_column(Quantidade)
    lead_time_std_dev: Mapped[Decimal | None] = mapped_column(Quantidade)
    manual_safety_stock: Mapped[Decimal | None] = mapped_column(Quantidade)
    manual_reorder_point: Mapped[Decimal | None] = mapped_column(Quantidade)
    manual_maximum_stock: Mapped[Decimal | None] = mapped_column(Quantidade)
    selected_scenario: Mapped[str | None] = mapped_column(String(30))


class MaterialImage(WorkspaceScoped, Timestamps, Base):
    """Foto de uma posição. position 1 é a capa (miniatura do cartão em Materiais).

    A unicidade de (workspace_id, material_id, position) é DEFERRABLE INITIALLY DEFERRED: a
    reordenação troca posições dentro de uma transação sem colidir no meio do caminho.
    storage_key/thumb_key são relativas a UPLOAD_DIR e nunca saem na API; original_name é só
    para exibir. mime_type, tamanho, dimensões e sha256 são do arquivo GRAVADO (WebP).
    storage_key/thumb_key valem no disco (UPLOAD_DIR) e no R2 (FOTOS_ARMAZENAMENTO=r2).
    """

    __tablename__ = "material_images"
    __table_args__ = (
        CheckConstraint("position BETWEEN 1 AND 3", name="position_1_a_3"),
        CheckConstraint("thumb_size_bytes >= 0", name="thumb_size_bytes_nao_negativo"),
        UniqueConstraint(
            "workspace_id", "material_id", "position", deferrable=True, initially="DEFERRED"
        ),
        UniqueConstraint("storage_key"),
        UniqueConstraint("thumb_key"),
        _fk_material(),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    material_id: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    thumb_key: Mapped[str] = mapped_column(String(255), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(40), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    # Miniatura (0009). Foto + miniatura entram na cota do espaço (app/services/cota.py).
    thumb_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)


class PipelineOrder(WorkspaceScoped, Timestamps, Base):
    """Pedido de compra em aberto (D03-A06, CONTEXTO §9.4; migração 0010).

    NÃO entra no saldo físico, na Trilha nem no motor: aparece só como aviso na ficha. Identidade
    (``fingerprint``): espaço + SKU + Local + data prevista + quantidade + número do pedido. O
    mesmo pedido em outra carga não duplica; valor e fornecedor informados atualizam o que existe.
    """

    __tablename__ = "pipeline_orders"
    __table_args__ = (
        _fk_material(),
        ForeignKeyConstraint(
            ["workspace_id", "import_load_id"], ["import_loads.workspace_id", "import_loads.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("workspace_id", "fingerprint"),
        Index("ix_pipeline_orders_workspace_material_dia", "workspace_id", "material_id", "expected_on"),
        CheckConstraint("quantity > 0", name="quantidade_positiva"),
        CheckConstraint("supply_value IS NULL OR supply_value >= 0", name="valor_nao_negativo"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    material_id: Mapped[int] = mapped_column(Integer, nullable=False)
    expected_on: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Quantidade, nullable=False)
    reference: Mapped[str | None] = mapped_column(String(60))
    supplier: Mapped[str | None] = mapped_column(String(160))
    # Valor total do pedido em R$ (não é preço unitário).
    supply_value: Mapped[Decimal | None] = mapped_column(Quantidade)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    import_load_id: Mapped[int | None] = mapped_column(Integer)
