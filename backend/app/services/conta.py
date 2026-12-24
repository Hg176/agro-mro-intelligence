"""Tela Minha conta: nome, senha, sessões, troca de e-mail e exclusão da conta.

Regras (Hugo, 17/12/2026, escopo "completo"; exclusão aprovada em 12/12/2026):
- Nome: de 2 a 120 caracteres (a mesma regra do cadastro).
- Trocar a senha pede a senha atual. Senha atual errada conta como tentativa de login errada (o
  mesmo bloqueio de 5 por e-mail / 30 por IP em 15 min). Senha trocada: as OUTRAS sessões são
  encerradas (a desta tela continua) e o aviso "senha alterada" vai para a fila de e-mail.
- Trocar o e-mail pede a senha atual e um clique no link enviado ao e-mail NOVO (24 h, uso único;
  pedir de novo invalida o anterior; no máximo 3 pedidos por hora). Até o clique, o e-mail antigo
  continua valendo. E-mail novo já usado por outra conta: a resposta é a mesma, mas nenhum link é
  enviado (não revela quem tem conta). Confirmado: o e-mail antigo recebe o aviso "e-mail alterado"
  e o Google ligado (o do e-mail antigo) é desligado.
- Excluir a conta pede a senha atual e a palavra EXCLUIR. Na hora: conta bloqueada
  (``is_active = false``), todas as sessões encerradas, e-mail "sua conta será apagada". Depois de
  15 dias, ``apagar_contas_excluidas`` (rodado pelo ``python -m app.cli limpar-demos``, 1 vez por
  dia) apaga os espaços de que a pessoa é dona, com tudo dentro, tira a pessoa dos outros espaços e
  apaga a conta. Fica só o registro mínimo em ``account_deletions`` (sha256 do e-mail, termos,
  datas) por 5 anos, e as faturas pagas ou estornadas em ``payment_records`` (sem nome nem e-mail),
  também por 5 anos. Cópias de segurança somem em até 45 dias (retenção do backup).
- Dona de um espaço em que há outras pessoas: a exclusão pela tela é recusada (apagaria o trabalho
  dos outros). Vai pelo suporte. Assinatura é por CPF e cada pessoa tem o próprio espaço, então
  isso só acontece no espaço interno da equipe.

Nenhuma função faz commit (quem chama decide), menos ``apagar_contas_excluidas``, que abre uma
transação por conta. Nenhuma registra e-mail em claro, senha ou token.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core import senhas
from app.correio import fila
from app.models import (
    AccountDeletion,
    EmailChangeRequest,
    User,
    UserSession,
    Workspace,
    WorkspaceMember,
)
from app.services import autenticacao as auth
from app.services import demonstracao

LOG = logging.getLogger("agro_mro.conta")

PRAZO_EXCLUSAO = timedelta(days=15)
VALIDADE_TROCA_EMAIL = timedelta(hours=24)
LIMITE_TROCA_EMAIL = 3  # pedidos por hora por pessoa
PALAVRA_EXCLUIR = "EXCLUIR"
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class DadosInvalidos(ValueError):
    def __init__(self, codigo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem


class ContaDaEquipe(Exception):
    """Quem abre o painel da equipe não troca o e-mail pela tela: o link de acesso do painel vai para
    esse e-mail, e a senha sozinha não pode mudar para onde ele vai."""


class SenhaAtualIncorreta(Exception):
    """A senha atual não confere (a tentativa já foi registrada para o bloqueio)."""


class MuitosPedidos(Exception):
    def __init__(self, segundos: int) -> None:
        super().__init__("muitos pedidos")
        self.segundos = max(1, segundos)


class SessaoNaoEncontrada(Exception):
    """Sessão de outra pessoa, já encerrada ou inexistente (a resposta é a mesma: 404)."""


class SessaoAtual(Exception):
    """Tentou encerrar a própria sessão por esta rota."""


class LinkInvalido(Exception):
    """Link vencido, usado, substituído ou inexistente (a resposta é a mesma)."""


class EspacoCompartilhado(Exception):
    """A pessoa é dona de um espaço em que há outras pessoas: exclusão só pelo suporte."""


class AssinaturaAberta(Exception):
    """Há uma assinatura no Asaas que não foi cancelada: cancelar antes (senão o Asaas segue cobrando)."""


# --- leitura -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Aparelho:
    sessao_id: int
    rotulo: str | None  # None = "Aparelho não identificado"
    atual: bool
    entrou_em: datetime
    ultimo_uso_em: datetime


@dataclass(frozen=True)
class DadosConta:
    nome: str
    email: str
    google_ligado: bool
    outras_sessoes: int
    email_pendente: str | None
    email_pendente_expira_em: datetime | None
    espacos_com_outras_pessoas: int
    aparelhos: list[Aparelho]


def _sessoes_ativas(user_id: int, agora: datetime):  # noqa: ANN202 (condição do SQLAlchemy)
    return (UserSession.user_id == user_id, UserSession.revoked_at.is_(None),
            UserSession.idle_expires_at > agora, UserSession.absolute_expires_at > agora)


def ler(db: Session, user_id: int, sessao_id: int, *, agora: datetime) -> DadosConta:
    usuario = db.get(User, user_id)
    assert usuario is not None
    sessoes = db.scalars(select(UserSession).where(*_sessoes_ativas(user_id, agora))
                         .order_by(UserSession.last_seen_at.desc(), UserSession.id.desc())).all()
    # Este aparelho primeiro; depois do uso mais recente para o mais antigo.
    aparelhos = sorted(
        (Aparelho(sessao_id=s.id, rotulo=s.device_label, atual=s.id == sessao_id, entrou_em=s.created_at,
                  ultimo_uso_em=s.last_seen_at) for s in sessoes),
        key=lambda a: not a.atual)
    outras = sum(1 for a in aparelhos if not a.atual)
    pendente = db.scalar(select(EmailChangeRequest).where(
        EmailChangeRequest.user_id == user_id, EmailChangeRequest.used_at.is_(None),
        EmailChangeRequest.expires_at > agora).order_by(EmailChangeRequest.created_at.desc()).limit(1))
    return DadosConta(
        nome=usuario.name, email=usuario.email, google_ligado=usuario.google_sub is not None,
        outras_sessoes=outras,
        email_pendente=pendente.new_email if pendente else None,
        email_pendente_expira_em=pendente.expires_at if pendente else None,
        espacos_com_outras_pessoas=len(_espacos_compartilhados(db, user_id)),
        aparelhos=aparelhos,
    )


# --- nome, espaço, sessões -------------------------------------------------------------------------


def _nome(valor: str, codigo: str, mensagem: str) -> str:
    valor = " ".join(valor.split())
    if not 2 <= len(valor) <= 120:
        raise DadosInvalidos(codigo, mensagem)
    return valor


def alterar_nome(db: Session, user_id: int, nome: str) -> str:
    nome = _nome(nome, "nome_invalido", "Escreva seu nome, com de 2 a 120 letras.")
    db.execute(update(User).where(User.id == user_id).values(name=nome))
    return nome


def encerrar_outras_sessoes(db: Session, user_id: int, sessao_id: int, *, agora: datetime) -> int:
    resultado = db.execute(update(UserSession).where(
        UserSession.user_id == user_id, UserSession.id != sessao_id, UserSession.revoked_at.is_(None),
    ).values(revoked_at=agora))
    return resultado.rowcount or 0


def encerrar_sessao(db: Session, user_id: int, sessao_id_atual: int, alvo: int, *, agora: datetime) -> None:
    """Sai de UM outro aparelho. Erros: SessaoNaoEncontrada (de outra pessoa, já encerrada ou
    inexistente: a mesma resposta), SessaoAtual (esta: use "Sair")."""
    if alvo == sessao_id_atual:
        raise SessaoAtual()
    resultado = db.execute(update(UserSession).where(
        UserSession.id == alvo, *_sessoes_ativas(user_id, agora)).values(revoked_at=agora))
    if not resultado.rowcount:
        raise SessaoNaoEncontrada()


# --- senha atual ----------------------------------------------------------------------------------


def _conferir_senha_atual(db: Session, usuario: User, senha: str, ip: str, *, agora: datetime) -> None:
    """Bloqueio e registro iguais aos do login. Erros: auth.Bloqueado, SenhaAtualIncorreta."""
    segundos = auth.conferir_bloqueio(db, usuario.email, ip, agora=agora)
    if segundos is not None:
        raise auth.Bloqueado(segundos)
    if not senhas.conferir(usuario.password_hash, senha):
        auth.registrar_tentativa(db, usuario.email, ip, sucesso=False, agora=agora)
        raise SenhaAtualIncorreta()


def trocar_senha(db: Session, user_id: int, sessao_id: int, senha_atual: str, senha_nova: str, ip: str, *,
                 agora: datetime) -> int:
    """Devolve quantas outras sessões foram encerradas. Erros: senhas.SenhaInvalida, auth.Bloqueado,
    SenhaAtualIncorreta. A tentativa errada precisa de commit mesmo com o erro (quem chama faz)."""
    senhas.validar(senha_nova)
    usuario = db.scalar(select(User).where(User.id == user_id).with_for_update())
    assert usuario is not None
    _conferir_senha_atual(db, usuario, senha_atual, ip, agora=agora)
    usuario.password_hash = senhas.gerar_hash(senha_nova)
    encerradas = encerrar_outras_sessoes(db, user_id, sessao_id, agora=agora)
    fila.enfileirar(db, tipo="senha_alterada", para=usuario.email, user_id=usuario.id, agora=agora,
                    dados={"nome": usuario.name, "quando": agora.isoformat()},
                    chave=f"senha_alterada:conta:{usuario.id}:{agora.isoformat()}")
    return encerradas


# --- troca de e-mail ------------------------------------------------------------------------------


def mascarar_email(email: str) -> str:
    """"hugo.santos@exemplo.com" → "hu•••@exemplo.com" (para o aviso ao e-mail antigo)."""
    local, _, dominio = email.partition("@")
    return f"{local[:2]}•••@{dominio}"


def pedir_troca_email(db: Session, user_id: int, email_novo: str, senha_atual: str, ip: str, *,
                      agora: datetime) -> bool:
    """Devolve se enfileirou o link (só para log e teste; a rota responde igual).
    Erros: DadosInvalidos, ContaDaEquipe, auth.Bloqueado, SenhaAtualIncorreta, MuitosPedidos."""
    email_novo = email_novo.strip()
    if len(email_novo) > 254 or not _EMAIL.fullmatch(email_novo):
        raise DadosInvalidos("email_invalido", "Confira o e-mail: falta o @ ou o domínio (ex.: voce@empresa.com).")
    usuario = db.scalar(select(User).where(User.id == user_id).with_for_update())
    assert usuario is not None
    if auth.normalizar_email(email_novo) == auth.normalizar_email(usuario.email):
        raise DadosInvalidos("email_igual", "Este já é o seu e-mail de acesso.")
    if usuario.is_staff:
        raise ContaDaEquipe()
    _conferir_senha_atual(db, usuario, senha_atual, ip, agora=agora)

    hora = db.execute(select(func.count(), func.min(EmailChangeRequest.created_at)).where(
        EmailChangeRequest.user_id == user_id, EmailChangeRequest.created_at > agora - timedelta(hours=1))).one()
    if hora[0] >= LIMITE_TROCA_EMAIL:
        raise MuitosPedidos(int((hora[1] + timedelta(hours=1) - agora).total_seconds()) + 1)

    db.execute(update(EmailChangeRequest).where(EmailChangeRequest.user_id == user_id,
                                                EmailChangeRequest.used_at.is_(None)).values(used_at=agora))
    em_uso = db.scalar(select(func.count()).select_from(User).where(
        func.lower(User.email) == auth.normalizar_email(email_novo))) or 0
    token = auth.novo_token()
    pedido = EmailChangeRequest(token_hash=auth.hash_token(token), user_id=user_id, new_email=email_novo,
                                created_at=agora, expires_at=agora + VALIDADE_TROCA_EMAIL)
    db.add(pedido)
    db.flush()
    if em_uso:  # a tela mostra "aguardando confirmação" igual; o link nunca chega (e não valeria)
        return False
    fila.enfileirar(db, tipo="confirmar_email", para=email_novo, user_id=user_id, agora=agora,
                    dados={"nome": usuario.name, "token": token,
                           "horas": int(VALIDADE_TROCA_EMAIL.total_seconds() // 3600)},
                    chave=f"confirmar_email:{pedido.id}", expira_em=pedido.expires_at)
    return True


def cancelar_troca_email(db: Session, user_id: int, *, agora: datetime) -> None:
    db.execute(update(EmailChangeRequest).where(EmailChangeRequest.user_id == user_id,
                                                EmailChangeRequest.used_at.is_(None)).values(used_at=agora))


def confirmar_troca_email(db: Session, token: str, *, agora: datetime) -> int:
    """Troca o e-mail. Devolve o user_id. Erro: LinkInvalido (vencido, usado, conta bloqueada ou
    e-mail tomado por outra conta enquanto o link esperava)."""
    if not token or len(token) > 200:
        raise LinkInvalido()
    linha = db.execute(
        select(EmailChangeRequest, User).join(User, User.id == EmailChangeRequest.user_id)
        .where(EmailChangeRequest.token_hash == auth.hash_token(token))
        .with_for_update(of=[EmailChangeRequest, User])
    ).one_or_none()
    if linha is None:
        raise LinkInvalido()
    pedido, usuario = linha
    # Virou da equipe com um pedido de troca em aberto: o pedido não vale mais (ContaDaEquipe).
    if pedido.used_at is not None or pedido.expires_at <= agora or not usuario.is_active or usuario.is_staff:
        raise LinkInvalido()
    em_uso = db.scalar(select(func.count()).select_from(User).where(
        func.lower(User.email) == auth.normalizar_email(pedido.new_email), User.id != usuario.id)) or 0
    if em_uso:
        raise LinkInvalido()
    antigo = usuario.email
    usuario.email = pedido.new_email
    # O Google ligado era o do e-mail antigo: desliga, senão ele continuaria entrando (achado do
    # Hugo em produção, 17/12/2026). O Google do e-mail novo liga sozinho no próximo "Entrar com Google".
    usuario.google_sub = None
    pedido.used_at = agora
    fila.enfileirar(db, tipo="email_alterado", para=antigo, user_id=usuario.id, agora=agora,
                    dados={"nome": usuario.name, "quando": agora.isoformat(),
                           "novo_mascarado": mascarar_email(pedido.new_email)},
                    chave=f"email_alterado:{pedido.id}")
    db.flush()
    return usuario.id


# --- exclusão -------------------------------------------------------------------------------------


def _espacos_do_dono(db: Session, user_id: int) -> list[int]:
    return list(db.scalars(select(WorkspaceMember.workspace_id).where(
        WorkspaceMember.user_id == user_id, WorkspaceMember.role == "dono")))


def _espacos_compartilhados(db: Session, user_id: int) -> list[int]:
    """Espaços de que a pessoa é dona e em que há mais alguém."""
    donos = _espacos_do_dono(db, user_id)
    if not donos:
        return []
    return list(db.scalars(select(WorkspaceMember.workspace_id).where(
        WorkspaceMember.workspace_id.in_(donos), WorkspaceMember.user_id != user_id).distinct()))


def data_de_apagar(pedido_em: datetime) -> datetime:
    return pedido_em + PRAZO_EXCLUSAO


def pedir_exclusao(db: Session, user_id: int, senha_atual: str, confirmacao: str, ip: str, *,
                   agora: datetime) -> datetime:
    """Bloqueia a conta na hora e devolve quando ela será apagada.
    Erros: DadosInvalidos, EspacoCompartilhado, AssinaturaAberta, auth.Bloqueado, SenhaAtualIncorreta."""
    if confirmacao.strip() != PALAVRA_EXCLUIR:
        raise DadosInvalidos("confirmacao_invalida", f"Para confirmar, escreva {PALAVRA_EXCLUIR}.")
    usuario = db.scalar(select(User).where(User.id == user_id).with_for_update())
    assert usuario is not None
    _conferir_senha_atual(db, usuario, senha_atual, ip, agora=agora)
    if _espacos_compartilhados(db, user_id):
        raise EspacoCompartilhado()
    from app.services.cobranca import tem_assinatura_aberta

    if tem_assinatura_aberta(db, _espacos_do_dono(db, user_id)):
        raise AssinaturaAberta()
    usuario.is_active = False
    usuario.deletion_requested_at = agora
    cancelar_troca_email(db, user_id, agora=agora)
    auth.revogar_todas_do_usuario(db, user_id, agora=agora)
    apagar_em = data_de_apagar(agora)
    fila.enfileirar(db, tipo="exclusao_pedida", para=usuario.email, user_id=usuario.id, agora=agora,
                    dados={"nome": usuario.name, "apagar_em": apagar_em.isoformat()},
                    chave=f"exclusao_pedida:{usuario.id}:{agora.isoformat()}")
    return apagar_em


def cancelar_exclusao(db: Session, user_id: int) -> bool:
    """Pelo suporte (comando ``cancelar-exclusao``): desbloqueia antes dos 15 dias."""
    usuario = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if usuario is None or usuario.deletion_requested_at is None:
        return False
    usuario.deletion_requested_at = None
    usuario.is_active = True
    return True


@dataclass
class ResultadoExclusao:
    contas: int = 0
    espacos: list[int] = field(default_factory=list)
    falhas: int = 0


def apagar_contas_excluidas(novo_db, upload_dir: Path, *, agora: datetime,  # noqa: ANN001
                            fotos_r2=None) -> ResultadoExclusao:  # noqa: ANN001
    """Apaga as contas com exclusão pedida há 15 dias ou mais. Cada conta na sua transação; uma
    falha em uma não para as outras. Arquivos (disco e R2) saem depois do commit."""
    resultado = ResultadoExclusao()
    with novo_db() as db:
        ids = list(db.scalars(select(User.id).where(
            User.deletion_requested_at.is_not(None), User.deletion_requested_at <= agora - PRAZO_EXCLUSAO)
            .order_by(User.id)))
    for uid in ids:
        try:
            with novo_db() as db:
                usuario = db.scalar(select(User).where(User.id == uid, User.deletion_requested_at.is_not(None))
                                    .with_for_update())
                if usuario is None:
                    continue
                db.add(AccountDeletion(email_hash=auth.hash_email(usuario.email),
                                       terms_version=usuario.terms_version,
                                       terms_accepted_at=usuario.terms_accepted_at,
                                       requested_at=usuario.deletion_requested_at, deleted_at=agora))
                fila.enfileirar(db, tipo="conta_apagada", para=usuario.email, user_id=None, agora=agora,
                                dados={"nome": usuario.name}, chave=f"conta_apagada:{uid}",
                                expira_em=agora + timedelta(days=3))
                apagados = []
                for wid in _espacos_do_dono(db, uid):
                    ws = db.scalar(select(Workspace).where(Workspace.id == wid).with_for_update())
                    if ws is not None:
                        demonstracao.apagar_espaco(db, upload_dir, ws, agora=agora, avisar=False)
                        apagados.append(wid)
                db.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id == uid))
                db.execute(delete(User).where(User.id == uid))  # sessões e tokens vão em cascata
                db.commit()
            for wid in apagados:
                demonstracao.apagar_arquivos(upload_dir, wid)
                if fotos_r2 is not None:
                    try:
                        fotos_r2.apagar_espaco(wid)
                    except Exception:  # o banco já foi; o que sobrar no bucket a limpeza de órfãos tira
                        LOG.warning("exclusao: fotos no R2 não apagadas", extra={"workspace_id": wid})
            resultado.contas += 1
            resultado.espacos.extend(apagados)
            LOG.info("conta excluída", extra={"user_id": uid})
        except Exception:
            resultado.falhas += 1
            LOG.exception("exclusao: falha ao apagar conta", extra={"user_id": uid})
    return resultado
