"""Importar dados (Dados mestres, Movimentos e Pedidos em aberto). Formato das respostas: frontend/src/api/tipos.ts.

GET  /api/v1/importacao                                painel (conclusão, abas, posições, histórico)
POST /api/v1/importacao/arquivos                        multipart: arquivo, dataset, erp → 201
GET  /api/v1/importacao/arquivos/{arquivo_id}/colunas   campos x colunas (reconhecidas ou lembradas)
POST /api/v1/importacao/arquivos/{arquivo_id}/previa    {mapeamento, lembrar} → prévia (nada gravado)
PUT  /api/v1/importacao/arquivos/{arquivo_id}/correcoes {linha, campo, valor} → prévia nova
POST /api/v1/importacao/arquivos/{arquivo_id}/confirmar {modo} → 202 {carga_id} (tudo ou nada; a
                                                        Visão geral é pré-calculada depois)
GET  /api/v1/importacao/cargas/{carga_id}               progresso/resultado da carga
GET  /api/v1/importacao/modelo?dataset=                 planilha modelo (.xlsx)

Freios (services/importacao.py): por usuário, 10 envios por minuto e 60 por hora, 60 prévias,
correções ou confirmações por minuto (429 muitas_tentativas com Retry-After, conferido ANTES de
ler o corpo); o trabalho pesado (ler a planilha, normalizar, gravar) é um de cada vez no
processo, com espera de até 20 s (429 importacao_ocupada); até 1.000 correções por arquivo.
Cota do espaço (fotos + planilhas guardadas, services/cota.py): envio que passaria do limite
responde 409 cota_cheia, antes de ler a planilha.

Acesso: sessão com espaço escolhido (401/409). Leitura (GET): qualquer membro. Enviar, prévia,
correção e confirmar: permissão importar (403 sem_permissao: papel leitura ou plano somente
leitura). Arquivo ou carga de outro espaço ou inexistente: 404 (mesma resposta). Corpo de erro:
{"detail": {"code", "message", ...}}. Sem retry automático em nenhuma escrita.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import Contexto, exigir, workspace_atual
from app.api.upload import ler_arquivo
from app.db.base import get_db
from app.importacao.leitor import LIMITE_BYTES
from app.services import cota
from app.services import importacao as servico
from app.services import importacao_carga as carga
from app.services import visao_geral
from app.services.imagens_material import Armazenamento
from app.services.importacao import ErroImportacao

router = APIRouter(prefix="/importacao", tags=["importação"])

Membro = Annotated[Contexto, Depends(workspace_atual)]
Importa = Annotated[Contexto, Depends(exigir("importar"))]
Banco = Annotated[Session, Depends(get_db)]


def _disco(request: Request) -> Armazenamento:
    return Armazenamento(request.app.state.settings.UPLOAD_DIR)


def _erro(exc: ErroImportacao) -> HTTPException:
    return HTTPException(exc.status, exc.detalhe(), headers=exc.cabecalhos())


def _receber_pesado(*args: Any) -> dict[str, Any]:
    with servico.trabalho_pesado():
        return servico.receber(*args)


class _ArquivoGrande(Exception):
    pass


class _ArquivoAusente(Exception):
    pass


class PreviaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mapeamento: dict[str, str | None]
    lembrar: bool = False


class CorrecaoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    linha: int = Field(ge=1)
    campo: str = Field(min_length=1, max_length=40)
    valor: str = Field(max_length=500)


class ConfirmarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modo: Literal["append", "replace"]


@router.get("")
def painel(contexto: Membro, db: Banco) -> dict[str, Any]:
    try:
        return servico.painel(db, contexto.workspace_id)
    finally:
        db.rollback()


@router.post("/arquivos", status_code=201)
async def enviar(request: Request, contexto: Importa, db: Banco) -> dict[str, Any]:
    try:
        servico.conferir_envio(contexto.workspace_id, contexto.user_id)
    except ErroImportacao as exc:
        raise _erro(exc) from None
    try:
        recebido = await ler_arquivo(request, "arquivo", LIMITE_BYTES, erro_grande=_ArquivoGrande,
                                     erro_ausente=_ArquivoAusente, campos_texto=("dataset", "erp"))
    except _ArquivoGrande:
        servico.registrar_recusa(contexto.workspace_id, contexto.user_id, "arquivo_grande")
        raise HTTPException(413, {"code": "arquivo_grande",
                                  "message": "O arquivo passa de 15 MB. Divida a planilha em partes menores."}) from None
    except _ArquivoAusente:
        raise HTTPException(422, {"code": "arquivo_ausente",
                                  "message": "Envie a planilha no campo \"arquivo\" de um formulário multipart."}) from None
    try:
        return await run_in_threadpool(
            _receber_pesado, db, _disco(request), contexto.workspace_id, contexto.user_id, recebido.nome,
            recebido.dados, recebido.campos.get("dataset", ""), recebido.campos.get("erp", ""),
            cota.limite_bytes(request.app.state.settings, contexto.plan_state),
        )
    except ErroImportacao as exc:
        raise _erro(exc) from None
    finally:
        await run_in_threadpool(db.rollback)


@router.get("/arquivos/{arquivo_id}/colunas")
def colunas(arquivo_id: str, request: Request, contexto: Membro, db: Banco) -> dict[str, Any]:
    try:
        with servico.trabalho_pesado():
            return servico.colunas(db, _disco(request), contexto.workspace_id, arquivo_id)
    except ErroImportacao as exc:
        raise _erro(exc) from None
    finally:
        db.rollback()


@router.post("/arquivos/{arquivo_id}/previa")
def previa(arquivo_id: str, corpo: PreviaIn, request: Request, contexto: Importa, db: Banco) -> dict[str, Any]:
    try:
        servico.conferir_operacao(contexto.workspace_id, contexto.user_id)
        with servico.trabalho_pesado():
            return servico.previa(db, _disco(request), contexto.workspace_id, contexto.user_id, arquivo_id,
                                  corpo.mapeamento, corpo.lembrar)
    except ErroImportacao as exc:
        raise _erro(exc) from None
    finally:
        db.rollback()


@router.put("/arquivos/{arquivo_id}/correcoes")
def corrigir(arquivo_id: str, corpo: CorrecaoIn, request: Request, contexto: Importa, db: Banco) -> dict[str, Any]:
    try:
        servico.conferir_operacao(contexto.workspace_id, contexto.user_id)
        with servico.trabalho_pesado():
            return servico.corrigir(db, _disco(request), contexto.workspace_id, contexto.user_id, arquivo_id,
                                    corpo.linha, corpo.campo, corpo.valor)
    except ErroImportacao as exc:
        raise _erro(exc) from None
    finally:
        db.rollback()


@router.post("/arquivos/{arquivo_id}/confirmar", status_code=202)
def confirmar(arquivo_id: str, corpo: ConfirmarIn, request: Request, contexto: Importa, db: Banco,
              tarefas: BackgroundTasks) -> dict[str, Any]:
    try:
        servico.conferir_operacao(contexto.workspace_id, contexto.user_id)
        with servico.trabalho_pesado():
            carga_id = carga.confirmar(db, request.app.state.sessionmaker, _disco(request), contexto.workspace_id,
                                       contexto.user_id, contexto.plan_state, arquivo_id, corpo.modo,
                                       request.app.state.settings.APP_DISPLAY_TIMEZONE)
    except ErroImportacao as exc:
        raise _erro(exc) from None
    finally:
        db.rollback()
    # A Visão geral da versão nova é calculada depois da resposta (o recibo não espera por ela).
    # Pedidos não mudam a versão: se já há leitura dela, o pré-cálculo não faz nada.
    agendar_visao_geral(tarefas, request.app.state.sessionmaker, contexto.workspace_id)
    return {"carga_id": carga_id}


def agendar_visao_geral(tarefas: BackgroundTasks, novo_db: Any, workspace_id: int) -> None:
    tarefas.add_task(visao_geral.pre_calcular, novo_db, workspace_id)


@router.get("/cargas/{carga_id}")
def progresso(carga_id: str, contexto: Membro, db: Banco) -> dict[str, Any]:
    try:
        return carga.progresso(db, contexto.workspace_id, carga_id)
    except ErroImportacao as exc:
        raise _erro(exc) from None
    finally:
        db.rollback()


@router.get("/modelo")
def modelo(contexto: Membro, dataset: Annotated[str, Query()]) -> Response:
    try:
        dados = servico.modelo(dataset)
    except ErroImportacao as exc:
        raise _erro(exc) from None
    nome = servico.ARQUIVO_MODELO[dataset]
    return Response(
        content=dados,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome}"', "X-Content-Type-Options": "nosniff"},
    )
