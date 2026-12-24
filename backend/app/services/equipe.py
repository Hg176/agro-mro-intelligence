"""Acesso da equipe ao painel (/admin) e o registro do que a equipe faz (Hugo, 24/12/2026).

- Quem entra: só quem tem ``users.is_staff``, ligado pelo comando ``marcar-equipe`` na VPS. Nenhuma
  rota liga a marca. Tirar a marca (``desmarcar-equipe``) vale no pedido seguinte.
- Confirmação: além da sessão, a pessoa abre um link enviado ao e-mail da conta. O link vale 15
  minutos, uma vez, e SÓ no mesmo navegador (sessão) que pediu: quem roubar a senha e pedir o link de
  outro computador não entra se a pessoa clicar sem querer no e-mail. Confirmado, o painel fica
  aberto por 12 horas naquela sessão.
- A troca de e-mail de quem é da equipe é recusada na tela Minha conta (``conta.pedir_troca_email``):
  senão, com a senha roubada, bastaria trocar o e-mail para receber o link.
- Registro (``staff_log``): entrada, cada abertura de tela com dado de cliente e cada ação, com quem,
  quando e o número da conta. Reabrir a mesma coisa em menos de 10 minutos não repete a linha.
  Guardado 1 ano.

Nenhuma função daqui faz commit nem registra e-mail, nome de cliente, texto ou token.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.limites import JanelaDeslizante
from app.correio import fila
from app.models import StaffAccessToken, StaffLog, User, UserSession
from app.services.autenticacao import hash_token, novo_token

VALIDADE_LINK = timedelta(minutes=15)
ACESSO_VALE = timedelta(hours=12)
PEDIDOS_POR_HORA = JanelaDeslizante(5, 3600)
REPETIR_LEITURA = timedelta(minutes=10)
GUARDAR_REGISTRO = timedelta(days=365)


class LinkInvalido(Exception):
    """Inexistente, vencido, usado, substituído ou de outra pessoa (sempre o mesmo erro)."""


class OutroNavegador(Exception):
    """O link é da pessoa e ainda vale, mas foi pedido em outra sessão."""


class MuitosPedidos(Exception):
    def __init__(self, espera_s: int) -> None:
        super().__init__(espera_s)
        self.espera_s = espera_s


# --- marca (só app.cli) ---------------------------------------------------------------------------

def marcar(db: Session, usuario: User) -> bool:
    """False se já era da equipe."""
    if usuario.is_staff:
        return False
    usuario.is_staff = True
    return True


def desmarcar(db: Session, usuario: User, *, agora: datetime) -> bool:
    if not usuario.is_staff:
        return False
    usuario.is_staff = False
    db.execute(update(UserSession).where(UserSession.user_id == usuario.id).values(staff_until=None))
    _invalidar_links(db, usuario.id, agora=agora)
    return True


def listar(db: Session) -> list[User]:
    return list(db.scalars(select(User).where(User.is_staff.is_(True)).order_by(User.id)))


# --- confirmação por e-mail -----------------------------------------------------------------------

def _invalidar_links(db: Session, user_id: int, *, agora: datetime) -> None:
    db.execute(update(StaffAccessToken).where(StaffAccessToken.user_id == user_id,
                                              StaffAccessToken.used_at.is_(None)).values(used_at=agora))


def pedir_link(db: Session, user_id: int, sessao_id: int, *, agora: datetime) -> None:
    """Manda o link para o e-mail da conta. O anterior deixa de valer. Erro: MuitosPedidos."""
    espera = PEDIDOS_POR_HORA.tentar(user_id)
    if espera is not None:
        raise MuitosPedidos(espera)
    usuario = db.get(User, user_id)
    assert usuario is not None and usuario.is_staff
    _invalidar_links(db, user_id, agora=agora)
    token = novo_token()
    linha = StaffAccessToken(token_hash=hash_token(token), user_id=user_id, session_id=sessao_id, created_at=agora,
                             expires_at=agora + VALIDADE_LINK)
    db.add(linha)
    db.flush()
    fila.enfileirar(db, tipo="painel_acesso", para=usuario.email, user_id=user_id, agora=agora,
                    dados={"nome": usuario.name, "token": token, "minutos": int(VALIDADE_LINK.total_seconds() // 60),
                           "quando": agora.isoformat()},
                    chave=f"painel_acesso:{linha.id}", expira_em=linha.expires_at)


def confirmar(db: Session, token: str, user_id: int, sessao_id: int, *, agora: datetime) -> datetime:
    """Abre o painel nesta sessão e devolve até quando. Erros: LinkInvalido, OutroNavegador."""
    if not token or len(token) > 200:
        raise LinkInvalido
    linha = db.scalar(select(StaffAccessToken).where(StaffAccessToken.token_hash == hash_token(token))
                      .with_for_update())
    if linha is None or linha.user_id != user_id or linha.used_at is not None or linha.expires_at <= agora:
        raise LinkInvalido
    if linha.session_id != sessao_id:
        raise OutroNavegador
    linha.used_at = agora
    sessao = db.get(UserSession, sessao_id)
    assert sessao is not None
    sessao.staff_until = min(agora + ACESSO_VALE, sessao.absolute_expires_at)
    return sessao.staff_until


def fechar(db: Session, sessao_id: int) -> None:
    db.execute(update(UserSession).where(UserSession.id == sessao_id).values(staff_until=None))


# --- registro -------------------------------------------------------------------------------------

def registrar(db: Session, user_id: int, nome: str, acao: str, *, agora: datetime, conta: int | None = None,
              item: int | None = None) -> None:
    db.add(StaffLog(user_id=user_id, user_name=nome, action=acao, account_ref=conta, item_id=item, created_at=agora))


def registrar_leitura(db: Session, user_id: int, nome: str, acao: str, *, agora: datetime, conta: int | None = None,
                      item: int | None = None) -> bool:
    """Como ``registrar``, mas a mesma leitura em menos de 10 minutos não repete. True se gravou."""
    repetida = db.scalar(select(StaffLog.id).where(
        StaffLog.user_id == user_id, StaffLog.action == acao, StaffLog.account_ref.is_not_distinct_from(conta),
        StaffLog.item_id.is_not_distinct_from(item), StaffLog.created_at > agora - REPETIR_LEITURA).limit(1))
    if repetida is not None:
        return False
    registrar(db, user_id, nome, acao, agora=agora, conta=conta, item=item)
    return True


def apagar_antigos(db: Session, *, agora: datetime) -> int:
    """Diário (limpar-demos): registro com mais de 1 ano. Não faz commit."""
    return db.execute(delete(StaffLog).where(StaffLog.created_at < agora - GUARDAR_REGISTRO)).rowcount or 0
