"""Cota de armazenamento por espaço (decisão do Hugo, 14/12/2026).

- Conta junto: fotos dos materiais (foto completa + miniatura) e planilhas guardadas da
  importação (inclusive as recusadas, que também ficam no disco).
- Limite: COTA_ESPACO_GB (padrão 10) nos planos pagos e COTA_DEMONSTRACAO_MB (padrão 500) na
  demonstração. Unidades decimais (1 GB = 1.000.000.000 bytes), as mesmas da tela.
- Na demonstração, planilha confirmada não conta: o arquivo original é apagado depois da carga.
- ``conferir`` recusa o envio que passaria do limite. Dois envios ao mesmo tempo podem passar
  juntos do limite por alguns MB (a conta não trava o espaço inteiro): aceitável.
- Estado para a tela: "ok" até 80%, "aviso" de 80% a 99%, "cheio" a partir de 100%.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models import ImportFile, MaterialImage, Workspace

GB = 1_000_000_000
MB = 1_000_000
AVISO_PERCENTUAL = 80


class CotaCheia(Exception):
    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem


def limite_bytes(settings: Any, plan_state: str) -> int:
    if plan_state == "demonstracao":
        return int(settings.COTA_DEMONSTRACAO_MB) * MB
    return int(settings.COTA_ESPACO_GB) * GB


def uso_bytes(db: Session, workspace_id: int) -> int:
    fotos = db.scalar(select(func.coalesce(func.sum(MaterialImage.size_bytes + MaterialImage.thumb_size_bytes), 0))
                      .where(MaterialImage.workspace_id == workspace_id))
    demonstracao = select(Workspace.id).where(Workspace.id == workspace_id, Workspace.plan_state == "demonstracao")
    planilhas = db.scalar(select(func.coalesce(func.sum(ImportFile.size_bytes), 0)).where(
        ImportFile.workspace_id == workspace_id,
        ~and_(ImportFile.estado == "confirmado", demonstracao.exists()),
    ))
    return int(fotos or 0) + int(planilhas or 0)


def texto_tamanho(n: int) -> str:
    """"10 GB", "8,2 GB", "500 MB" (mesmo jeito da tela)."""
    if n >= GB:
        valor, unidade = n / GB, "GB"
    else:
        valor, unidade = n / MB, "MB"
    texto = f"{valor:.1f}".replace(".", ",")
    return f"{texto.removesuffix(',0')} {unidade}"


def mensagem_cheia(limite: int) -> str:
    return (f"Seu espaço chegou ao limite de {texto_tamanho(limite)} (fotos e planilhas guardadas). "
            "Remova fotos que não usa para liberar espaço.")


def conferir(db: Session, workspace_id: int, limite: int, acrescimo: int) -> None:
    """Recusa (CotaCheia) se o uso atual + ``acrescimo`` passar do limite. Troca que diminui passa."""
    if acrescimo <= 0:
        return
    if uso_bytes(db, workspace_id) + acrescimo > limite:
        raise CotaCheia(mensagem_cheia(limite))


def resumo(db: Session, workspace_id: int, limite: int) -> dict[str, Any]:
    usado = uso_bytes(db, workspace_id)
    percentual = min(100, (usado * 100) // limite) if limite > 0 else 100
    estado = "cheio" if usado >= limite else "aviso" if percentual >= AVISO_PERCENTUAL else "ok"
    return {
        "usado_bytes": usado,
        "limite_bytes": limite,
        "percentual": int(percentual),
        "estado": estado,
        "usado_texto": texto_tamanho(usado),
        "limite_texto": texto_tamanho(limite),
    }
