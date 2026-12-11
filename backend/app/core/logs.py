"""Logs técnicos: texto ou JSON, sempre com request_id (S-5, 02/12/2026).

``configurar_logs(settings)`` liga um handler na raiz (stderr) com o formato de LOG_FORMATO:
- ``texto`` (padrão): ``data nível logger [request_id] mensagem``;
- ``json``: uma linha por registro com ts (UTC, ISO 8601), nivel, logger, msg, request_id e só os
  extras da lista permitida (CAMPOS_EXTRA). Qualquer outro extra é descartado: um ``extra=`` com
  dado sensível por engano não vaza para o log.
Sem dependência nova (json da biblioteca padrão). O request_id vem do ContextVar preenchido pelo
middleware RequestId (app/api/middlewares.py).

O que nunca entra no log (responsabilidade de quem chama, conferida em tests/test_logs.py):
senha, valor do cookie, token, e-mail em claro, nome, IP, URL com valores ou query string.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_atual: ContextVar[str] = ContextVar("request_id", default="-")

CAMPOS_EXTRA = ("metodo", "rota", "status", "duracao_ms", "user_id", "workspace_id", "erro_tipo",
                # Importação (agro_mro.importacao): ids públicos, dataset, contagem e estado; nunca
                # conteúdo de célula, nome de material ou nome do arquivo.
                "arquivo_id", "carga_id", "dataset", "linhas", "estado", "quantidade",
                # Fila de e-mail (agro_mro.email): id da linha, tipo e tentativa; nunca o
                # destinatário, o assunto, o link ou o corpo.
                "email_id", "tipo", "tentativa")
_MARCA = "_agro_mro_handler"


class FormatadorJson(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        dados: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", None) or request_id_atual.get(),
        }
        for campo in CAMPOS_EXTRA:
            if campo in record.__dict__:
                dados[campo] = record.__dict__[campo]
        if record.exc_info:
            dados["erro_tipo"] = dados.get("erro_tipo") or record.exc_info[0].__name__
            dados["traceback"] = self.formatException(record.exc_info)
        return json.dumps(dados, ensure_ascii=False, default=str)


class _ComRequestId(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = request_id_atual.get()
        return True


def formatador(formato: str) -> logging.Formatter:
    if formato == "json":
        return FormatadorJson()
    return logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s")


def configurar_logs(settings: Any) -> None:
    """Troca só o handler da aplicação (marcado); outros handlers da raiz (pytest, uvicorn) ficam."""
    raiz = logging.getLogger()
    for h in list(raiz.handlers):
        if getattr(h, _MARCA, False):
            raiz.removeHandler(h)
    handler = logging.StreamHandler(sys.stderr)
    setattr(handler, _MARCA, True)
    handler.addFilter(_ComRequestId())
    handler.setFormatter(formatador(settings.LOG_FORMATO))
    raiz.addHandler(handler)
    nivel = getattr(logging, settings.LOG_NIVEL)
    raiz.setLevel(nivel)
    for nome in ("agro", "agro_mro"):
        logging.getLogger(nome).setLevel(nivel)
