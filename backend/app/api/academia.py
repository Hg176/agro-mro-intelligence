"""Academia (app.services.academia). Formato: Academia de frontend/src/api/tipos.ts.

GET    /api/v1/academia                      trilhas, aulas e o progresso da pessoa.
GET    /api/v1/academia/{slug}/video         endereço do player, assinado e com validade curta.
PUT    /api/v1/academia/{slug}/conclusao     marca a aula como concluída.
DELETE /api/v1/academia/{slug}/conclusao     desmarca.

Erros: 404 aula inexistente; 403 sem assinatura em dia; 409 aula ainda sem vídeo. O progresso é da
pessoa e não toca nos dados do espaço: qualquer papel marca as aulas.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import Contexto, relogio, workspace_atual
from app.db.base import get_db
from app.services import academia as servico

router = APIRouter(prefix="/academia", tags=["academia"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Banco = Annotated[Session, Depends(get_db)]
Agora = Annotated[datetime, Depends(relogio)]


def _traduzir[T](acao: Callable[[], T]) -> T:
    try:
        return acao()
    except servico.AulaNaoEncontrada:
        raise HTTPException(404, {"code": "aula_nao_encontrada", "message": "Aula não encontrada."}) from None
    except servico.AcademiaBloqueada:
        raise HTTPException(403, {"code": "academia_bloqueada",
                                  "message": "A Academia é só para assinantes. Veja em Seu plano."}) from None
    except servico.AulaSemVideo:
        raise HTTPException(409, {"code": "aula_sem_video",
                                  "message": "Esta aula ainda não foi publicada."}) from None


def _ler(request: Request, contexto: Contexto, db: Session) -> dict[str, Any]:
    return servico.ler(db, request.app.state.settings, contexto.workspace_id, contexto.user_id,
                       contexto.plan_state)


@router.get("")
def ler(request: Request, contexto: Membro, db: Banco) -> dict[str, Any]:
    return _ler(request, contexto, db)


@router.get("/{slug}/video")
def video(slug: str, request: Request, contexto: Membro, agora: Agora) -> dict[str, str]:
    return _traduzir(lambda: servico.link_do_video(request.app.state.settings, contexto.plan_state, slug,
                                                   agora=agora))


@router.put("/{slug}/conclusao")
def concluir(slug: str, request: Request, contexto: Membro, db: Banco, agora: Agora) -> dict[str, Any]:
    _traduzir(lambda: servico.concluir(db, request.app.state.settings, contexto.workspace_id, contexto.user_id,
                                       contexto.plan_state, slug, agora=agora))
    db.commit()
    return _ler(request, contexto, db)


@router.delete("/{slug}/conclusao")
def desfazer(slug: str, request: Request, contexto: Membro, db: Banco) -> dict[str, Any]:
    _traduzir(lambda: servico.desfazer(db, contexto.workspace_id, contexto.user_id,
                                       contexto.plan_state, slug))
    db.commit()
    return _ler(request, contexto, db)
