"""Limite de frequência em memória (janela deslizante), por chave.

A API roda em UM processo (docker-compose.prod.yml, WEB_CONCURRENCY=1), então a memória do
processo basta: não precisa de Redis. Se um dia houver mais de um processo, cada um conta só o
que recebeu (o limite fica N vezes mais folgado): trocar por um contador compartilhado.

O Nginx tem o seu próprio limite por IP (infra/nginx/agro-mro.conf.template); este aqui é por
usuário, que o Nginx não enxerga.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable, Hashable


class JanelaDeslizante:
    """Até ``maximo`` eventos por ``segundos``, por chave."""

    def __init__(self, maximo: int, segundos: float, relogio: Callable[[], float] = time.monotonic) -> None:
        self.maximo = maximo
        self.segundos = segundos
        self._relogio = relogio
        self._eventos: dict[Hashable, deque[float]] = {}
        self._trava = threading.Lock()

    def _podar(self, agora: float) -> None:
        corte = agora - self.segundos
        for chave in list(self._eventos):
            fila = self._eventos[chave]
            while fila and fila[0] <= corte:
                fila.popleft()
            if not fila:
                del self._eventos[chave]

    def tentar(self, chave: Hashable) -> int | None:
        """Registra o evento e devolve None, ou devolve em quantos segundos libera (sem registrar)."""
        with self._trava:
            agora = self._relogio()
            self._podar(agora)
            fila = self._eventos.setdefault(chave, deque())
            if len(fila) >= self.maximo:
                return max(1, math.ceil(fila[0] + self.segundos - agora))
            fila.append(agora)
            return None

    def contar(self, chave: Hashable) -> int:
        """Registra o evento (sempre) e devolve quantos há na janela, ele incluído."""
        with self._trava:
            agora = self._relogio()
            self._podar(agora)
            fila = self._eventos.setdefault(chave, deque())
            fila.append(agora)
            return len(fila)

    def limpar(self) -> None:
        with self._trava:
            self._eventos.clear()
