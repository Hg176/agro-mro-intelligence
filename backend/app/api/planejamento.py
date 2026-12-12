"""Planejamento, "Meu plano de estoque" (app.services.planejamento). Formato: Planejamento e
CasoPlanejamento de frontend/src/api/tipos.ts.

GET  /api/v1/planejamento?filtro=                  qualquer membro. Resumo, fila filtrada, contagens,
                                                   frase e sugestões (posições abaixo do PP sem caso,
                                                   da leitura da Visão geral; vazias enquanto calcula).
POST /api/v1/planejamento/casos                    simular. {material_id} → 201 caso "A fazer".
POST /api/v1/planejamento/simulacoes               simular. {material_id, perfil, service_level?}
                                                   → caso com a proposta (cria o caso se faltar).
POST /api/v1/planejamento/casos/{id}/validacao     validar. {justificativa ≥ 10 caracteres}.
POST /api/v1/planejamento/excel-de-mudancas        exportar_excel. Emite o lote (todos os validados e
                                                   atuais) e devolve o .xlsx (X-Planning-Batch).
POST /api/v1/planejamento/casos/{id}/aplicacao     validar. {referencia_externa} → "Aplicado".

404 para material/caso de outro espaço ou inexistente; 409 para estado que não permite a ação;
422 para corpo inválido ou análise indisponível. Escrita nunca é repetida pelo front (D12).
"""

from __future__ import annotations

import io
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import Contexto, exigir, relogio, workspace_atual
from app.api.visao_geral import conteudo_ou_agendar, texto_seguro
from app.db.base import get_db
from app.services import planejamento as servico

router = APIRouter(prefix="/planejamento", tags=["planejamento"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Simula = Annotated[Contexto, Depends(exigir("simular"))]
Valida = Annotated[Contexto, Depends(exigir("validar"))]
Exporta = Annotated[Contexto, Depends(exigir("exportar_excel"))]
Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]
Filtro = Annotated[str, Query(max_length=12)]


class IniciarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material_id: int


class SimularIn(BaseModel):
    """NS simulado com a mesma validação da análise do material (0 ou de 0,5 a menos de 1)."""

    model_config = ConfigDict(extra="forbid")
    material_id: int
    perfil: str = Field(max_length=20)
    service_level: Decimal | None = Field(None, ge=0, lt=1, decimal_places=4)

    @field_validator("service_level")
    @classmethod
    def _dominio(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v != 0 and v < Decimal("0.5"):
            raise ValueError("o nível de serviço precisa ser 0 ou de 0,5 a menos de 1")
        return v


class ValidarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    justificativa: str = Field(max_length=1000)


class AplicarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    referencia_externa: str | None = Field(None, max_length=200)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, servico.MaterialNaoEncontrado):
        return HTTPException(404, {"code": "material_not_found", "message": "Material não encontrado."})
    if isinstance(exc, servico.CasoNaoEncontrado):
        return HTTPException(404, {"code": "caso_nao_encontrado", "message": "Caso não encontrado."})
    if isinstance(exc, servico.Conflito):
        return HTTPException(409, {"code": "estado_do_caso", "message": str(exc)})
    if isinstance(exc, servico.AnaliseIndisponivel):
        return HTTPException(422, {"code": exc.code, "issues": exc.issues,
                                   "message": exc.message or "A análise desta posição está indisponível."})
    return HTTPException(422, {"code": "invalido", "message": str(exc)})


ERROS = (servico.MaterialNaoEncontrado, servico.CasoNaoEncontrado, servico.Conflito, servico.Invalido,
         servico.AnaliseIndisponivel)


def _ler(sessionmaker, ws: int, filtro: str, posicoes: list[dict[str, Any]] | None) -> dict[str, Any]:
    with sessionmaker() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        try:
            return servico.ler(db, ws, filtro, posicoes)
        finally:
            db.rollback()


@router.get("")
async def ler(request: Request, contexto: Membro, tarefas: BackgroundTasks, filtro: Filtro = "active") -> Any:
    filtro = filtro if filtro in servico.FILTROS else "active"
    conteudo, _ = await conteudo_ou_agendar(request, contexto, tarefas)
    posicoes = conteudo["posicoes"] if conteudo is not None else None
    corpo = await run_in_threadpool(_ler, request.app.state.sessionmaker, contexto.workspace_id, filtro, posicoes)
    return JSONResponse(content=corpo, background=tarefas)


def _gravar(db: Session, contexto: Contexto, escrita) -> dict[str, Any]:
    try:
        caso = escrita()
        corpo = servico.resposta(db, contexto.workspace_id, caso)
        db.commit()
        return corpo
    except ERROS as exc:
        db.rollback()
        raise _http(exc) from None


@router.post("/casos", status_code=201)
def iniciar(corpo: IniciarIn, contexto: Simula, db: Banco, agora: Agora) -> dict[str, Any]:
    return _gravar(db, contexto, lambda: servico.iniciar(
        db, contexto.workspace_id, contexto.user_id, corpo.material_id, agora=agora)[0])


@router.post("/simulacoes")
def simular(corpo: SimularIn, contexto: Simula, db: Banco, agora: Agora) -> dict[str, Any]:
    return _gravar(db, contexto, lambda: servico.simular(
        db, contexto.workspace_id, contexto.user_id, corpo.material_id, corpo.perfil, corpo.service_level,
        agora=agora)[0])


@router.post("/casos/{caso_id}/validacao")
def validar(caso_id: int, corpo: ValidarIn, contexto: Valida, db: Banco, agora: Agora) -> dict[str, Any]:
    return _gravar(db, contexto, lambda: servico.validar(
        db, contexto.workspace_id, contexto.user_id, caso_id, corpo.justificativa, agora=agora))


@router.post("/casos/{caso_id}/aplicacao")
def aplicar(caso_id: int, corpo: AplicarIn, contexto: Valida, db: Banco, agora: Agora) -> dict[str, Any]:
    return _gravar(db, contexto, lambda: servico.aplicar(
        db, contexto.workspace_id, contexto.user_id, caso_id, corpo.referencia_externa, agora=agora))


# --- Excel de mudanças --------------------------------------------------------------------------

COLUNAS = ("Código", "Local", "Descrição", "Unidade", "ES atual", "ES novo", "PP atual", "PP novo",
           "EM atual", "EM novo", "Perfil", "NS usado", "Validado em", "Justificativa")
COLUNAS_TEXTO = (1, 2, 3, 4, 11, 13, 14)


def _num(valor: str | None) -> Decimal | None:
    return None if valor is None else Decimal(valor)


def planilha(lote, linhas, fuso: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    tz = ZoneInfo(fuso)
    livro = Workbook()
    aba = livro.active
    aba.title = "Mudanças"
    aba.append(list(COLUNAS))
    for celula in aba[1]:
        celula.font = Font(bold=True)
    for caso, m in linhas:
        p = caso.proposta
        aba.append([
            texto_seguro(m.code), texto_seguro(m.location), texto_seguro(m.short_description), texto_seguro(m.unit),
            _num(p["antes"]["safety_stock"]), _num(p["depois"]["safety_stock"]),
            _num(p["antes"]["reorder_point"]), _num(p["depois"]["reorder_point"]),
            _num(p["antes"]["maximum_stock"]), _num(p["depois"]["maximum_stock"]),
            p["perfil_nome"], None if p["service_level_usado"] is None else f"{Decimal(p['service_level_usado']) * 100:f}%",
            caso.validado_em.astimezone(tz).strftime("%d/%m/%Y %H:%M"), texto_seguro(caso.justificativa)])
    for indice in COLUNAS_TEXTO:
        for (celula,) in aba.iter_rows(min_row=2, min_col=indice, max_col=indice):
            celula.number_format = "@"  # código e local continuam texto (zeros à esquerda)
    sobre = livro.create_sheet("Sobre este lote")
    for rotulo, valor in (
        ("Lote", lote.public_id),
        ("Emitido em", lote.emitido_em.astimezone(tz).strftime("%d/%m/%Y %H:%M") + f" ({fuso})"),
        ("Casos", lote.casos),
        ("Atenção", "Este arquivo não muda nada no ERP. Aplique os valores no seu sistema e volte ao "
                    "Planejamento para confirmar a aplicação de cada caso."),
    ):
        sobre.append([rotulo, texto_seguro(valor)])
    for aba_ in (aba, sobre):
        for coluna in aba_.columns:
            aba_.column_dimensions[coluna[0].column_letter].width = min(
                60, max(10, *(len(str(c.value or "")) + 2 for c in coluna[:200])))
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


@router.post("/excel-de-mudancas")
def excel(request: Request, contexto: Exporta, db: Banco, agora: Agora) -> Response:
    fuso = request.app.state.settings.APP_DISPLAY_TIMEZONE
    try:
        lote, linhas = servico.exportar(db, contexto.workspace_id, contexto.user_id, agora=agora,
                                        fuso_data=agora.astimezone(ZoneInfo(fuso)).strftime("%Y-%m-%d"))
        # O arquivo é montado ANTES do commit: se falhar, nada é emitido.
        dados = planilha(lote, linhas, fuso)
        db.commit()
    except ERROS as exc:
        db.rollback()
        raise _http(exc) from None
    nome = f"excel-de-mudancas-{lote.public_id}.xlsx"
    return Response(
        content=dados,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome}"', "X-Content-Type-Options": "nosniff",
                 "X-Planning-Batch": lote.public_id},
    )
