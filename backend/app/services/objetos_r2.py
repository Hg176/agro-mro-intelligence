"""Cliente mínimo do Cloudflare R2 (API compatível com S3), só com a biblioteca padrão.

Por que sem boto3: o produto usa cinco operações (PUT, GET, HEAD, DELETE e listar) e todas cabem
numa URL assinada (AWS Signature Version 4, "query string"). A mesma função assina a URL que o
navegador recebe (GET) e as chamadas do backend. Menos dependência = menos coisa para auditar.

- Endereço: ``https://{conta}.r2.cloudflarestorage.com/{bucket}/{chave}`` (estilo "path"),
  região ``auto`` (exigência do R2).
- ``url_assinada`` aceita a data de assinatura: ``link_navegador`` arredonda para a hora cheia,
  então a URL de uma foto é a MESMA durante a hora inteira e o navegador aproveita o cache.
- Erro de rede, tempo esgotado ou resposta inesperada viram ``FalhaR2`` (sem a URL, que tem a
  assinatura). Sem nova tentativa automática: quem chamou decide (escrita incerta não repete).
- Nada aqui registra a chave secreta; ``ClienteR2.__repr__`` não a mostra.
"""

from __future__ import annotations

import hashlib
import hmac
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from defusedxml import ElementTree

REGIAO = "auto"
SERVICO = "s3"
TEMPO_LIMITE_S = 30.0
# Validade do link que vai para o navegador: assinado na hora cheia, vale 6 horas. Quem abriu a
# tela agora tem pelo menos 5 horas antes de precisar de um link novo (recarregar a tela).
VALIDADE_LINK = timedelta(hours=6)
_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"


class FalhaR2(Exception):
    """Falha ao falar com o R2. A mensagem nunca tem URL, chave de acesso nem assinatura."""


def _q(texto: str, seguro: str = "-_.~") -> str:
    return quote(texto, safe=seguro)


def _hmac(chave: bytes, texto: str) -> bytes:
    return hmac.new(chave, texto.encode("utf-8"), hashlib.sha256).digest()


def url_assinada(
    metodo: str, host: str, caminho: str, *, chave_id: str, chave_secreta: str, quando: datetime,
    validade_s: int, regiao: str = REGIAO, consulta: dict[str, str] | None = None,
) -> str:
    """URL com assinatura AWS SigV4 na query string (só o cabeçalho ``host`` assinado).

    ``caminho`` começa com "/" e ainda não está codificado (cada parte é codificada aqui).
    """
    quando = quando.astimezone(UTC)
    data_hora = quando.strftime("%Y%m%dT%H%M%SZ")
    dia = quando.strftime("%Y%m%d")
    escopo = f"{dia}/{regiao}/{SERVICO}/aws4_request"
    parametros = {
        **(consulta or {}),
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{chave_id}/{escopo}",
        "X-Amz-Date": data_hora,
        "X-Amz-Expires": str(int(validade_s)),
        "X-Amz-SignedHeaders": "host",
    }
    consulta_canonica = "&".join(f"{_q(k)}={_q(v)}" for k, v in sorted(parametros.items()))
    caminho_canonico = _q(caminho, "/-_.~")
    pedido = "\n".join([metodo, caminho_canonico, consulta_canonica, f"host:{host}\n", "host", "UNSIGNED-PAYLOAD"])
    texto = "\n".join(["AWS4-HMAC-SHA256", data_hora, escopo, hashlib.sha256(pedido.encode()).hexdigest()])
    chave = _hmac(_hmac(_hmac(_hmac(f"AWS4{chave_secreta}".encode(), dia), regiao), SERVICO), "aws4_request")
    assinatura = hmac.new(chave, texto.encode(), hashlib.sha256).hexdigest()
    return f"https://{host}{caminho_canonico}?{consulta_canonica}&X-Amz-Signature={assinatura}"


@dataclass(frozen=True)
class Objeto:
    chave: str
    tamanho: int
    modificado: datetime


@dataclass(frozen=True)
class ClienteR2:
    conta: str
    bucket: str
    chave_id: str
    chave_secreta: str = field(repr=False)
    host_base: str = "r2.cloudflarestorage.com"

    @property
    def host(self) -> str:
        return f"{self.conta}.{self.host_base}"

    def _url(self, metodo: str, chave: str = "", *, quando: datetime | None = None,
             validade: timedelta = timedelta(minutes=5), consulta: dict[str, str] | None = None) -> str:
        caminho = f"/{self.bucket}/{chave}" if chave else f"/{self.bucket}"
        return url_assinada(metodo, self.host, caminho, chave_id=self.chave_id, chave_secreta=self.chave_secreta,
                            quando=quando or datetime.now(UTC), validade_s=int(validade.total_seconds()),
                            consulta=consulta)

    def link_navegador(self, chave: str, *, agora: datetime | None = None) -> str:
        """GET assinado para o navegador. Igual durante a hora cheia (cache do navegador)."""
        agora = (agora or datetime.now(UTC)).astimezone(UTC)
        return self._url("GET", chave, quando=agora.replace(minute=0, second=0, microsecond=0),
                         validade=VALIDADE_LINK)

    def _chamar(self, metodo: str, url: str, *, corpo: bytes | None = None,
                cabecalhos: dict[str, str] | None = None) -> tuple[int, bytes]:
        pedido = urllib.request.Request(url, data=corpo, method=metodo, headers=cabecalhos or {})
        try:
            with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE_S) as resposta:  # noqa: S310 (https fixo)
                return resposta.status, resposta.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise FalhaR2(f"R2 inacessível ({type(exc).__name__})") from None

    def gravar(self, chave: str, dados: bytes, *, tipo: str, cache: str | None = None) -> None:
        cabecalhos = {"Content-Type": tipo, "Content-Length": str(len(dados))}
        if cache:
            cabecalhos["Cache-Control"] = cache
        status, _ = self._chamar("PUT", self._url("PUT", chave), corpo=dados, cabecalhos=cabecalhos)
        if status != 200:
            raise FalhaR2(f"R2 recusou a gravação (HTTP {status})")

    def ler(self, chave: str) -> bytes | None:
        """Conteúdo, ou None se não existir."""
        status, corpo = self._chamar("GET", self._url("GET", chave))
        if status == 404:
            return None
        if status != 200:
            raise FalhaR2(f"R2 recusou a leitura (HTTP {status})")
        return corpo

    def existe(self, chave: str) -> bool:
        status, _ = self._chamar("HEAD", self._url("HEAD", chave))
        if status in (200, 404):
            return status == 200
        raise FalhaR2(f"R2 recusou a consulta (HTTP {status})")

    def apagar(self, chave: str) -> None:
        status, _ = self._chamar("DELETE", self._url("DELETE", chave))
        if status not in (200, 204, 404):
            raise FalhaR2(f"R2 recusou a exclusão (HTTP {status})")

    def listar(self, prefixo: str = "") -> Iterator[Objeto]:
        """Todos os objetos com o prefixo (ListObjectsV2, 1.000 por página)."""
        continuacao: str | None = None
        while True:
            consulta = {"list-type": "2", "max-keys": "1000"}
            if prefixo:
                consulta["prefix"] = prefixo
            if continuacao:
                consulta["continuation-token"] = continuacao
            status, corpo = self._chamar("GET", self._url("GET", consulta=consulta))
            if status != 200:
                raise FalhaR2(f"R2 recusou a listagem (HTTP {status})")
            raiz = ElementTree.fromstring(corpo)
            for item in raiz.iter(f"{_NS}Contents"):
                yield Objeto(
                    chave=item.findtext(f"{_NS}Key") or "",
                    tamanho=int(item.findtext(f"{_NS}Size") or 0),
                    modificado=datetime.fromisoformat((item.findtext(f"{_NS}LastModified") or "").replace("Z", "+00:00")),
                )
            if (raiz.findtext(f"{_NS}IsTruncated") or "").lower() != "true":
                return
            continuacao = raiz.findtext(f"{_NS}NextContinuationToken")
            if not continuacao:
                return
