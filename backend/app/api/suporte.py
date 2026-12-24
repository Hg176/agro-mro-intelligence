"""Suporte (app.services.suporte). Formato: Suporte e Chamado de frontend/src/api/tipos.ts.

GET  /api/v1/suporte                              os chamados da pessoa e a lista de assuntos.
POST /api/v1/suporte/chamados                     abre. {assunto, titulo, mensagem}. 201.
GET  /api/v1/suporte/chamados/{id}                a conversa.
POST /api/v1/suporte/chamados/{id}/mensagens      {mensagem}. Reabre se estava resolvido.
POST /api/v1/suporte/chamados/{id}/resolvido      a pessoa diz que resolveu.

Tudo é da pessoa da sessão, no espaço da sessão: chamado de outra pessoa ou de outro espaço
responde 404. Qualquer papel e plano (inclusive somente leitura e bloqueado) usa.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import Contexto, relogio, workspace_atual
from app.db.base import get_db
from app.models.suporte import TAMANHO_MENSAGEM, TAMANHO_TITULO_CHAMADO
from app.services import suporte as servico

router = APIRouter(prefix="/suporte", tags=["suporte"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]
ChamadoId = Annotated[int, Path(ge=1, le=2_147_483_647)]


class ChamadoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assunto: Literal["importacao", "calculo", "cobranca", "acesso", "sugestao", "outro"]
    titulo: str = Field(max_length=TAMANHO_TITULO_CHAMADO)
    mensagem: str = Field(max_length=TAMANHO_MENSAGEM)


class MensagemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mensagem: str = Field(max_length=TAMANHO_MENSAGEM)


def _traduzir[T](acao: Callable[[], T]) -> T:
    try:
        return acao()
    except servico.NaoEncontrado:
        raise HTTPException(404, {"code": "chamado_nao_encontrado", "message": "Chamado não encontrado."}) from None
    except servico.EntradaInvalida as exc:
        raise HTTPException(422, {"code": "validacao", "message": str(exc)}) from None
    except servico.MuitosPedidos as exc:
        minutos = -(-exc.espera_s // 60)
        raise HTTPException(
            429, {"code": "muitas_tentativas",
                  "message": f"Você enviou muitas mensagens seguidas. Espere {minutos} min e tente de novo."},
            headers={"Retry-After": str(exc.espera_s)}) from None


@router.get("")
def listar(contexto: Membro, db: Banco) -> dict[str, Any]:
    try:
        return servico.listar(db, contexto.workspace_id, contexto.user_id)
    finally:
        db.rollback()


@router.post("/chamados", status_code=201)
def abrir(corpo: ChamadoIn, request: Request, contexto: Membro, db: Banco, agora: Agora) -> dict[str, Any]:
    chamado_id = _traduzir(lambda: servico.abrir(
        db, contexto.workspace_id, contexto.user_id, assunto=corpo.assunto, titulo=corpo.titulo,
        mensagem=corpo.mensagem, email_equipe=request.app.state.settings.email_da_equipe(), agora=agora))
    db.commit()
    return servico.ler(db, contexto.workspace_id, contexto.user_id, chamado_id)


@router.get("/chamados/{chamado_id}")
def ler(chamado_id: ChamadoId, contexto: Membro, db: Banco) -> dict[str, Any]:
    try:
        return _traduzir(lambda: servico.ler(db, contexto.workspace_id, contexto.user_id, chamado_id))
    finally:
        db.rollback()


@router.post("/chamados/{chamado_id}/mensagens")
def escrever(chamado_id: ChamadoId, corpo: MensagemIn, request: Request, contexto: Membro, db: Banco,
             agora: Agora) -> dict[str, Any]:
    _traduzir(lambda: servico.escrever(
        db, contexto.workspace_id, contexto.user_id, chamado_id, mensagem=corpo.mensagem,
        email_equipe=request.app.state.settings.email_da_equipe(), agora=agora))
    db.commit()
    return servico.ler(db, contexto.workspace_id, contexto.user_id, chamado_id)


@router.post("/chamados/{chamado_id}/resolvido")
def resolver(chamado_id: ChamadoId, contexto: Membro, db: Banco, agora: Agora) -> dict[str, Any]:
    _traduzir(lambda: servico.resolver(db, contexto.workspace_id, contexto.user_id, chamado_id, agora=agora))
    db.commit()
    return servico.ler(db, contexto.workspace_id, contexto.user_id, chamado_id)
