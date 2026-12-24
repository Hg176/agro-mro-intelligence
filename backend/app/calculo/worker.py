"""Serviço de cálculo da Visão geral (fila no Postgres: app/services/fila_calculo.py).

    python -m app.calculo.worker            (a partir de backend/; fica rodando)
    python -m app.calculo.worker --uma-vez  (calcula o que estiver na fila e sai)

Laço: confere pedidos interrompidos (o serviço morreu no meio), pega o pedido mais antigo,
calcula com ``visao_geral.obter`` (a mesma função da API) e grava o resultado. Um espaço por vez:
a memória fica a de um cálculo, por mais clientes que importem juntos. Fila vazia: espera
CALCULO_INTERVALO_S (2 s). SIGTERM/SIGINT (docker stop): termina o cálculo em andamento e sai
(o compose dá 120 s; passou disso, o pedido é retomado como interrompido).

Uma thread grava a hora em /tmp/agro-calculo-vivo a cada 10 s (o healthcheck do compose confere
que o arquivo é recente). Logs em "agro_mro.calculo": só o id do espaço, duração e tipo de erro.
"""

from __future__ import annotations

import argparse
import logging
import signal
import threading
import time
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import CalculoWorkerSettings, load_calculo_worker_settings
from app.core.logs import configurar_logs
from app.core.monitoramento import iniciar_sentry
from app.db.base import make_engine, make_sessionmaker
from app.models import CalculoFila
from app.services import fila_calculo, visao_geral
from app.services.autenticacao import agora_utc

log = logging.getLogger("agro_mro.calculo")
ARQUIVO_VIVO = Path("/tmp/agro-calculo-vivo")
PULSO_S = 10


class Worker:
    def __init__(self, settings: CalculoWorkerSettings, fabrica: sessionmaker[Session], *,
                 relogio=agora_utc, calcular=visao_geral.obter) -> None:
        self.settings = settings
        self.fabrica = fabrica
        self.relogio = relogio
        self.calcular = calcular
        self.parar = False

    def recuperar(self) -> None:
        with self.fabrica() as db:
            voltas = fila_calculo.recuperar_interrompidos(db, visao_geral.TRAVA_VISAO_GERAL, agora=self.relogio())
            db.commit()
        for workspace_id, vai_tentar in voltas:
            log.warning("cálculo interrompido (%s)", "vai tentar de novo" if vai_tentar else "desistiu",
                        extra={"workspace_id": workspace_id, "estado": "interrompido"})

    def uma_rodada(self) -> bool:
        """Calcula um pedido, se houver. Devolve False com a fila vazia."""
        with self.fabrica() as db:
            linha = fila_calculo.pegar(db, agora=self.relogio())
            if linha is None:
                db.rollback()
                return False
            pedido_id, workspace_id, tentativa = linha.id, linha.workspace_id, linha.attempts
            db.commit()
        extra = {"workspace_id": workspace_id, "tentativa": tentativa}
        inicio = time.monotonic()
        erro: str | None = None
        falha: Exception | None = None
        try:
            self.calcular(self.fabrica, workspace_id)
        except Exception as exc:  # registra e segue para o próximo pedido
            erro = type(exc).__name__
            falha = exc
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        with self.fabrica() as db:
            linha = db.get(CalculoFila, pedido_id, with_for_update=True)
            if linha is None or linha.status != "calculando":  # espaço apagado no meio, etc.
                db.rollback()
                return True
            if erro is None:
                fila_calculo.concluir(linha, agora=self.relogio(), duracao_ms=duracao_ms)
                db.commit()
                log.info("visão geral calculada", extra={**extra, "duracao_ms": duracao_ms, "estado": "pronta"})
            else:
                vai_tentar = fila_calculo.falhar(linha, erro, agora=self.relogio())
                db.commit()
                log.log(logging.WARNING if vai_tentar else logging.ERROR, "cálculo da visão geral falhou (%s)",
                        "vai tentar de novo" if vai_tentar else "desistiu",
                        extra={**extra, "duracao_ms": duracao_ms, "estado": "falhou", "erro_tipo": erro},
                        # Na desistência vai o traceback (log e Sentry); nas tentativas, só o tipo.
                        exc_info=None if vai_tentar else falha)
        return True

    def rodar(self) -> None:
        log.info("serviço de cálculo no ar")
        while not self.parar:
            try:
                self.recuperar()
                if not self.uma_rodada():
                    self._dormir(self.settings.CALCULO_INTERVALO_S)
            except Exception:  # banco fora do ar etc.: registra e tenta de novo depois
                log.exception("erro no laço do serviço de cálculo")
                self._dormir(max(self.settings.CALCULO_INTERVALO_S, 10))
        log.info("serviço de cálculo parou")

    def _dormir(self, segundos: float) -> None:
        fim = time.monotonic() + segundos
        while not self.parar and time.monotonic() < fim:
            time.sleep(min(0.5, max(0.0, fim - time.monotonic())))


def _pulso(parar: threading.Event) -> None:
    while not parar.is_set():
        try:
            ARQUIVO_VIVO.write_text(str(time.time()))
        except OSError:
            pass
        parar.wait(PULSO_S)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.calculo.worker", description="Serviço de cálculo")
    parser.add_argument("--uma-vez", action="store_true", help="calcula o que estiver na fila e sai")
    args = parser.parse_args(argv)

    settings = load_calculo_worker_settings()
    configurar_logs(settings)
    iniciar_sentry(settings, "calculo")
    engine = make_engine(settings, nome="agro-mro-calculo")
    worker = Worker(settings, make_sessionmaker(engine))
    try:
        if args.uma_vez:
            worker.recuperar()
            while worker.uma_rodada():
                pass
            return 0

        def _parar(_sinal: int, _quadro: object) -> None:
            worker.parar = True

        signal.signal(signal.SIGTERM, _parar)
        signal.signal(signal.SIGINT, _parar)
        fim_pulso = threading.Event()
        threading.Thread(target=_pulso, args=(fim_pulso,), daemon=True, name="pulso").start()
        try:
            worker.rodar()
        finally:
            fim_pulso.set()
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
