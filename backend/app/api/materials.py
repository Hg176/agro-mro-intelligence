"""Análise e ficha do material.

GET  /api/v1/materials/{material_id}/sheet      (leitura; ficha técnica, app.services.ficha_material)
  200  identidade, fotos, classes, NS, dados mestres com origem, perfil salvo, termômetro,
       12 meses, indicadores, situação, frase e pedidos em aberto (só aviso; "atrasado" pelo dia
       de APP_DISPLAY_TIMEZONE). Sem datas MD: 200 com a parte calculada
       indisponível e o motivo (as fotos e a identidade continuam).
  404  material de outro workspace ou inexistente

POST /api/v1/materials/{material_id}/analysis   (leitura; POST só porque leva opções no corpo)
  corpo opcional: {"service_level": "0.95", "visual_start": "2026-09-10", "visual_end": "2026-09-20"}
  200  identidade, classes, parâmetros, Trilha, os 4 perfis, física (app.services.analise_material)
  401  sem sessão; 409 sessão sem espaço escolhido
  404  material de outro workspace ou inexistente (mesma resposta: não revela que existe)
  422  corpo inválido (NS fora de 0 ou [0,5; 1), recorte fora do período MD) ou análise
       indisponível com os motivos do motor (ex.: sem datas nos Dados Mestres)

Não grava nada: a transação é aberta como READ ONLY no PostgreSQL. Simular é outra ação
("Levar para o plano"), fora desta rota.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import Contexto, workspace_atual
from app.db.base import get_db
from app.services.analise_material import AnaliseIndisponivel, MaterialNaoEncontrado, analisar
from app.services.ficha_material import ficha as ler_ficha

router = APIRouter(prefix="/materials", tags=["materiais"])


class AnaliseIn(BaseModel):
    """Mesma validação de NS do ApprovedAnalysisIn do protótipo (6b83059)."""

    model_config = ConfigDict(extra="forbid")
    service_level: Decimal | None = Field(None, ge=0, lt=1, decimal_places=4)
    visual_start: date | None = None
    visual_end: date | None = None

    @field_validator("service_level", mode="before")
    @classmethod
    def sem_booleano(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Booleano não é nível de serviço")
        return value

    @field_validator("service_level")
    @classmethod
    def faixa(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and not (value == 0 or Decimal("0.5") <= value < 1):
            raise ValueError("Use zero ou um nível de serviço de 0,5 a menos de 1")
        return value

    @model_validator(mode="after")
    def recorte(self) -> AnaliseIn:
        if self.visual_start and self.visual_end and self.visual_start > self.visual_end:
            raise ValueError("O início do recorte deve ser igual ou anterior ao fim")
        return self


@router.post("/{material_id}/analysis")
def analise(
    material_id: int,
    contexto: Annotated[Contexto, Depends(workspace_atual)],
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[AnaliseIn | None, Body()] = None,
) -> dict:
    payload = payload or AnaliseIn()
    # Um snapshot só: a versão dos dados e as linhas da posição (app.services.analise_material.carregar_posicao).
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
    try:
        return analisar(db, contexto.workspace_id, material_id, service_level=payload.service_level,
                        visual_start=payload.visual_start, visual_end=payload.visual_end)
    except MaterialNaoEncontrado:
        raise HTTPException(404, {"code": "material_not_found", "message": "Material não encontrado."}) from None
    except AnaliseIndisponivel as exc:
        raise HTTPException(422, {"code": exc.code, "issues": exc.issues, "message": exc.message}) from None
    finally:
        db.rollback()


@router.get("/{material_id}/sheet")
def ficha(
    material_id: int,
    request: Request,
    contexto: Annotated[Contexto, Depends(workspace_atual)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    # Um snapshot só: a versão dos dados e as linhas da posição (app.services.analise_material.carregar_posicao).
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
    try:
        hoje = datetime.now(ZoneInfo(request.app.state.settings.APP_DISPLAY_TIMEZONE)).date()
        return ler_ficha(db, contexto.workspace_id, material_id, hoje)
    except MaterialNaoEncontrado:
        raise HTTPException(404, {"code": "material_not_found", "message": "Material não encontrado."}) from None
    finally:
        db.rollback()
