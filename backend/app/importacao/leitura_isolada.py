"""Leitura da planilha fora do processo da API (etapa 3 da segurança da importação, 24/12/2026).

Por quê: a API roda com um processo só. Mesmo com os tetos do ``leitor`` (PR #23), uma planilha
montada para pesar pode prender a CPU ou subir a memória até o Linux matar a API, e aí todo mundo
cai junto. Aqui a leitura roda num processo filho (``python -m app.importacao.leitura_filho``),
com teto de memória (RLIMIT_AS, aplicado pelo próprio filho antes de abrir o arquivo) e de tempo.
Se estourar, morre só o filho e o envio é recusado com motivo claro.

- Teto de memória: ``LEITURA_MEMORIA_MB`` (padrão 768). Medido em 24/12/2026: uma planilha
  legítima de 160 mil linhas × 25 colunas (14 MB, perto do limite de 15 MB) usa ~600 MB para
  abrir. Passou do teto → recusa "grande demais depois de aberta" (o texto dos outros tetos).
- Teto de tempo: ``LEITURA_TEMPO_SEGUNDOS`` (padrão 100; o Nginx desiste em 120). Passou: o filho
  é morto → recusa "demorou demais para abrir".
- A resposta só vira planilha aqui depois que o filho saiu: o pico de memória da leitura (no
  filho) e o da planilha montada (na API) não acontecem juntos.
- Filho morto por sinal (ex.: falta de memória no sistema) → recusa "grande demais".
- O filho recebe só PATH e idioma no ambiente: nenhuma senha ou chave da API.
- ``LEITURA_ISOLADA=false`` ou sistema que não é Linux (Windows, PC do Hugo) → lê no próprio
  processo, como antes.
- Nunca repete a leitura sozinho: uma recusa é a resposta.

Nenhum conteúdo do arquivo vai para log: só o tipo de falha.
"""

from __future__ import annotations

import logging
import os
import pickle
import subprocess
import sys
from pathlib import Path

from app.importacao import leitor

LOG = logging.getLogger("agro_mro.importacao")

MB = 1024 * 1024
# Pasta que contém o pacote "app" (backend/ no repositório, /app na imagem).
RAIZ = Path(__file__).resolve().parents[2]

# Valores da configuração (create_app chama ``configurar``); os padrões são os do AppSettings.
_config: dict[str, float | bool] = {"ativa": True, "memoria_mb": 768, "tempo_segundos": 100.0}


def configurar(*, ativa: bool, memoria_mb: int, tempo_segundos: float) -> None:
    _config.update(ativa=ativa, memoria_mb=memoria_mb, tempo_segundos=float(tempo_segundos))


def disponivel() -> bool:
    return sys.platform.startswith("linux")


def demorou_demais() -> leitor.LeituraRecusada:
    return leitor.LeituraRecusada(
        "A planilha demorou demais para abrir. Apague as colunas e abas que não vai usar ou divida "
        "o arquivo em partes menores e envie uma de cada vez."
    )


def _ambiente() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "TZ")} | {
        "PYTHONDONTWRITEBYTECODE": "1"}


def ler(nome: str | None, conteudo: bytes, *, ativa: bool | None = None, memoria_mb: int | None = None,
        tempo_segundos: float | None = None) -> leitor.Planilha:
    """Mesmo contrato de ``leitor.ler``: devolve a Planilha ou levanta ``LeituraRecusada``.
    Sem argumentos, usa a configuração (``configurar``)."""
    ativa = bool(_config["ativa"]) if ativa is None else ativa
    memoria_mb = int(_config["memoria_mb"] if memoria_mb is None else memoria_mb)
    tempo_segundos = float(_config["tempo_segundos"] if tempo_segundos is None else tempo_segundos)
    if len(conteudo) > leitor.LIMITE_BYTES:
        raise leitor.ArquivoGrande()
    if not ativa or not disponivel():
        return leitor.ler(nome, conteudo)

    entrada = pickle.dumps((nome, conteudo), protocol=pickle.HIGHEST_PROTOCOL)
    comando = [sys.executable, "-m", "app.importacao.leitura_filho", str(memoria_mb * MB)]
    try:
        processo = subprocess.Popen(comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, cwd=RAIZ, env=_ambiente(), close_fds=True)
    except OSError as exc:
        # Sem como criar o filho (raro): lê aqui mesmo para não parar a importação.
        LOG.error("leitura isolada indisponível; lendo no processo da API", extra={"erro_tipo": type(exc).__name__})
        return leitor.ler(nome, conteudo)
    with processo:  # fecha os pipes e espera o filho em qualquer saída
        try:
            # communicate só volta depois que o filho saiu: os picos de memória não se somam.
            bruto, _ = processo.communicate(entrada, timeout=tempo_segundos)
        except subprocess.TimeoutExpired:
            processo.kill()
            processo.communicate()
            LOG.warning("leitura de planilha passou do tempo", extra={"estado": "tempo_esgotado"})
            raise demorou_demais() from None
        finally:
            del entrada

    tipo, valor = ("morto", None)
    if processo.returncode == 0 and bruto:
        try:
            tipo, valor = pickle.loads(bruto)
        except Exception:  # resposta cortada: trata como filho morto
            tipo, valor = ("morto", None)
    if tipo == "ok":
        return valor
    if tipo == "recusa":
        raise leitor.LeituraRecusada(valor)
    if tipo == "grande":
        raise leitor.ArquivoGrande()
    LOG.warning("leitura de planilha recusada pelo teto do processo",
                extra={"estado": tipo, "codigo_saida": processo.returncode})
    raise leitor._grande_demais()
