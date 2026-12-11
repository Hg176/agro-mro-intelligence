"""Cadastro aberto com espaço de demonstração (Hugo aprovou em 10/12/2026, "caminho B").

Quem cria conta (e-mail e senha, ou Google) ganha um espaço próprio em demonstração, como dono.
A demonstração não tem prazo de uso e aceita até 10 linhas no MD (regra do Sander; veja
importacao_carga). O espaço é apagado depois de 180 dias sem acesso (services/demonstracao.py).

Cadastro por e-mail:
- Pedido: nome, e-mail, senha e a versão dos termos aceita (precisa ser a publicada,
  TERMOS_VERSAO). A resposta é SEMPRE a mesma, exista conta com o e-mail ou não (não revela quem
  tem conta). Sem conta: guarda o pedido (hash Argon2id da senha, nunca a senha) e enfileira o
  link de confirmação (24 h, uso único, sha256 no banco). Com conta: enfileira o aviso "você já tem
  conta" (com o caminho para entrar ou redefinir a senha), sem link de cadastro.
- Limites, em 1 hora: 5 pedidos por IP (429 com Retry-After) e 3 por e-mail (os seguintes são
  aceitos e ignorados, em silêncio).
- Confirmação: cria a pessoa, o espaço "Demonstração de <primeiro nome>" e o vínculo de dono, e
  abre a sessão já no espaço. Outros pedidos pendentes do mesmo e-mail deixam de valer.

Nenhuma função faz commit. Nenhuma registra e-mail em claro, senha ou token.
"""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import senhas
from app.correio import fila
from app.models import SignupRequest, User, Workspace, WorkspaceMember
from app.services import autenticacao as auth

VALIDADE = timedelta(hours=24)
JANELA = timedelta(hours=1)
LIMITE_POR_IP = 5
LIMITE_POR_EMAIL = 3
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")


class MuitosPedidos(Exception):
    def __init__(self, segundos: int) -> None:
        super().__init__("muitos pedidos")
        self.segundos = max(1, segundos)


class DadosInvalidos(Exception):
    def __init__(self, codigo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem


class LinkInvalido(Exception):
    """Token inexistente, vencido ou já usado (sempre o mesmo erro)."""


class ContaJaExiste(Exception):
    """Enquanto o link esperava, alguém criou conta com o mesmo e-mail."""


def validar_nome(nome: str) -> str:
    nome = " ".join(nome.split())
    if not 2 <= len(nome) <= 120:
        raise DadosInvalidos("nome_invalido", "Informe seu nome (de 2 a 120 caracteres).")
    return nome


def validar_email(email: str) -> str:
    email = email.strip()
    if len(email) > 254 or not _EMAIL.fullmatch(email):
        raise DadosInvalidos("email_invalido", "Confira o e-mail.")
    return email


def conferir_termos(versao_aceita: str | None, versao_publicada: str | None) -> str:
    if versao_publicada is None or versao_aceita != versao_publicada:
        raise DadosInvalidos("termos_desatualizados",
                             "Os termos mudaram. Recarregue a página, leia e aceite de novo.")
    return versao_publicada


def nome_do_espaco(nome: str) -> str:
    return f"Demonstração de {nome.split()[0]}"[:120]


def criar_conta_demo(db: Session, *, nome: str, email: str, password_hash: str, termos: str,
                     agora: datetime, google_sub: str | None = None) -> tuple[User, Workspace]:
    """A pessoa, o espaço de demonstração e o vínculo de dono. Não abre sessão."""
    usuario = User(email=email, name=nome, password_hash=password_hash, is_active=True, google_sub=google_sub,
                   terms_version=termos, terms_accepted_at=agora)
    espaco = Workspace(name=nome_do_espaco(nome), plan_state="demonstracao", last_access_at=agora)
    db.add_all([usuario, espaco])
    db.flush()
    db.add(WorkspaceMember(workspace_id=espaco.id, user_id=usuario.id, role="dono"))
    db.flush()
    return usuario, espaco


def senha_inutilizavel() -> str:
    """Conta criada pelo Google: hash de uma senha aleatória que ninguém conhece. Quem quiser
    entrar também com senha usa "Esqueci a senha"."""
    return senhas.gerar_hash(secrets.token_urlsafe(32))


def pedir(db: Session, *, nome: str, email: str, senha: str, termos: str | None, termos_publicados: str | None,
          ip: str, agora: datetime) -> bool:
    """Devolve se enfileirou o link de confirmação (só para log e teste; a rota responde igual)."""
    nome = validar_nome(nome)
    email = validar_email(email)
    senhas.validar(senha)
    versao = conferir_termos(termos, termos_publicados)

    inicio = agora - JANELA
    do_ip = list(db.scalars(select(SignupRequest.created_at).where(
        SignupRequest.ip == ip, SignupRequest.created_at > inicio)))
    if len(do_ip) >= LIMITE_POR_IP:
        raise MuitosPedidos(int((min(do_ip) + JANELA - agora).total_seconds()) + 1)

    email_h = auth.hash_email(email)
    pedido = SignupRequest(email_hash=email_h, terms_version=versao, ip=ip, created_at=agora,
                           expires_at=agora + VALIDADE)
    db.add(pedido)
    db.flush()
    do_email = db.scalar(select(func.count()).select_from(SignupRequest).where(
        SignupRequest.email_hash == email_h, SignupRequest.created_at > inicio))
    if do_email > LIMITE_POR_EMAIL:
        return False

    existente = db.scalar(select(User).where(func.lower(User.email) == auth.normalizar_email(email)))
    if existente is not None:
        if existente.is_active:
            fila.enfileirar(db, tipo="conta_existente", para=existente.email, user_id=existente.id, agora=agora,
                            dados={"nome": existente.name}, chave=f"conta_existente:{pedido.id}",
                            expira_em=agora + timedelta(days=1))
        return False

    token = auth.novo_token()
    pedido.token_hash = auth.hash_token(token)
    pedido.email, pedido.name, pedido.password_hash = email, nome, senhas.gerar_hash(senha)
    db.flush()
    fila.enfileirar(db, tipo="confirmar_cadastro", para=email, user_id=None, agora=agora,
                    dados={"nome": nome, "token": token, "horas": int(VALIDADE.total_seconds() // 3600)},
                    chave=f"confirmar_cadastro:{pedido.id}", expira_em=pedido.expires_at)
    return True


def _pedido_valido(db: Session, token: str, *, agora: datetime, travar: bool) -> SignupRequest:
    if not token or len(token) > 200:
        raise LinkInvalido()
    consulta = select(SignupRequest).where(SignupRequest.token_hash == auth.hash_token(token))
    if travar:
        consulta = consulta.with_for_update()
    pedido = db.scalar(consulta)
    if pedido is None or pedido.used_at is not None or pedido.expires_at <= agora or pedido.email is None:
        raise LinkInvalido()
    return pedido


def conferir(db: Session, token: str, *, agora: datetime) -> None:
    _pedido_valido(db, token, agora=agora, travar=False)


def confirmar(db: Session, token: str, *, agora: datetime) -> auth.Login:
    """Cria a conta e o espaço de demonstração e abre a sessão (não persistente) no espaço."""
    pedido = _pedido_valido(db, token, agora=agora, travar=True)
    assert pedido.email is not None and pedido.name is not None and pedido.password_hash is not None
    # Este e outros links do mesmo e-mail deixam de valer; o conteúdo do pedido é apagado.
    db.execute(update(SignupRequest)
               .where(SignupRequest.email_hash == pedido.email_hash, SignupRequest.used_at.is_(None))
               .values(used_at=agora))
    email, nome, hash_senha, termos = pedido.email, pedido.name, pedido.password_hash, pedido.terms_version
    db.execute(update(SignupRequest).where(SignupRequest.email_hash == pedido.email_hash)
               .values(email=None, name=None, password_hash=None))
    if db.scalar(select(User.id).where(func.lower(User.email) == auth.normalizar_email(email))) is not None:
        raise ContaJaExiste()
    usuario, espaco = criar_conta_demo(db, nome=nome, email=email, password_hash=hash_senha, termos=termos,
                                       agora=agora)
    usuario.last_login_at = agora
    token_sessao, _ = auth.criar_sessao(db, usuario.id, persistente=False, workspace_id=espaco.id, agora=agora)
    espacos = auth.membros_do_usuario(db, usuario.id)
    return auth.Login(token=token_sessao, user_id=usuario.id, espacos=espacos, espaco_atual_id=espaco.id)
