"""Sentry do navegador (24/12/2026): configuração pública e repasse dos envios.

GET  /api/v1/monitoramento/config   {"sentry": null} sem SENTRY_DSN_FRONT; com ele,
                                    {"sentry": {"dsn", "ambiente", "amostra", "release"}}.
POST /api/v1/monitoramento/sentry   recebe o envelope do SDK do navegador e repassa ao Sentry.

Por que repassar (o "tunnel" do SDK) em vez de o navegador falar direto com o Sentry:
- o Sentry recebe a conexão da VPS, não do aparelho de quem usa: o IP da pessoa não sai daqui;
- o CSP continua ``connect-src 'self'`` (infra/nginx/snippets/agro-seguranca.conf);
- bloqueador de anúncio não derruba o envio.

Regras do repasse: só aceita envelope cujo cabeçalho traz o MESMO DSN de SENTRY_DSN_FRONT (não
vira um proxy para qualquer projeto), até TAMANHO_MAXIMO bytes, até LIMITE_POR_MINUTO envios por
IP (o IP só serve de chave na memória: não é gravado nem logado). Sem login (erros da tela Entrar
também contam) e com a proteção CSRF de sempre (o SDK manda X-Requested-With: agro-mro). Falha no
Sentry não vira erro para a tela: responde 202 e registra só o tipo.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from app.core.limites import JanelaDeslizante

log = logging.getLogger("agro_mro.monitoramento")
router = APIRouter(prefix="/monitoramento", tags=["monitoramento"])

TAMANHO_MAXIMO = 256 * 1024
LIMITE_POR_MINUTO = 60
TEMPO_LIMITE_S = 5
_janela = JanelaDeslizante(LIMITE_POR_MINUTO, 60)


@router.get("/config")
def config(request: Request) -> dict:
    settings = request.app.state.settings
    if not settings.sentry_front_ativo():
        return {"sentry": None}
    return {"sentry": {"dsn": settings.SENTRY_DSN_FRONT, "ambiente": settings.APP_ENV,
                       "amostra": settings.SENTRY_AMOSTRA_DESEMPENHO, "release": settings.SENTRY_RELEASE}}


def destino_do_dsn(dsn: str) -> str:
    """https://<chave>@<host>/<projeto> -> https://<host>/api/<projeto>/envelope/"""
    partes = urlsplit(dsn)
    host = partes.hostname or ""
    porta = f":{partes.port}" if partes.port else ""
    projeto = partes.path.strip("/")
    return f"https://{host}{porta}/api/{projeto}/envelope/"


def enviar_ao_sentry(url: str, corpo: bytes) -> None:
    pedido = urllib.request.Request(url, data=corpo, method="POST",
                                    headers={"Content-Type": "application/x-sentry-envelope"})
    with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE_S) as resposta:  # noqa: S310 (https fixo)
        resposta.read(1024)


def _ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


@router.post("/sentry", status_code=202)
async def repassar(request: Request) -> Response:
    settings = request.app.state.settings
    if not settings.sentry_front_ativo():
        raise HTTPException(404, {"code": "nao_encontrado", "message": "Recurso desligado."})
    if _janela.tentar(_ip(request)) is not None:
        raise HTTPException(429, {"code": "muitas_tentativas", "message": "Muitos envios."})
    declarado = request.headers.get("content-length")
    if declarado is not None and declarado.isdigit() and int(declarado) > TAMANHO_MAXIMO:
        raise HTTPException(413, {"code": "arquivo_grande", "message": "Envio grande demais."})
    corpo = b""
    async for pedaco in request.stream():
        corpo += pedaco
        if len(corpo) > TAMANHO_MAXIMO:
            raise HTTPException(413, {"code": "arquivo_grande", "message": "Envio grande demais."})
    primeira = corpo.split(b"\n", 1)[0]
    try:
        cabecalho = json.loads(primeira)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, {"code": "validacao", "message": "Envelope inválido."}) from None
    if not isinstance(cabecalho, dict) or cabecalho.get("dsn") != settings.SENTRY_DSN_FRONT:
        raise HTTPException(400, {"code": "validacao", "message": "Envelope de outro projeto."})
    try:
        await run_in_threadpool(enviar_ao_sentry, destino_do_dsn(settings.SENTRY_DSN_FRONT), corpo)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.warning("repasse ao sentry falhou", extra={"erro_tipo": type(exc).__name__})
    return Response(status_code=202)
