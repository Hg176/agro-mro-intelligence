"""Middlewares ASGI puros (sem bufferizar o corpo: o upload de fotos lê o stream).

- ``CachePrivado`` (D11-A06): toda resposta sob /api leva ``Cache-Control: private, no-store``,
  ``Pragma: no-cache`` e ``Vary: Cookie``. A sessão é por cookie: nada de resposta da API em cache
  compartilhado nem reaproveitada para outro usuário.
- ``RequestId`` (S-5, 02/12/2026), o MAIS EXTERNO: aceita ``X-Request-Id`` de entrada só se casar
  com ``^[A-Za-z0-9-]{8,64}$`` (senão gera uuid4().hex), guarda no ContextVar lido pelos logs e
  devolve ``X-Request-Id`` em toda resposta (inclusive nos 403 do CSRF e nos 500). Escreve uma
  linha de acesso por requisição no logger "agro_mro.acesso" (método, rota em forma de template,
  status, duração, user_id e workspace_id quando houver sessão; nunca a URL com valores, a query
  string, e-mail, nome ou IP). Erro não tratado: o traceback vai só para o log e a resposta é
  500 erro_interno com o request_id.
- ``ProtecaoCsrf`` (decisão do Hugo, 01/12/2026): em POST/PUT/PATCH/DELETE sob /api exige o
  cabeçalho ``X-Requested-With: agro-mro`` (403 ``csrf``) e, se vier o cabeçalho ``Origin``, que ele
  esteja em APP_ORIGENS (403 ``origem_recusada``). Sem CORS: o front é servido na mesma origem.
  Exceção: o webhook do Asaas (SEM_CSRF), autenticado pelo token do cabeçalho.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logs import request_id_atual
from app.core.monitoramento import marcar_requisicao

log_acesso = logging.getLogger("agro_mro.acesso")
log_erro = logging.getLogger("agro_mro.erro")
_ID_VALIDO = re.compile(r"^[A-Za-z0-9-]{8,64}$")
MENSAGEM_ERRO_INTERNO = "Algo deu errado do nosso lado. Se continuar, envie este código ao suporte."

ESCRITAS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# Webhook do gateway: quem chama é o servidor do Asaas (sem navegador, sem cookie); a prova é o
# token no cabeçalho asaas-access-token (app/api/pagamentos.py).
SEM_CSRF = frozenset({"/api/v1/pagamentos/asaas"})
VALOR_CSRF = b"agro-mro"


def _da_api(scope: Scope) -> bool:
    caminho = scope.get("path", "")
    return scope["type"] == "http" and (caminho == "/api" or caminho.startswith("/api/"))


class CachePrivado:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not _da_api(scope):
            await self.app(scope, receive, send)
            return

        async def enviar(mensagem: Message) -> None:
            if mensagem["type"] == "http.response.start":
                cabecalhos = [(k, v) for k, v in mensagem.get("headers", [])
                              if k.lower() not in (b"cache-control", b"pragma", b"vary")]
                cabecalhos += [(b"cache-control", b"private, no-store"), (b"pragma", b"no-cache"),
                               (b"vary", b"Cookie")]
                mensagem = {**mensagem, "headers": cabecalhos}
            await send(mensagem)

        await self.app(scope, receive, enviar)


async def _recusar(send: Send, code: str, message: str) -> None:
    corpo = json.dumps({"detail": {"code": code, "message": message}}, ensure_ascii=False).encode("utf-8")
    await send({"type": "http.response.start", "status": 403,
                "headers": [(b"content-type", b"application/json; charset=utf-8"),
                            (b"content-length", str(len(corpo)).encode())]})
    await send({"type": "http.response.body", "body": corpo})


class ProtecaoCsrf:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not _da_api(scope) or scope.get("method", "GET") not in ESCRITAS or scope.get("path") in SEM_CSRF:
            await self.app(scope, receive, send)
            return
        cabecalhos = dict(scope.get("headers", []))
        if cabecalhos.get(b"x-requested-with") != VALOR_CSRF:
            await _recusar(send, "csrf", "Requisição recusada. Atualize a página e tente de novo.")
            return
        origem = cabecalhos.get(b"origin")
        if origem is not None:
            permitidas = scope["app"].state.settings.origens()
            if origem.decode("latin-1") not in permitidas:
                await _recusar(send, "origem_recusada", "Requisição recusada: origem não autorizada.")
                return
        await self.app(scope, receive, send)


def rota_do_scope(scope: Scope) -> str:
    """Template da rota casada com o prefixo (ex.: /api/v1/materials/{material_id}/sheet).

    O route.path dos routers incluídos vem sem o prefixo do include_router; o prefixo é o que
    sobra do caminho real depois de tirar o template preenchido com os path_params.
    """
    rota = scope.get("route")
    modelo = getattr(rota, "path_format", None) or getattr(rota, "path", None)
    if not modelo:
        return "(sem rota)"
    caminho = scope.get("path", "")
    try:
        concreto = modelo.format(**{k: v for k, v in scope.get("path_params", {}).items()})
    except (KeyError, IndexError, ValueError):
        return modelo
    prefixo = caminho[: len(caminho) - len(concreto)] if caminho.endswith(concreto) else ""
    return prefixo + modelo


class RequestId:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        recebido = dict(scope.get("headers", [])).get(b"x-request-id", b"").decode("latin-1")
        rid = recebido if _ID_VALIDO.fullmatch(recebido) else uuid.uuid4().hex
        marca = request_id_atual.set(rid)
        marcar_requisicao(rid)
        inicio = time.perf_counter()
        status = {"codigo": 500, "comecou": False}

        async def enviar(mensagem: Message) -> None:
            if mensagem["type"] == "http.response.start":
                status["codigo"] = mensagem["status"]
                status["comecou"] = True
                cabecalhos = [(k, v) for k, v in mensagem.get("headers", []) if k.lower() != b"x-request-id"]
                cabecalhos.append((b"x-request-id", rid.encode("latin-1")))
                mensagem = {**mensagem, "headers": cabecalhos}
            await send(mensagem)

        try:
            await self.app(scope, receive, enviar)
        except Exception as exc:
            log_erro.exception("erro não tratado", extra={"erro_tipo": type(exc).__name__})
            if status["comecou"]:
                raise
            corpo = json.dumps({"detail": {"code": "erro_interno", "message": MENSAGEM_ERRO_INTERNO,
                                           "request_id": rid}}, ensure_ascii=False).encode("utf-8")
            await enviar({"type": "http.response.start", "status": 500,
                          "headers": [(b"content-type", b"application/json; charset=utf-8"),
                                      (b"content-length", str(len(corpo)).encode()),
                                      (b"cache-control", b"private, no-store"), (b"vary", b"Cookie")]})
            await enviar({"type": "http.response.body", "body": corpo})
        finally:
            estado = scope.get("state") or {}
            extra = {"metodo": scope.get("method"), "rota": rota_do_scope(scope), "status": status["codigo"],
                     "duracao_ms": round((time.perf_counter() - inicio) * 1000, 1)}
            for campo in ("user_id", "workspace_id"):
                if estado.get(campo) is not None:
                    extra[campo] = estado[campo]
            log_acesso.info("%s %s %s", extra["metodo"], extra["rota"], extra["status"], extra=extra)
            request_id_atual.reset(marca)
