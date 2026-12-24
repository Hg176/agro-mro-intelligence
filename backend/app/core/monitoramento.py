"""Erros e lentidão no Sentry (24/12/2026), desligado sem SENTRY_DSN.

``iniciar_sentry(settings, servico)`` é chamado UMA vez por processo: na API (create_app) e nos
serviços calculo e email (main de cada worker). Sem SENTRY_DSN não faz nada e o sentry_sdk nem
recebe cliente: nenhum envio sai da máquina.

O que vai para o Sentry:
- erro não tratado: o TIPO e as linhas do código do traceback, SEM a mensagem da exceção (pode ter
  dado do cliente: o DETAIL do Postgres, um valor de célula) e SEM o valor das variáveis;
- registro de log ERROR (com o traceback, se houver) e os registros INFO/WARNING anteriores
  daquela requisição como "migalhas" (as mesmas mensagens do log da VPS, que já seguem a regra
  de não ter dado pessoal: app/core/logs.py);
- uma amostra das requisições (SENTRY_AMOSTRA_DESEMPENHO) com a duração por rota e por consulta
  ao banco (o texto SQL com parâmetros, nunca os valores);
- etiquetas: request_id, user_id e workspace_id (números), serviço e ambiente.

O que NÃO vai (configurado aqui e conferido em tests/test_monitoramento.py): corpo de
requisição ou de resposta, cookies, cabeçalhos (menos uma lista curta sem dado: CABECALHOS_OK),
query string, IP, e-mail, nome, valores das variáveis do código e valores das consultas SQL.
O ``before_send`` limpa de novo o evento pronto, como segunda barreira.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from app.core.logs import CAMPOS_EXTRA

log = logging.getLogger("agro_mro.monitoramento")

# Únicos cabeçalhos de requisição que podem ir (nenhum identifica a pessoa).
CABECALHOS_OK = ("content-type", "content-length", "accept", "x-request-id")
# Atributos de span que podem carregar query string ou IP.
_ATRIBUTOS_PROIBIDOS = ("url.query", "http.query", "client.address", "user_agent.original",
                        "http.request.header.cookie", "http.request.header.authorization",
                        "user.email", "user.name", "user.ip_address", "db.query.parameters")
MENSAGEM_OMITIDA = "(mensagem omitida: veja o log da VPS pelo request_id)"
_URL_NO_TEXTO = re.compile(r"(https?://[^\s?#\"']+)\?[^\s#\"']*")


def _sem_query(url: Any) -> Any:
    if not isinstance(url, str) or "?" not in url:
        return url
    partes = urlsplit(url)
    return urlunsplit((partes.scheme, partes.netloc, partes.path, "", ""))


def _limpar_requisicao(req: dict[str, Any]) -> dict[str, Any]:
    limpo: dict[str, Any] = {}
    if "method" in req:
        limpo["method"] = req["method"]
    if "url" in req:
        limpo["url"] = _sem_query(req["url"])
    cabecalhos = req.get("headers")
    if isinstance(cabecalhos, dict):
        limpo["headers"] = {k: v for k, v in cabecalhos.items() if str(k).lower() in CABECALHOS_OK}
    return limpo


def _limpar_migalha(migalha: dict[str, Any]) -> dict[str, Any]:
    dados = migalha.get("data")
    if isinstance(dados, dict):
        dados = {k: v for k, v in dados.items() if k not in ("http.query", "http.fragment")}
        if "url" in dados:
            dados["url"] = _sem_query(dados["url"])
        migalha["data"] = dados
    if isinstance(migalha.get("message"), str):
        migalha["message"] = _URL_NO_TEXTO.sub(r"\1", migalha["message"])
    return migalha


def limpar_evento(evento: dict[str, Any], _hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """Segunda barreira: tira do evento pronto o que não pode sair, mesmo que o SDK mande."""
    if isinstance(evento.get("request"), dict):
        evento["request"] = _limpar_requisicao(evento["request"])
    usuario = evento.get("user")
    if isinstance(usuario, dict):
        evento["user"] = {"id": usuario["id"]} if usuario.get("id") is not None else {}
    # "extra" vem dos extra= dos logs: só os campos que o log JSON também aceita.
    if isinstance(evento.get("extra"), dict):
        evento["extra"] = {k: v for k, v in evento["extra"].items() if k in CAMPOS_EXTRA}
    migalhas = evento.get("breadcrumbs")
    if isinstance(migalhas, dict) and isinstance(migalhas.get("values"), list):
        migalhas["values"] = [_limpar_migalha(m) for m in migalhas["values"] if isinstance(m, dict)]
    elif isinstance(migalhas, list):
        evento["breadcrumbs"] = [_limpar_migalha(m) for m in migalhas if isinstance(m, dict)]
    # Valores das variáveis por quadro do traceback: desligados no init; aqui, por garantia.
    # A MENSAGEM da exceção também não vai: pode trazer dado do cliente (o DETAIL do Postgres com
    # o e-mail ou o SKU, os parâmetros que o SQLAlchemy põe no texto, o valor de uma célula num
    # ValueError). Vai só o tipo e as linhas do código; a mensagem completa fica no log da VPS,
    # achado pelo request_id.
    for excecao in (evento.get("exception") or {}).get("values") or []:
        if excecao.get("value"):
            excecao["value"] = MENSAGEM_OMITIDA
        for quadro in (excecao.get("stacktrace") or {}).get("frames") or []:
            quadro.pop("vars", None)
    for fio in (evento.get("threads") or {}).get("values") or []:
        for quadro in (fio.get("stacktrace") or {}).get("frames") or []:
            quadro.pop("vars", None)
    return evento


def limpar_migalha(migalha: dict[str, Any], _hint: dict[str, Any] | None = None) -> dict[str, Any]:
    return _limpar_migalha(migalha)


def limpar_span(span: dict[str, Any], _hint: dict[str, Any] | None = None) -> dict[str, Any]:
    atributos = span.get("attributes")
    if isinstance(atributos, dict):
        limpos = {k: v for k, v in atributos.items() if k not in _ATRIBUTOS_PROIBIDOS}
        for chave in ("url.full", "http.url", "url"):
            if chave in limpos:
                limpos[chave] = _sem_query(limpos[chave])
        span["attributes"] = limpos
    return span


def opcoes_coleta() -> dict[str, Any]:
    """data_collection do sentry_sdk 3.x: tudo que identifica a pessoa desligado."""
    return {
        "user_info": False,
        "cookies": {"mode": "off"},
        "http_headers": {"request": {"mode": "allowlist", "terms": list(CABECALHOS_OK)}},
        "http_bodies": [],
        "url_query_params": {"mode": "off"},
        "database_query_data": False,
        "queues": False,
        "stack_frame_variables": False,
    }


def iniciar_sentry(settings: Any, servico: str, *, transporte: Any = None) -> bool:
    """Liga o Sentry neste processo se houver SENTRY_DSN. Devolve se ligou.

    ``transporte``: só nos testes (captura os envelopes em vez de mandar pela rede).
    """
    if not getattr(settings, "SENTRY_DSN", None):
        return False
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    sentry_sdk.init(
        dsn=settings.SENTRY_DSN.get_secret_value(),
        environment=settings.APP_ENV,
        release=settings.SENTRY_RELEASE,
        server_name=servico,  # nunca o hostname da máquina
        traces_sample_rate=settings.SENTRY_AMOSTRA_DESEMPENHO,
        data_collection=opcoes_coleta(),
        max_request_body_size="never",
        max_breadcrumbs=50,
        integrations=[
            # level=None: os logs ficam só na VPS (não usa o produto "Logs" do Sentry).
            # event_level=ERROR: log ERROR (inclusive "erro não tratado" do RequestId) vira evento.
            LoggingIntegration(level=None, event_level=logging.ERROR, breadcrumb_level=logging.INFO),
        ],
        before_send=limpar_evento,
        before_breadcrumb=limpar_migalha,
        before_send_span=limpar_span,
        **({"transport": transporte} if transporte is not None else {}),
    )
    sentry_sdk.set_tag("servico", servico)
    log.info("sentry ligado (serviço %s)", servico)
    return True


def _ativo() -> bool:
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover - dependência de produção
        return False
    return sentry_sdk.get_client().is_active()


def marcar_requisicao(request_id: str) -> None:
    """Etiqueta request_id: o mesmo código que a tela mostra no erro 500 acha o evento no Sentry."""
    if _ativo():
        import sentry_sdk
        sentry_sdk.set_tag("request_id", request_id)


def marcar_usuario(user_id: int | None = None, workspace_id: int | None = None) -> None:
    """Só os números (nunca e-mail ou nome)."""
    if not _ativo():
        return
    import sentry_sdk
    if user_id is not None:
        sentry_sdk.set_user({"id": str(user_id)})
    if workspace_id is not None:
        sentry_sdk.set_tag("workspace_id", str(workspace_id))
