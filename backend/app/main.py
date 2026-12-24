"""Aplicação FastAPI do Agro MRO Intelligence.

    uvicorn --factory app.main:create_app      (a partir de backend/)

``create_app()`` valida a configuração ANTES de montar a aplicação: faltou
variável ou URL inválida, ``ConfigError`` e o processo não sobe. O banco só é
tocado no lifespan (engine criado, nunca esquema: o esquema é do Alembic).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import (admin, academia, armazenamento, cadastro, casos_controle, conta, google, health, importacao, materiais, material_images, materials, me, monitoramento, notificacoes, pagamentos,
                     nivel_servico, planejamento, plano, regras, saude, saude_dados, senha, sessao, suporte, uso, visao_geral)
from app.api.middlewares import CachePrivado, ProtecaoCsrf, RequestId
from app.core.config import AppSettings, load_settings
from app.core.logs import configurar_logs
from app.core.monitoramento import iniciar_sentry
from app.importacao import leitura_isolada
from app.db.base import make_engine, make_sessionmaker
from app.db.migrations import code_head

API_PREFIX = "/api/v1"


def create_app(settings: AppSettings | None = None) -> FastAPI:
    settings = settings or load_settings()
    configurar_logs(settings)
    iniciar_sentry(settings, "api")
    leitura_isolada.configurar(ativa=settings.LEITURA_ISOLADA, memoria_mb=settings.LEITURA_MEMORIA_MB,
                               tempo_segundos=settings.LEITURA_TEMPO_SEGUNDOS)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings)
        app.state.engine = engine
        app.state.sessionmaker = make_sessionmaker(engine)
        app.state.alembic_head = code_head()
        try:
            yield
        finally:
            engine.dispose()

    is_prod = settings.APP_ENV == "prod"
    app = FastAPI(
        title="Agro MRO Intelligence API",
        version="0.1.0",
        lifespan=lifespan,
        # Documentação interativa só fora de produção.
        docs_url=None if is_prod else f"{API_PREFIX}/docs",
        redoc_url=None,
        openapi_url=None if is_prod else f"{API_PREFIX}/openapi.json",
    )
    app.state.settings = settings

    @app.exception_handler(RequestValidationError)
    async def validacao(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Sem "input" nem "ctx": o 422 padrão ecoaria o corpo (ex.: a senha do login).
        issues = [{"loc": list(e.get("loc", ())), "msg": e.get("msg"), "type": e.get("type")}
                  for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": {
            "code": "validacao",
            "message": "Alguns dados não foram aceitos. Confira os campos e tente de novo.",
            "issues": issues,
        }})

    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(saude.router, prefix=API_PREFIX)
    app.include_router(monitoramento.router, prefix=API_PREFIX)
    app.include_router(sessao.router, prefix=API_PREFIX)
    app.include_router(google.router, prefix=API_PREFIX)
    app.include_router(senha.router, prefix=API_PREFIX)
    app.include_router(cadastro.router, prefix=API_PREFIX)
    app.include_router(me.router, prefix=API_PREFIX)
    app.include_router(conta.router, prefix=API_PREFIX)
    app.include_router(materials.router, prefix=API_PREFIX)
    app.include_router(material_images.router, prefix=API_PREFIX)
    app.include_router(armazenamento.router, prefix=API_PREFIX)
    app.include_router(importacao.router, prefix=API_PREFIX)
    app.include_router(visao_geral.router, prefix=API_PREFIX)
    app.include_router(materiais.router, prefix=API_PREFIX)
    app.include_router(regras.router, prefix=API_PREFIX)
    app.include_router(saude_dados.router, prefix=API_PREFIX)
    app.include_router(nivel_servico.router, prefix=API_PREFIX)
    app.include_router(planejamento.router, prefix=API_PREFIX)
    app.include_router(casos_controle.router, prefix=API_PREFIX)
    app.include_router(academia.router, prefix=API_PREFIX)
    app.include_router(notificacoes.router, prefix=API_PREFIX)
    app.include_router(suporte.router, prefix=API_PREFIX)
    app.include_router(admin.router, prefix=API_PREFIX)
    app.include_router(uso.router, prefix=API_PREFIX)
    app.include_router(plano.router, prefix=API_PREFIX)
    app.include_router(pagamentos.router, prefix=API_PREFIX)
    # O último adicionado é o mais externo: o cache privado cobre também os 403 do CSRF, e o
    # RequestId cobre tudo (inclusive os 403 e os 500) e escreve a linha de acesso.
    app.add_middleware(ProtecaoCsrf)
    app.add_middleware(CachePrivado)
    app.add_middleware(RequestId)
    return app
