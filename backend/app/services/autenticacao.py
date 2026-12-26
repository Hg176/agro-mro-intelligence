"""Autenticação: sessões no servidor, bloqueio de tentativas e escolha do espaço.

Decisões do Hugo (01/12/2026; prazos revistos em 02/12/2026), não reabrir:
- Sessão no servidor (não JWT, sem refresh token). O cookie leva um token aleatório de 32 bytes
  (secrets.token_urlsafe(32)); o banco guarda só sha256(token). Novo token a cada login.
- Expiração: sem "manter conectado", 12 h sem uso e no máximo 7 dias; com "manter conectado",
  7 dias sem uso e teto de 30 dias desde o login (usar a sessão desliza os 7 dias, mas nunca
  passa do teto). last_seen_at é atualizado no máximo a cada 5 minutos.
- A linha da sessão que terminou é apagada 30 dias depois do fim (GUARDAR_ENCERRADAS), na rotina
  diária: o rótulo do aparelho e os horários não ficam até a conta ser apagada.
- Bloqueio: 5 falhas do mesmo e-mail em 15 min bloqueiam o e-mail por 15 min; 30 falhas do mesmo
  IP em 15 min bloqueiam o IP por 15 min. E-mail inexistente conta igual. Login certo zera só o
  contador do e-mail. O e-mail é guardado como sha256 do e-mail normalizado.
  Tentativa feita durante o bloqueio não é registrada: o bloqueio termina 15 min depois da
  falha que o disparou.
- Escolher espaço: só se for membro; não membro e inexistente dão o MESMO erro.

Toda função recebe ``agora`` (relógio injetável nos testes). Nenhuma faz commit: quem chama
decide a transação. Nenhuma registra e-mail em claro, senha ou token.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core import aparelho, senhas
from app.core.permissoes import permissoes as matriz_permissoes
from app.models import LoginAttempt, User, UserSession, Workspace, WorkspaceMember

OCIOSA_NORMAL = timedelta(hours=12)
MAXIMA_NORMAL = timedelta(days=7)
OCIOSA_PERSISTENTE = timedelta(days=7)
MAXIMA_PERSISTENTE = timedelta(days=30)
RENOVAR_A_CADA = timedelta(minutes=5)
# Mudou aqui, mude também o prazo na Política de privacidade (§2, linha "Sessão").
GUARDAR_ENCERRADAS = timedelta(days=30)

JANELA_BLOQUEIO = timedelta(minutes=15)
LIMITE_POR_EMAIL = 5
LIMITE_POR_IP = 30
GUARDAR_TENTATIVAS = timedelta(hours=24)
APAGAR_POR_VEZ = 1000


def agora_utc() -> datetime:
    return datetime.now(UTC)


# --- erros -------------------------------------------------------------------------------


class CredenciaisInvalidas(Exception):
    """E-mail ou senha não conferem, usuário inativo ou sem espaço (a resposta é a mesma)."""


class Bloqueado(Exception):
    def __init__(self, segundos: int) -> None:
        super().__init__("muitas tentativas")
        self.segundos = max(1, segundos)


class EspacoNaoEncontrado(Exception):
    """Workspace inexistente ou do qual o usuário não é membro (mesmo erro)."""


# --- tokens e e-mail -----------------------------------------------------------------------


def novo_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalizar_email(email: str) -> str:
    return "".join(email.split()).lower()


def hash_email(email: str) -> str:
    return hashlib.sha256(normalizar_email(email).encode("utf-8")).hexdigest()


# --- sessões -------------------------------------------------------------------------------


def _prazos(persistente: bool) -> tuple[timedelta, timedelta]:
    return (OCIOSA_PERSISTENTE, MAXIMA_PERSISTENTE) if persistente else (OCIOSA_NORMAL, MAXIMA_NORMAL)


def criar_sessao(
    db: Session, user_id: int, *, persistente: bool, workspace_id: int | None, agora: datetime
) -> tuple[str, UserSession]:
    """Devolve (token para o cookie, sessão). Só o hash do token vai para o banco."""
    ociosa, maxima = _prazos(persistente)
    token = novo_token()
    sessao = UserSession(
        token_hash=hash_token(token), user_id=user_id, workspace_id=workspace_id, persistent=persistente,
        created_at=agora, last_seen_at=agora, idle_expires_at=agora + ociosa, absolute_expires_at=agora + maxima,
    )
    db.add(sessao)
    db.flush()
    return token, sessao


def rotular_sessao(db: Session, token: str, user_agent: str | None) -> None:
    """Grava o rótulo do aparelho ("Chrome no Windows") na sessão recém-aberta. Quem chama faz o commit."""
    rotulo = aparelho.descrever(user_agent)
    if rotulo is not None:
        db.execute(update(UserSession).where(UserSession.token_hash == hash_token(token))
                   .values(device_label=rotulo))


def ler_sessao(db: Session, token: str | None, *, agora: datetime) -> tuple[UserSession, User] | None:
    """Sessão válida: existe, não revogada, nem ociosa nem vencida, usuário ativo."""
    if not token:
        return None
    linha = db.execute(
        select(UserSession, User).join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == hash_token(token))
    ).one_or_none()
    if linha is None:
        return None
    sessao, usuario = linha
    if (sessao.revoked_at is not None or sessao.idle_expires_at <= agora
            or sessao.absolute_expires_at <= agora or not usuario.is_active):
        return None
    return sessao, usuario


def renovar(sessao: UserSession, *, agora: datetime) -> bool:
    """Atualiza last_seen_at e o prazo de ociosidade no máximo a cada 5 min. True se mudou."""
    if agora - sessao.last_seen_at < RENOVAR_A_CADA:
        return False
    ociosa, _ = _prazos(sessao.persistent)
    sessao.last_seen_at = agora
    sessao.idle_expires_at = min(agora + ociosa, sessao.absolute_expires_at)
    return True


def revogar_sessao(db: Session, token: str | None, *, agora: datetime) -> None:
    if not token:
        return
    sessao = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    if sessao is not None and sessao.revoked_at is None:
        sessao.revoked_at = agora


def revogar_todas_do_usuario(db: Session, user_id: int, *, agora: datetime) -> int:
    sessoes = db.scalars(select(UserSession).where(UserSession.user_id == user_id,
                                                   UserSession.revoked_at.is_(None))).all()
    for sessao in sessoes:
        sessao.revoked_at = agora
    return len(sessoes)


def apagar_sessoes_encerradas(db: Session, *, agora: datetime) -> int:
    """Diário (limpar-demos): sessões que terminaram há mais de GUARDAR_ENCERRADAS. O fim é o que veio
    primeiro: saída, prazo sem uso ou teto. Sessão aberta nunca sai. Os registros de acesso (6 meses)
    não dependem desta linha e continuam."""
    fim = func.least(UserSession.revoked_at, UserSession.idle_expires_at, UserSession.absolute_expires_at)
    return db.execute(delete(UserSession).where(fim < agora - GUARDAR_ENCERRADAS)).rowcount or 0


# --- tentativas e bloqueio -------------------------------------------------------------------


def registrar_tentativa(db: Session, email: str, ip: str, *, sucesso: bool, agora: datetime) -> None:
    db.add(LoginAttempt(email_hash=hash_email(email), ip=ip, success=sucesso, created_at=agora))
    db.flush()


def limpar_tentativas(db: Session, *, agora: datetime) -> None:
    """Apaga tentativas com mais de 24 h, no máximo 1000 por vez (roda a cada login)."""
    antigas = (select(LoginAttempt.id).where(LoginAttempt.created_at < agora - GUARDAR_TENTATIVAS)
               .limit(APAGAR_POR_VEZ).scalar_subquery())
    db.execute(delete(LoginAttempt).where(LoginAttempt.id.in_(antigas)))


def _bloqueio(falhas: list[datetime], limite: int, agora: datetime) -> int | None:
    if len(falhas) < limite:
        return None
    restante = (max(falhas) + JANELA_BLOQUEIO - agora).total_seconds()
    return int(restante) + 1 if restante > 0 else None


def conferir_bloqueio(db: Session, email: str, ip: str, *, agora: datetime) -> int | None:
    """Segundos até liberar (para o Retry-After), ou None se não está bloqueado."""
    inicio = agora - JANELA_BLOQUEIO
    email_h = hash_email(email)
    ultimo_sucesso = db.scalar(select(func.max(LoginAttempt.created_at)).where(
        LoginAttempt.email_hash == email_h, LoginAttempt.success.is_(True)))
    desde = max(inicio, ultimo_sucesso) if ultimo_sucesso is not None else inicio
    falhas_email = list(db.scalars(select(LoginAttempt.created_at).where(
        LoginAttempt.email_hash == email_h, LoginAttempt.success.is_(False), LoginAttempt.created_at > desde)))
    falhas_ip = list(db.scalars(select(LoginAttempt.created_at).where(
        LoginAttempt.ip == ip, LoginAttempt.success.is_(False), LoginAttempt.created_at > inicio)))
    tempos = [t for t in (_bloqueio(falhas_email, LIMITE_POR_EMAIL, agora),
                          _bloqueio(falhas_ip, LIMITE_POR_IP, agora)) if t is not None]
    return max(tempos) if tempos else None


# --- espaços -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Espaco:
    id: int
    nome: str
    papel: str
    plan_state: str


def membros_do_usuario(db: Session, user_id: int) -> list[Espaco]:
    linhas = db.execute(
        select(Workspace.id, Workspace.name, WorkspaceMember.role, Workspace.plan_state)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user_id)
        .order_by(Workspace.name, Workspace.id)
    ).all()
    return [Espaco(id=i, nome=n, papel=p, plan_state=s) for i, n, p, s in linhas]


def espaco_do_membro(db: Session, user_id: int, workspace_id: int) -> Espaco | None:
    linha = db.execute(
        select(Workspace.id, Workspace.name, WorkspaceMember.role, Workspace.plan_state)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user_id, Workspace.id == workspace_id)
    ).one_or_none()
    return None if linha is None else Espaco(*linha)


def escolher_workspace(db: Session, sessao: UserSession, workspace_id: int) -> Espaco:
    espaco = espaco_do_membro(db, sessao.user_id, workspace_id)
    if espaco is None:
        raise EspacoNaoEncontrado()
    sessao.workspace_id = espaco.id
    return espaco


def permissoes_do(espaco: Espaco) -> dict[str, bool]:
    return matriz_permissoes(espaco.papel, espaco.plan_state)


# --- login ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Login:
    token: str
    user_id: int
    espacos: list[Espaco]
    espaco_atual_id: int | None


def entrar(db: Session, email: str, senha: str, ip: str, *, manter_conectado: bool, agora: datetime) -> Login:
    """Confere a credencial e abre a sessão. Erros: Bloqueado, CredenciaisInvalidas.

    Usuário inexistente, senha errada, usuário inativo e usuário sem espaço gastam o mesmo
    tempo (sempre há uma verificação Argon2) e dão o mesmo erro. Com um espaço só, a sessão
    já nasce com ele escolhido.
    """
    limpar_tentativas(db, agora=agora)
    segundos = conferir_bloqueio(db, email, ip, agora=agora)
    if segundos is not None:
        raise Bloqueado(segundos)

    usuario = db.scalar(select(User).where(func.lower(User.email) == normalizar_email(email)))
    senha_ok = senhas.conferir(usuario.password_hash, senha) if usuario else senhas.conferir_sem_usuario(senha)
    espacos = membros_do_usuario(db, usuario.id) if usuario and senha_ok else []
    if usuario is None or not senha_ok or not usuario.is_active or not espacos:
        registrar_tentativa(db, email, ip, sucesso=False, agora=agora)
        raise CredenciaisInvalidas()

    registrar_tentativa(db, email, ip, sucesso=True, agora=agora)
    if senhas.precisa_regravar(usuario.password_hash):
        usuario.password_hash = senhas.gerar_hash(senha)
    usuario.last_login_at = agora
    atual = espacos[0].id if len(espacos) == 1 else None
    token, _ = criar_sessao(db, usuario.id, persistente=manter_conectado, workspace_id=atual, agora=agora)
    return Login(token=token, user_id=usuario.id, espacos=espacos, espaco_atual_id=atual)
