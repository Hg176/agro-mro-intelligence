"""Recuperação de senha por link no e-mail (10/12/2026).

Regras:
- Pedido ("esqueci a senha"): a resposta é SEMPRE a mesma, exista o e-mail ou não (não revela
  quem tem conta). Só usuário ativo recebe o link.
- Limites, em 1 hora: 3 pedidos por e-mail (os seguintes são aceitos e ignorados, em silêncio,
  para não revelar nada) e 10 por IP (429 com Retry-After: não revela se o e-mail existe).
- Token: 32 bytes aleatórios (secrets.token_urlsafe), o banco guarda só sha256. Vale 30 minutos,
  uso único. Pedir de novo invalida o link anterior.
- O e-mail entra na fila na MESMA transação do token (fila.enfileirar).
- Redefinir: senha de 8 a 128 (as mesmas regras de sempre); marca o token como usado, invalida
  os outros links da pessoa, encerra TODAS as sessões e enfileira o aviso "senha alterada".
  Também libera o bloqueio de tentativas do e-mail (grava um acerto em login_attempts), para a
  pessoa conseguir entrar logo com a senha nova.

Toda função recebe ``agora``. Nenhuma faz commit. Nenhuma registra e-mail em claro, senha ou token.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import senhas
from app.correio import fila
from app.models import PasswordResetRequest, PasswordResetToken, User
from app.services.autenticacao import (
    hash_email,
    hash_token,
    normalizar_email,
    novo_token,
    registrar_tentativa,
    revogar_todas_do_usuario,
)

VALIDADE = timedelta(minutes=30)
JANELA = timedelta(hours=1)
LIMITE_POR_EMAIL = 3
LIMITE_POR_IP = 10


class MuitosPedidos(Exception):
    def __init__(self, segundos: int) -> None:
        super().__init__("muitos pedidos")
        self.segundos = max(1, segundos)


class LinkInvalido(Exception):
    """Token inexistente, vencido, já usado ou de usuário inativo (sempre o mesmo erro)."""


@dataclass(frozen=True)
class Pedido:
    enviou: bool  # só para log e teste; a rota responde igual nos dois casos


def pedir(db: Session, email: str, ip: str, *, agora: datetime) -> Pedido:
    inicio = agora - JANELA
    pedidos_ip = list(db.scalars(select(PasswordResetRequest.created_at).where(
        PasswordResetRequest.ip == ip, PasswordResetRequest.created_at > inicio)))
    if len(pedidos_ip) >= LIMITE_POR_IP:
        restante = (min(pedidos_ip) + JANELA - agora).total_seconds()
        raise MuitosPedidos(int(restante) + 1)

    email_h = hash_email(email)
    db.add(PasswordResetRequest(email_hash=email_h, ip=ip, created_at=agora))
    db.flush()
    pedidos_email = db.scalar(select(func.count()).select_from(PasswordResetRequest).where(
        PasswordResetRequest.email_hash == email_h, PasswordResetRequest.created_at > inicio))
    if pedidos_email > LIMITE_POR_EMAIL:
        return Pedido(enviou=False)

    usuario = db.scalar(select(User).where(func.lower(User.email) == normalizar_email(email)))
    if usuario is None or not usuario.is_active:
        return Pedido(enviou=False)

    # O link anterior deixa de valer.
    db.execute(update(PasswordResetToken)
               .where(PasswordResetToken.user_id == usuario.id, PasswordResetToken.used_at.is_(None))
               .values(used_at=agora))
    token = novo_token()
    linha = PasswordResetToken(token_hash=hash_token(token), user_id=usuario.id, created_at=agora,
                               expires_at=agora + VALIDADE)
    db.add(linha)
    db.flush()
    fila.enfileirar(
        db, tipo="redefinir_senha", para=usuario.email, user_id=usuario.id, agora=agora,
        dados={"nome": usuario.name, "token": token, "minutos": int(VALIDADE.total_seconds() // 60)},
        chave=f"redefinir_senha:{linha.id}", expira_em=linha.expires_at,
    )
    return Pedido(enviou=True)


def _token_valido(db: Session, token: str, *, agora: datetime, travar: bool) -> tuple[PasswordResetToken, User]:
    if not token or len(token) > 200:
        raise LinkInvalido()
    consulta = (select(PasswordResetToken, User).join(User, User.id == PasswordResetToken.user_id)
                .where(PasswordResetToken.token_hash == hash_token(token)))
    if travar:
        consulta = consulta.with_for_update(of=PasswordResetToken)
    linha = db.execute(consulta).one_or_none()
    if linha is None:
        raise LinkInvalido()
    registro, usuario = linha
    if registro.used_at is not None or registro.expires_at <= agora or not usuario.is_active:
        raise LinkInvalido()
    return registro, usuario


def conferir(db: Session, token: str, *, agora: datetime) -> None:
    """Só diz se o link ainda vale (a tela mostra "link vencido" antes de a pessoa digitar)."""
    _token_valido(db, token, agora=agora, travar=False)


def redefinir(db: Session, token: str, senha_nova: str, ip: str, *, agora: datetime) -> int:
    """Troca a senha. Erros: LinkInvalido, senhas.SenhaInvalida. Devolve o user_id."""
    senhas.validar(senha_nova)
    registro, usuario = _token_valido(db, token, agora=agora, travar=True)
    usuario.password_hash = senhas.gerar_hash(senha_nova)
    db.execute(update(PasswordResetToken)
               .where(PasswordResetToken.user_id == usuario.id, PasswordResetToken.used_at.is_(None))
               .values(used_at=agora))
    revogar_todas_do_usuario(db, usuario.id, agora=agora)
    registrar_tentativa(db, usuario.email, ip, sucesso=True, agora=agora)
    fila.enfileirar(
        db, tipo="senha_alterada", para=usuario.email, user_id=usuario.id, agora=agora,
        dados={"nome": usuario.name, "quando": agora.isoformat()}, chave=f"senha_alterada:reset:{registro.id}",
    )
    return usuario.id
