"""Fila de e-mail no Postgres (padrão "transactional outbox").

Por que uma tabela no Postgres e não Redis/RabbitMQ/Celery (decisão de 10/12/2026):
- o e-mail nasce na MESMA transação do evento (o token de redefinição, a troca de senha). Se a
  transação volta, o e-mail some junto; se ela grava, o e-mail com certeza fica na fila. Com uma
  fila externa haveria dois sistemas para manter coerentes;
- a VPS já tem o Postgres com backup diário; nada novo para instalar, vigiar ou pagar;
- o volume é pequeno (dezenas por dia). ``FOR UPDATE SKIP LOCKED`` deixa rodar mais de um worker
  sem mandar o mesmo e-mail duas vezes, se um dia precisar.

Estados: pendente → enviando → enviado | falhou | expirado (os três últimos são finais).
- ``enviando`` é uma reserva: o worker pega a linha e põe ``next_attempt_at = agora + 2 min``. Se
  o worker morrer no meio, a reserva vence e outro pega de novo. Consequência conhecida: o e-mail
  pode sair duas vezes se o processo cair DEPOIS do servidor SMTP aceitar e ANTES de gravar
  "enviado" (entrega "pelo menos uma vez"). Para estes e-mails (link de senha, aviso) é aceitável.
- erro temporário (rede, 4xx, autenticação do SMTP): tenta de novo em 1 min, 5 min, 30 min, 2 h e
  6 h (com variação de ±20 %), no máximo 6 tentativas; depois, ``falhou``.
- erro definitivo (5xx, destinatário recusado): ``falhou`` na hora.
- ``expires_at`` vencido antes de enviar (ex.: link de 30 min que ficou preso): ``expirado``.
Ao terminar, o destinatário e o conteúdo são apagados da linha (fica o registro sem conteúdo).

Nenhuma função daqui faz commit, menos as do worker (que dizem isso no nome da função).
"""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    EmailChangeRequest,
    EmailOutbox,
    GoogleLoginRequest,
    PasswordResetRequest,
    PasswordResetToken,
    SignupRequest,
    StaffAccessToken,
)
from app.models.conta import TIPOS_EMAIL

MAX_TENTATIVAS = 6
ESPERAS = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2),
           timedelta(hours=6))
RESERVA = timedelta(minutes=2)
LOTE = 10
FINAIS = ("enviado", "falhou", "expirado")

GUARDAR_REGISTRO = timedelta(days=30)
GUARDAR_PEDIDOS_SENHA = timedelta(hours=24)
GUARDAR_TOKENS_VENCIDOS = timedelta(days=7)
GUARDAR_IDAS_GOOGLE = timedelta(days=1)
APAGAR_POR_VEZ = 1000


def hash_destinatario(email: str) -> str:
    return hashlib.sha256("".join(email.split()).lower().encode("utf-8")).hexdigest()


def enfileirar(db: Session, *, tipo: str, para: str, dados: dict[str, Any], chave: str, agora: datetime,
               user_id: int | None = None, expira_em: datetime | None = None) -> bool:
    """Põe o e-mail na fila. A mesma ``chave`` nunca entra duas vezes (devolve False).

    Chame dentro da transação do evento que gerou o e-mail; quem chama faz o commit.
    """
    if tipo not in TIPOS_EMAIL:
        raise ValueError(f"tipo de e-mail desconhecido: {tipo}")
    resultado = db.execute(
        insert(EmailOutbox).values(
            kind=tipo, idempotency_key=chave, user_id=user_id, to_email=para.strip(),
            to_hash=hash_destinatario(para), payload=dados, status="pendente", attempts=0,
            next_attempt_at=agora, expires_at=expira_em, created_at=agora,
        ).on_conflict_do_nothing(index_elements=["idempotency_key"]).returning(EmailOutbox.id)
    )
    return resultado.scalar_one_or_none() is not None


def _finalizar(linha: EmailOutbox, estado: str, agora: datetime, erro: str | None = None) -> None:
    linha.status = estado
    linha.finished_at = agora
    linha.last_error = erro
    linha.to_email = None
    linha.payload = None
    if estado == "enviado":
        linha.sent_at = agora


def espera_depois(tentativa: int, sorteio: random.Random | None = None) -> timedelta:
    """Espera antes da próxima tentativa (tentativa 1 → 1 min, 2 → 5 min, ...), ±20 %."""
    base = ESPERAS[min(tentativa, len(ESPERAS)) - 1]
    fator = (sorteio or random).uniform(0.8, 1.2)
    return timedelta(seconds=base.total_seconds() * fator)


def pegar_lote(db: Session, *, agora: datetime, limite: int = LOTE) -> list[EmailOutbox]:
    """Reserva até ``limite`` e-mails prontos para enviar (pendentes e reservas vencidas).

    Vencidos viram ``expirado``; reserva vencida que já gastou as tentativas vira ``falhou``.
    Quem chama faz o commit LOGO DEPOIS (a reserva só vale gravada).
    """
    linhas = db.scalars(
        select(EmailOutbox)
        .where(EmailOutbox.status.in_(("pendente", "enviando")), EmailOutbox.next_attempt_at <= agora)
        .order_by(EmailOutbox.next_attempt_at, EmailOutbox.id)
        .limit(limite)
        .with_for_update(skip_locked=True)
    ).all()
    prontos: list[EmailOutbox] = []
    for linha in linhas:
        if linha.expires_at is not None and linha.expires_at <= agora:
            _finalizar(linha, "expirado", agora, "venceu_antes_de_enviar")
            continue
        if linha.attempts >= MAX_TENTATIVAS:
            _finalizar(linha, "falhou", agora, linha.last_error or "interrompido")
            continue
        linha.status = "enviando"
        linha.attempts += 1
        linha.next_attempt_at = agora + RESERVA
        prontos.append(linha)
    return prontos


def marcar_enviado(linha: EmailOutbox, *, agora: datetime) -> None:
    _finalizar(linha, "enviado", agora)


def marcar_erro(linha: EmailOutbox, *, codigo: str, definitivo: bool, agora: datetime,
                sorteio: random.Random | None = None) -> bool:
    """Registra o erro. Devolve True se ainda vai tentar de novo."""
    if definitivo or linha.attempts >= MAX_TENTATIVAS:
        _finalizar(linha, "falhou", agora, codigo)
        return False
    linha.status = "pendente"
    linha.last_error = codigo
    linha.next_attempt_at = agora + espera_depois(linha.attempts, sorteio)
    return True


def limpar(db: Session, *, agora: datetime) -> dict[str, int]:
    """Apaga o que já não serve (no máximo 1000 linhas por tabela a cada chamada)."""

    def _apagar(modelo: Any, condicao: Any) -> int:
        ids = select(modelo.id).where(condicao).limit(APAGAR_POR_VEZ).scalar_subquery()
        return db.execute(delete(modelo).where(modelo.id.in_(ids))).rowcount or 0

    return {
        "email_outbox": _apagar(EmailOutbox, EmailOutbox.status.in_(FINAIS)
                                & (EmailOutbox.finished_at < agora - GUARDAR_REGISTRO)),
        "password_reset_requests": _apagar(PasswordResetRequest,
                                           PasswordResetRequest.created_at < agora - GUARDAR_PEDIDOS_SENHA),
        "password_reset_tokens": _apagar(PasswordResetToken,
                                         PasswordResetToken.expires_at < agora - GUARDAR_TOKENS_VENCIDOS),
        "staff_access_tokens": _apagar(StaffAccessToken,
                                       StaffAccessToken.expires_at < agora - GUARDAR_TOKENS_VENCIDOS),
        "google_login_requests": _apagar(GoogleLoginRequest,
                                         GoogleLoginRequest.expires_at < agora - GUARDAR_IDAS_GOOGLE),
        # Pedido de cadastro guarda nome, e-mail e hash da senha: some 1 dia depois de vencer.
        "signup_requests": _apagar(SignupRequest, SignupRequest.expires_at < agora - GUARDAR_IDAS_GOOGLE),
        # Pedido de troca de e-mail guarda o e-mail novo: some 1 dia depois de vencer.
        "email_change_requests": _apagar(EmailChangeRequest,
                                         EmailChangeRequest.expires_at < agora - GUARDAR_IDAS_GOOGLE),
    }


def resumo(db: Session) -> dict[str, int]:
    """Quantos e-mails em cada estado (para o comando de operação)."""
    linhas = db.execute(select(EmailOutbox.status, func.count()).group_by(EmailOutbox.status)).all()
    return {estado: total for estado, total in linhas}
