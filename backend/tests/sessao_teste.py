"""Helpers de teste para usuários, espaços e sessões.

Senhas geradas aqui (secrets), nunca fixas no código. E-mails sempre @exemplo.test.
``cliente_logado`` devolve um TestClient já com o cookie da sessão e o cabeçalho de CSRF: é o
que substitui o antigo X-Workspace-Id nos testes.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core import senhas
from app.models import User, Workspace, WorkspaceMember
from app.services.autenticacao import agora_utc, criar_sessao

COOKIE = "agro_sessao"
CABECALHO_CSRF = {"X-Requested-With": "agro-mro"}


def senha_nova() -> str:
    return secrets.token_urlsafe(18)


def email_novo(prefixo: str = "pessoa") -> str:
    return f"{prefixo}-{secrets.token_hex(4)}@exemplo.test"


@dataclass
class Pessoa:
    user_id: int
    email: str
    senha: str


def criar_espaco(db: Session, nome: str = "Espaço de teste", plano: str = "ativo") -> int:
    ws = Workspace(name=nome, plan_state=plano)
    db.add(ws)
    db.flush()
    return ws.id


def criar_pessoa(db: Session, *, nome: str = "Pessoa de teste", ativo: bool = True,
                 email: str | None = None) -> Pessoa:
    senha = senha_nova()
    email = email or email_novo()
    user = User(email=email, name=nome, password_hash=senhas.gerar_hash(senha), is_active=ativo)
    db.add(user)
    db.flush()
    return Pessoa(user.id, email, senha)


def vincular(db: Session, workspace_id: int, user_id: int, papel: str = "dono") -> None:
    db.add(WorkspaceMember(workspace_id=workspace_id, user_id=user_id, role=papel))
    db.flush()


@dataclass
class Acesso:
    workspace_id: int
    pessoa: Pessoa
    cliente: TestClient
    token: str


def cliente_logado(app: FastAPI, engine: Engine, *, workspace_id: int | None = None, papel: str = "dono",
                   plano: str = "ativo", nome_espaco: str = "Espaço de teste") -> Acesso:
    """Cria (se preciso) o espaço, uma pessoa membro e uma sessão com o espaço escolhido."""
    with Session(engine) as db:
        ws = workspace_id if workspace_id is not None else criar_espaco(db, nome_espaco, plano)
        pessoa = criar_pessoa(db)
        vincular(db, ws, pessoa.user_id, papel)
        token, _ = criar_sessao(db, pessoa.user_id, persistente=False, workspace_id=ws, agora=agora_utc())
        db.commit()
    cliente = TestClient(app)
    cliente.cookies.set(COOKIE, token, path="/api")
    cliente.headers.update(CABECALHO_CSRF)
    return Acesso(ws, pessoa, cliente, token)
