"""Cliente da API v3 do Asaas (só o que a assinatura usa). Servidor → servidor, HTTPS.

Docs conferidas em 22/12/2026 (docs.asaas.com): base sandbox https://api-sandbox.asaas.com/v3 e
produção https://api.asaas.com/v3; chave no cabeçalho ``access_token``; User-Agent obrigatório
para contas novas; erro no formato {"errors": [{"code", "description"}]}.

Erros:
- ``AsaasRecusou``: o Asaas respondeu e disse não (4xx). Nada foi criado do lado dele.
- ``AsaasIncerto``: sem resposta (rede, tempo esgotado, 5xx). Do lado dele pode ter sido feito ou
  não: quem chama NUNCA tenta de novo sozinho (regra 7 do projeto) e marca o registro como incerto.

Nunca grava nem loga a chave, o corpo das respostas ou o CPF/CNPJ.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Protocol

URL_SANDBOX = "https://api-sandbox.asaas.com/v3"
URL_PRODUCAO = "https://api.asaas.com/v3"
# Páginas de fatura do Asaas que a tela pode abrir (Pix, boleto ou cartão na página deles).
HOSTS_DA_FATURA = frozenset({"www.asaas.com", "sandbox.asaas.com", "asaas.com"})
TEMPO_LIMITE_S = 15
LIMITE_RESPOSTA = 512 * 1024
USER_AGENT = "agro-mro-intelligence/1.0"


class AsaasRecusou(Exception):
    def __init__(self, status: int, codigos: list[str]) -> None:
        super().__init__(f"{status} {','.join(codigos)}")
        self.status = status
        self.codigos = codigos


class AsaasIncerto(Exception):
    """Sem resposta conclusiva: a operação pode ter acontecido do lado do Asaas."""


class ClienteAsaas(Protocol):
    def criar_cliente(self, *, nome: str, documento: str, email: str, referencia: str) -> dict[str, Any]: ...
    def buscar_clientes(self, *, referencia: str) -> list[dict[str, Any]]: ...
    def criar_assinatura(self, *, cliente: str, valor: str, vencimento: str, descricao: str,
                         referencia: str) -> dict[str, Any]: ...
    def buscar_assinaturas(self, *, referencia: str) -> list[dict[str, Any]]: ...
    def cobrancas_da_assinatura(self, assinatura: str) -> list[dict[str, Any]]: ...
    def remover_assinatura(self, assinatura: str) -> dict[str, Any]: ...


def url_da_fatura_segura(url: object) -> str | None:
    """Só https e só host do Asaas: a tela manda o navegador para lá."""
    if not isinstance(url, str) or len(url) > 500:
        return None
    partes = urllib.parse.urlsplit(url)
    if partes.scheme != "https" or partes.hostname not in HOSTS_DA_FATURA or partes.username or partes.port:
        return None
    return url


class ClienteAsaasHttp:
    def __init__(self, chave: str, *, ambiente: str) -> None:
        self._chave = chave
        self._base = URL_PRODUCAO if ambiente == "producao" else URL_SANDBOX

    def _chamar(self, metodo: str, caminho: str, corpo: dict[str, Any] | None = None,
                consulta: dict[str, str] | None = None) -> Any:
        url = self._base + caminho + (f"?{urllib.parse.urlencode(consulta)}" if consulta else "")
        dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
        pedido = urllib.request.Request(url, data=dados, method=metodo, headers={
            "access_token": self._chave, "User-Agent": USER_AGENT, "Accept": "application/json",
            **({"Content-Type": "application/json"} if dados is not None else {}),
        })
        try:
            with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE_S) as resposta:  # noqa: S310 (URL fixa https)
                return json.loads(resposta.read(LIMITE_RESPOSTA))
        except urllib.error.HTTPError as exc:
            if 400 <= exc.code < 500:
                try:
                    erros = json.loads(exc.read(LIMITE_RESPOSTA)).get("errors") or []
                    codigos = [str(e.get("code", ""))[:60] for e in erros if isinstance(e, dict)]
                except (ValueError, AttributeError):
                    codigos = []
                raise AsaasRecusou(exc.code, codigos) from None
            raise AsaasIncerto(f"HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise AsaasIncerto("sem resposta") from None

    def criar_cliente(self, *, nome: str, documento: str, email: str, referencia: str) -> dict[str, Any]:
        return self._chamar("POST", "/customers", {"name": nome, "cpfCnpj": documento, "email": email,
                                                   "externalReference": referencia,
                                                   "notificationDisabled": False})

    def buscar_clientes(self, *, referencia: str) -> list[dict[str, Any]]:
        return list(self._chamar("GET", "/customers", consulta={"externalReference": referencia}).get("data") or [])

    def criar_assinatura(self, *, cliente: str, valor: str, vencimento: str, descricao: str,
                         referencia: str) -> dict[str, Any]:
        # UNDEFINED: o cliente escolhe Pix, boleto ou cartão na página da fatura do Asaas.
        return self._chamar("POST", "/subscriptions", {
            "customer": cliente, "billingType": "UNDEFINED", "value": float(valor), "nextDueDate": vencimento,
            "cycle": "MONTHLY", "description": descricao, "externalReference": referencia,
        })

    def buscar_assinaturas(self, *, referencia: str) -> list[dict[str, Any]]:
        return list(self._chamar("GET", "/subscriptions", consulta={"externalReference": referencia}).get("data")
                    or [])

    def cobrancas_da_assinatura(self, assinatura: str) -> list[dict[str, Any]]:
        caminho = f"/subscriptions/{urllib.parse.quote(assinatura, safe='')}/payments"
        return list(self._chamar("GET", caminho).get("data") or [])

    def remover_assinatura(self, assinatura: str) -> dict[str, Any]:
        return self._chamar("DELETE", f"/subscriptions/{urllib.parse.quote(assinatura, safe='')}")
