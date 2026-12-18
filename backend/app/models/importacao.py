"""Importação de planilhas e leitura da Visão geral (migração 0005).

Todas as tabelas são dado de cliente: WorkspaceScoped (workspace_id NOT NULL, FK RESTRICT, índice
começando por workspace_id) e Timestamps. Os vínculos entre elas são por (workspace_id, id): um
recibo não consegue apontar para o arquivo de outro espaço.

- ``import_files``: o arquivo recebido (D03-A01). ``public_id`` (uuid em texto) é o arquivo_id da
  API; ``storage_key`` é relativo a UPLOAD_DIR e NUNCA sai na API. O original fica guardado mesmo
  quando a leitura recusa (estado ``recusado`` com o motivo). ``mapeamento`` = o da última prévia
  (a confirmação revalida com ele).
- ``import_file_corrections``: valor corrigido na prévia, por (arquivo, linha, campo). Vazio é um
  valor (apaga a célula); a correção não altera o arquivo guardado.
- ``import_column_mappings``: mapeamento lembrado por (dataset, erp).
- ``import_loads``: o recibo de cada confirmação (D03-A03/A07). ``public_id`` é o carga_id da API.
  Estados: gravando, completed, blocked (linha inválida ou limite; nada aplicado), failed
  (exceção; nada aplicado). Até 100 erros guardados.
- ``visao_geral_leituras``: cache da Visão geral por (workspace_id, data_version).
- ``posicao_classes``: classes da coorte (ABC/PQR/N) de cada posição, gravadas pelo mesmo cálculo
  da Visão geral (migração 0014), por (workspace_id, data_version, material_id). A ficha e a
  análise de UMA posição leem daqui em vez de reclassificar o espaço inteiro.
- ``calculo_fila``: pedido de recálculo da Visão geral (migração 0011), uma linha por espaço e
  tipo. Estados: pendente → calculando → pronto | falhou (app/services/fila_calculo.py).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import Timestamps, WorkspaceScoped
from app.db.types import DataHoraUTC

DATASETS_IMPORTACAO = ("master_data", "movements", "pipeline")
ERPS = ("sap", "totvs", "senior", "outro")
ESTADOS_ARQUIVO = ("lido", "recusado", "confirmado")
MODOS = ("append", "replace")
ESTADOS_CARGA = ("gravando", "completed", "blocked", "failed")


def _em(valores: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in valores) + ")"


def _fk_arquivo() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["workspace_id", "arquivo_id"], ["import_files.workspace_id", "import_files.id"], ondelete="RESTRICT"
    )


def _usuario() -> Mapped[int]:
    return mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)


class ImportFile(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "import_files"
    __table_args__ = (
        CheckConstraint(f"dataset IN {_em(DATASETS_IMPORTACAO)}", name="dataset_valido"),
        CheckConstraint(f"erp IN {_em(ERPS)}", name="erp_valido"),
        CheckConstraint(f"estado IN {_em(ESTADOS_ARQUIVO)}", name="estado_valido"),
        UniqueConstraint("workspace_id", "public_id"),
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("storage_key"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), nullable=False)
    dataset: Mapped[str] = mapped_column(String(20), nullable=False)
    erp: Mapped[str] = mapped_column(String(10), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    abas: Mapped[list[str] | None] = mapped_column(JSONB)
    colunas: Mapped[list[str] | None] = mapped_column(JSONB)
    total_linhas: Mapped[int | None] = mapped_column(Integer)
    estado: Mapped[str] = mapped_column(String(12), nullable=False)
    motivo_recusa: Mapped[str | None] = mapped_column(Text)
    enviado_por: Mapped[int] = _usuario()
    mapeamento: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class ImportFileCorrection(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "import_file_corrections"
    __table_args__ = (
        UniqueConstraint("workspace_id", "arquivo_id", "linha", "campo"),
        _fk_arquivo(),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    arquivo_id: Mapped[int] = mapped_column(Integer, nullable=False)
    linha: Mapped[int] = mapped_column(Integer, nullable=False)
    campo: Mapped[str] = mapped_column(String(40), nullable=False)
    valor: Mapped[str] = mapped_column(Text, nullable=False)
    corrigido_por: Mapped[int] = _usuario()


class ImportColumnMapping(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "import_column_mappings"
    __table_args__ = (
        CheckConstraint(f"dataset IN {_em(DATASETS_IMPORTACAO)}", name="dataset_valido"),
        CheckConstraint(f"erp IN {_em(ERPS)}", name="erp_valido"),
        UniqueConstraint("workspace_id", "dataset", "erp"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(20), nullable=False)
    erp: Mapped[str] = mapped_column(String(10), nullable=False)
    mapeamento: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    atualizado_por: Mapped[int] = _usuario()


class ImportLoad(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "import_loads"
    __table_args__ = (
        CheckConstraint(f"dataset IN {_em(DATASETS_IMPORTACAO)}", name="dataset_valido"),
        CheckConstraint(f"modo IN {_em(MODOS)}", name="modo_valido"),
        CheckConstraint(f"estado IN {_em(ESTADOS_CARGA)}", name="estado_valido"),
        UniqueConstraint("workspace_id", "public_id"),
        UniqueConstraint("workspace_id", "id"),
        Index("ix_import_loads_workspace_id_iniciado_em", "workspace_id", "iniciado_em"),
        _fk_arquivo(),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), nullable=False)
    arquivo_id: Mapped[int] = mapped_column(Integer, nullable=False)
    dataset: Mapped[str] = mapped_column(String(20), nullable=False)
    modo: Mapped[str] = mapped_column(String(10), nullable=False)
    estado: Mapped[str] = mapped_column(String(12), nullable=False)
    linhas_recebidas: Mapped[int] = mapped_column(Integer, nullable=False)
    inseridas: Mapped[int] = mapped_column(Integer, nullable=False)
    atualizadas: Mapped[int] = mapped_column(Integer, nullable=False)
    duplicadas: Mapped[int] = mapped_column(Integer, nullable=False)
    recusadas: Mapped[int] = mapped_column(Integer, nullable=False)
    erros: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    resumo: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    motivo: Mapped[str | None] = mapped_column(Text)
    enviado_por: Mapped[int] = _usuario()
    iniciado_em: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    terminado_em: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    data_version_antes: Mapped[int] = mapped_column(Integer, nullable=False)
    data_version_depois: Mapped[int | None] = mapped_column(Integer)


class VisaoGeralLeitura(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "visao_geral_leituras"
    __table_args__ = (UniqueConstraint("workspace_id", "data_version"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    data_version: Mapped[int] = mapped_column(Integer, nullable=False)
    calculado_em: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    versao_calculo: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class PosicaoClasses(WorkspaceScoped, Base):
    __tablename__ = "posicao_classes"
    __table_args__ = (UniqueConstraint("workspace_id", "data_version", "material_id"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    data_version: Mapped[int] = mapped_column(Integer, nullable=False)
    material_id: Mapped[int] = mapped_column(Integer, nullable=False)
    classes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class CalculoFila(WorkspaceScoped, Timestamps, Base):
    __tablename__ = "calculo_fila"
    __table_args__ = (
        UniqueConstraint("workspace_id", "kind"),
        CheckConstraint("kind IN ('visao_geral')", name="kind_valido"),
        CheckConstraint("status IN ('pendente', 'calculando', 'pronto', 'falhou')", name="status_valido"),
        CheckConstraint("attempts >= 0", name="attempts_nao_negativo"),
        # O serviço só procura pendentes prontos para rodar: índice parcial pequeno.
        Index("ix_calculo_fila_pendentes", "next_attempt_at", "requested_at",
              postgresql_where=text("status = 'pendente'")),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    # Versão dos dados (workspaces.data_version) que o pedido quer ver calculada.
    data_version: Mapped[int] = mapped_column(Integer, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    requested_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DataHoraUTC, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    finished_at: Mapped[datetime | None] = mapped_column(DataHoraUTC)
    # Duração do último cálculo terminado (para medir e dimensionar a VPS).
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # Só o nome da exceção (ex.: MemoryError), nunca a mensagem nem dados do cliente.
    last_error: Mapped[str | None] = mapped_column(Text)
