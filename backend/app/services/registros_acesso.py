"""Guarda dos registros de acesso por 6 meses (Marco Civil, art. 15; Decreto 8.771/2016, art. 13).

- Grava no login e em todo pedido de quem está logado (``app/api/deps.py``): uma linha por sessão,
  IP e hora. Dentro da hora, só o último uso anda, no máximo a cada 5 minutos.
- Guarda por 184 dias (6 meses são de 181 a 184): nunca menos que a lei pede.
- Quem apaga é o ``limpar-demos``, 1 vez por dia. Conta apagada não apaga os registros antes disso.
- Consulta só pelo comando ``consultar-acessos``, que anota quem consultou e por quê. Nenhuma rota
  mostra registros de outra pessoa; a própria pessoa recebe os dela em "Baixar meus dados".

Nenhuma função faz commit. Nenhuma põe IP ou e-mail em log.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import AccessRecord, AccessRecordView, User, UserSession
from app.services.autenticacao import hash_email, hash_token

GUARDAR = timedelta(days=184)
ATUALIZAR_A_CADA = timedelta(minutes=5)


def registrar(db: Session, *, sessao_id: int, user_id: int, email: str, ip: str, porta: int | None,
              agora: datetime) -> bool:
    """True se gravou. Quase todo pedido só lê uma linha pelo índice e não grava nada."""
    hora = agora.replace(minute=0, second=0, microsecond=0)
    ultimo = db.scalar(select(AccessRecord.last_at).where(
        AccessRecord.session_ref == sessao_id, AccessRecord.ip == ip, AccessRecord.hour == hora))
    if ultimo is not None and agora - ultimo < ATUALIZAR_A_CADA:
        return False
    novo = insert(AccessRecord).values(session_ref=sessao_id, user_ref=user_id, email_hash=hash_email(email), ip=ip,
                                       port=porta, hour=hora, first_at=agora, last_at=agora)
    # Pedidos em paralelo chegam aqui juntos: o banco junta na mesma linha.
    db.execute(novo.on_conflict_do_update(
        index_elements=["session_ref", "ip", "hour"],
        set_={"last_at": func.greatest(AccessRecord.last_at, novo.excluded.last_at)}))
    return True


def registrar_login(db: Session, token: str, *, ip: str, porta: int | None, agora: datetime) -> None:
    """A sessão que acabou de abrir (senha, Google ou cadastro)."""
    sessao_id, user_id, email = db.execute(
        select(UserSession.id, User.id, User.email).join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == hash_token(token))).one()
    registrar(db, sessao_id=sessao_id, user_id=user_id, email=email, ip=ip, porta=porta, agora=agora)


def apagar_antigos(db: Session, *, agora: datetime) -> int:
    """Diário (limpar-demos)."""
    return db.execute(delete(AccessRecord).where(AccessRecord.last_at < agora - GUARDAR)).rowcount or 0


def consultar(db: Session, *, email: str, responsavel: str, motivo: str, de: datetime | None,
              ate: datetime | None, agora: datetime) -> Sequence[AccessRecord]:
    """Registros de uma conta (inclusive já apagada) no período [de, ate), do mais antigo ao mais novo.
    A consulta entra no inventário na mesma transação, mesmo quando não acha nada."""
    inicio = time.monotonic()
    email_h = hash_email(email)
    # Quem trocou de e-mail tem registros com o hash antigo e o novo: o número da conta junta os dois.
    contas = select(AccessRecord.user_ref).where(AccessRecord.email_hash == email_h)
    atual = select(User.id).where(func.lower(User.email) == email.strip().lower())
    condicoes = [AccessRecord.user_ref.in_(contas) | AccessRecord.user_ref.in_(atual)]
    if de is not None:
        condicoes.append(AccessRecord.last_at >= de)
    if ate is not None:
        condicoes.append(AccessRecord.first_at < ate)
    linhas = db.scalars(select(AccessRecord).where(*condicoes).order_by(AccessRecord.first_at, AccessRecord.id)).all()
    db.add(AccessRecordView(viewed_by=responsavel, reason=motivo, email_hash=email_h, period_from=de, period_to=ate,
                            row_count=len(linhas), viewed_at=agora,
                            duration_ms=int((time.monotonic() - inicio) * 1000)))
    db.flush()
    return linhas
