"""Middlewares ASGI puros (sem bufferizar o corpo: o upload de fotos lê o stream).

- ``CachePrivado`` (D11-A06): toda resposta sob /api leva ``Cache-Control: private, no-store``,
  ``Pragma: no-cache`` e ``Vary: Cookie``. A sessão é por cookie: nada de resposta da API em cache
  compartilhado nem reaproveitada para outro usuário.
- ``ProtecaoCsrf`` (decisão do Hugo, 01/12/2026): em POST/PUT/PATCH/DELETE sob /api exige o
  cabeçalho ``X-Requested-With: agro-mro`` (403 ``csrf``) e, se vier o cabeçalho ``Origin``, que ele
  esteja em APP_ORIGENS (403 ``origem_recusada``). Sem CORS: o front é servido na mesma origem.
"""

from __future__ import annotations

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

ESCRITAS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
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
        if not _da_api(scope) or scope.get("method", "GET") not in ESCRITAS:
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
