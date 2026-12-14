"""Fotos do material: até 3 por posição, capa = position 1 (app.services.imagens_material).

GET    /api/v1/materials/{id}/images                       lista ordenada por position
POST   /api/v1/materials/{id}/images                       multipart, campo "file" → 201
PUT    /api/v1/materials/{id}/images/{image_id}/file       troca o arquivo, mantém a posição
PUT    /api/v1/materials/{id}/images/order                 {"image_ids": [..]}: a 1ª vira capa
DELETE /api/v1/materials/{id}/images/{image_id}            204 e posições 1..n de novo
GET    /api/v1/materials/{id}/images/{image_id}?size=      o arquivo WebP (thumb | full)

Acesso: sessão com espaço escolhido (401/409). Ler lista e arquivo: membro. Enviar, trocar,
reordenar e remover: permissão editar_fotos (403 sem_permissao; quem pode é pergunta ao Sander).
Erros: 404 material/foto de outro workspace ou inexistente (mesma resposta), 409 já tem 3 ou
cota_cheia (fotos + planilhas do espaço passariam do limite), 413 acima de 5 MB, 415 não abre
como JPEG/PNG/WebP, 422 acima de 40 MP, ordem que não bate ou sem o campo "file", 429
muitas_tentativas (30 envios por minuto e 300 por hora por usuário, com Retry-After), 503
armazenamento_indisponivel (R2 fora do ar). Corpo de erro: {"detail": {"code", "message"}}.
Sem retry automático: se a gravação falhar, a tela mostra o erro e o usuário envia de novo.

Arquivo: no modo "disco" a rota devolve o WebP; no modo "r2" devolve 302 para um link assinado
do bucket privado (vale 6 h, igual durante a hora cheia). A tela usa <img src> nesta rota: o
cookie da sessão vai junto (mesma origem) e o navegador segue o 302.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import Contexto, exigir, workspace_atual
from app.api.upload import ler_arquivo
from app.db.base import get_db
from app.services import cota
from app.services import imagens_material as servico
from app.services.imagens_material import ArmazenamentoFotos, ErroImagem

router = APIRouter(prefix="/materials", tags=["fotos do material"])

# Leitura (lista e arquivo): basta ser membro. Escrita: permissão editar_fotos (papel ∩ plano).
Membro = Annotated[Contexto, Depends(workspace_atual)]
EditaFotos = Annotated[Contexto, Depends(exigir("editar_fotos"))]
Banco = Annotated[Session, Depends(get_db)]


def _disco(request: Request) -> ArmazenamentoFotos:
    return servico.armazenamento_fotos(request.app.state.settings)


def _limite(request: Request, contexto: Contexto) -> int:
    return cota.limite_bytes(request.app.state.settings, contexto.plan_state)


def _erro(exc: ErroImagem) -> HTTPException:
    espera = getattr(exc, "retry_after", None)
    cabecalhos = {"Retry-After": str(espera)} if espera is not None else None
    return HTTPException(exc.status, {"code": exc.code, "message": exc.message}, headers=cabecalhos)


class OrdemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_ids: list[int] = Field(min_length=1, max_length=servico.LIMITE_FOTOS)


@router.get("/{material_id}/images")
def listar(material_id: int, contexto: Membro, db: Banco) -> list[dict]:
    try:
        return servico.listar(db, contexto.workspace_id, material_id)
    except ErroImagem as exc:
        raise _erro(exc) from None
    finally:
        db.rollback()


@router.post("/{material_id}/images", status_code=201)
async def enviar(material_id: int, request: Request, contexto: EditaFotos, db: Banco) -> dict:
    try:
        # 404 antes de ler o arquivo: material alheio não recebe nem o upload.
        await run_in_threadpool(servico.conferir_material, db, contexto.workspace_id, material_id)
        servico.conferir_envio(contexto.user_id)
        recebido = await ler_arquivo(request, "file", servico.MAX_BYTES)
        return await run_in_threadpool(
            lambda: servico.adicionar(db, _disco(request), contexto.workspace_id, material_id, recebido.nome,
                                      recebido.dados, limite_bytes=_limite(request, contexto))
        )
    except ErroImagem as exc:
        raise _erro(exc) from None
    finally:
        await run_in_threadpool(db.rollback)


@router.put("/{material_id}/images/order")
def reordenar(material_id: int, corpo: OrdemIn, contexto: EditaFotos, db: Banco) -> list[dict]:
    try:
        return servico.reordenar(db, contexto.workspace_id, material_id, corpo.image_ids)
    except ErroImagem as exc:
        raise _erro(exc) from None
    finally:
        db.rollback()


@router.put("/{material_id}/images/{image_id}/file")
async def trocar(material_id: int, image_id: int, request: Request, contexto: EditaFotos, db: Banco) -> dict:
    try:
        await run_in_threadpool(servico.conferir_material, db, contexto.workspace_id, material_id)
        servico.conferir_envio(contexto.user_id)
        recebido = await ler_arquivo(request, "file", servico.MAX_BYTES)
        return await run_in_threadpool(
            lambda: servico.trocar_arquivo(db, _disco(request), contexto.workspace_id, material_id, image_id,
                                           recebido.nome, recebido.dados, limite_bytes=_limite(request, contexto))
        )
    except ErroImagem as exc:
        raise _erro(exc) from None
    finally:
        await run_in_threadpool(db.rollback)


@router.delete("/{material_id}/images/{image_id}", status_code=204)
def remover(material_id: int, image_id: int, request: Request, contexto: EditaFotos, db: Banco) -> Response:
    try:
        servico.remover(db, _disco(request), contexto.workspace_id, material_id, image_id)
    except ErroImagem as exc:
        raise _erro(exc) from None
    finally:
        db.rollback()
    return Response(status_code=204)


@router.get("/{material_id}/images/{image_id}")
def baixar(
    material_id: int, image_id: int, request: Request, contexto: Membro, db: Banco,
    size: Annotated[Literal["thumb", "full"], Query()] = "full",
) -> Response:
    try:
        link, dados = servico.link_ou_conteudo(db, _disco(request), contexto.workspace_id, material_id, image_id, size)
    except ErroImagem as exc:
        raise _erro(exc) from None
    finally:
        db.rollback()
    if link is not None:
        # 302 (não 301/308): o link muda a cada hora. A resposta não fica em cache (CachePrivado).
        return RedirectResponse(link, status_code=302)
    return Response(
        content=dados,
        media_type=servico.MIME_GRAVADO,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )
