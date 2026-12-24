"""Worker da fila de e-mail.

    python -m app.correio.worker            (a partir de backend/; fica rodando)
    python -m app.correio.worker --uma-vez  (processa o que estiver pronto e sai)

Laço: pega até 10 e-mails prontos (reserva e commit), envia um por um fora da transação e grava o
resultado de cada um na hora. Fila vazia: espera EMAIL_INTERVALO_S (3 s). A cada hora, limpa o que
já não serve (fila.limpar). SIGTERM/SIGINT (docker stop): termina o e-mail em andamento e sai.

A cada volta grava a hora em /tmp/agro-email-vivo (o healthcheck do compose confere que o arquivo
é recente: worker travado fica "unhealthy").

Logs em "agro_mro.email": só id da linha, tipo, tentativa e código de erro. Nunca o
destinatário, o assunto, o link ou o corpo.
"""

from __future__ import annotations

import argparse
import logging
import signal
import time
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import EmailWorkerSettings, load_email_worker_settings
from app.core.logs import configurar_logs
from app.core.monitoramento import iniciar_sentry
from app.correio import fila
from app.correio.envio import Enviador, ErroDeEnvio, Mensagem, enviador_da_config
from app.correio.modelos import montar
from app.db.base import make_engine, make_sessionmaker
from app.models import EmailOutbox
from app.services.autenticacao import agora_utc

log = logging.getLogger("agro_mro.email")
ARQUIVO_VIVO = Path("/tmp/agro-email-vivo")
LIMPAR_A_CADA = timedelta(hours=1)


class Worker:
    def __init__(self, settings: EmailWorkerSettings, fabrica: sessionmaker[Session], enviador: Enviador,
                 *, relogio=agora_utc) -> None:
        self.settings = settings
        self.fabrica = fabrica
        self.enviador = enviador
        self.relogio = relogio
        self.parar = False
        self._ultima_limpeza: datetime | None = None

    def _mensagem(self, linha: EmailOutbox) -> Mensagem:
        assert linha.to_email is not None and linha.payload is not None
        conteudo = montar(linha.kind, linha.payload, url_publica=self.settings.APP_URL_PUBLICA,
                          fuso=self.settings.APP_DISPLAY_TIMEZONE)
        return Mensagem(linha.id, linha.to_email, conteudo.assunto, conteudo.texto, conteudo.html)

    def uma_rodada(self) -> int:
        """Envia o que estiver pronto (um lote). Devolve quantos tentou."""
        with self.fabrica() as db:
            lote = fila.pegar_lote(db, agora=self.relogio())
            mensagens = []
            for linha in lote:
                try:
                    mensagens.append((linha.id, linha.kind, linha.attempts, self._mensagem(linha)))
                except (KeyError, ValueError, TypeError):
                    # Conteúdo que não monta nunca vai montar: desiste já.
                    fila.marcar_erro(linha, codigo="conteudo_invalido", definitivo=True, agora=self.relogio())
                    log.error("e-mail descartado", extra={"email_id": linha.id, "tipo": linha.kind})
            db.commit()

        for email_id, tipo, tentativa, mensagem in mensagens:
            extra = {"email_id": email_id, "tipo": tipo, "tentativa": tentativa}
            try:
                self.enviador.enviar(mensagem)
            except ErroDeEnvio as erro:
                with self.fabrica() as db:
                    linha = db.get(EmailOutbox, email_id, with_for_update=True)
                    if linha is not None and linha.status == "enviando":
                        vai_tentar = fila.marcar_erro(linha, codigo=erro.codigo, definitivo=erro.definitivo,
                                                      agora=self.relogio())
                        db.commit()
                        nivel = logging.WARNING if vai_tentar else logging.ERROR
                        log.log(nivel, "e-mail não enviado (%s, %s)", erro.codigo,
                                "vai tentar de novo" if vai_tentar else "desistiu", extra=extra)
                continue
            with self.fabrica() as db:
                linha = db.get(EmailOutbox, email_id, with_for_update=True)
                if linha is not None and linha.status == "enviando":
                    fila.marcar_enviado(linha, agora=self.relogio())
                    db.commit()
            log.info("e-mail enviado", extra=extra)
        return len(mensagens)

    def limpar_se_preciso(self) -> None:
        agora = self.relogio()
        if self._ultima_limpeza is not None and agora - self._ultima_limpeza < LIMPAR_A_CADA:
            return
        with self.fabrica() as db:
            apagados = fila.limpar(db, agora=agora)
            db.commit()
        self._ultima_limpeza = agora
        if any(apagados.values()):
            log.info("limpeza: %s", ", ".join(f"{k}={v}" for k, v in apagados.items() if v))

    def rodar(self) -> None:
        log.info("worker de e-mail no ar (modo %s)", self.settings.EMAIL_MODO)
        while not self.parar:
            try:
                ARQUIVO_VIVO.write_text(self.relogio().isoformat())
                self.limpar_se_preciso()
                if self.uma_rodada() == 0:
                    self._dormir(self.settings.EMAIL_INTERVALO_S)
            except Exception:  # banco fora do ar etc.: registra e tenta de novo depois
                log.exception("erro no laço do worker de e-mail")
                self._dormir(max(self.settings.EMAIL_INTERVALO_S, 10))
        log.info("worker de e-mail parou")

    def _dormir(self, segundos: float) -> None:
        fim = time.monotonic() + segundos
        while not self.parar and time.monotonic() < fim:
            time.sleep(min(0.5, fim - time.monotonic()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.correio.worker", description="Worker da fila de e-mail")
    parser.add_argument("--uma-vez", action="store_true", help="processa o que estiver pronto e sai")
    args = parser.parse_args(argv)

    settings = load_email_worker_settings()
    configurar_logs(settings)
    iniciar_sentry(settings, "email")
    engine = make_engine(settings, nome="agro-mro-email")
    worker = Worker(settings, make_sessionmaker(engine), enviador_da_config(settings))
    try:
        if args.uma_vez:
            worker.limpar_se_preciso()
            while worker.uma_rodada():
                pass
            return 0

        def _parar(_sinal: int, _quadro: object) -> None:
            worker.parar = True

        signal.signal(signal.SIGTERM, _parar)
        signal.signal(signal.SIGINT, _parar)
        worker.rodar()
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
