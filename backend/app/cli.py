"""Comandos de operação de usuários (rodar a partir de backend/):

    python -m app.cli criar-usuario --email E --nome "Nome" (--espaco-novo "Nome" --plano P | --workspace-id N) \\
        --papel dono|analista|leitura --senha-stdin
    python -m app.cli adicionar-membro --email E --workspace-id N --papel dono|analista|leitura
    python -m app.cli desativar-usuario --email E          (também revoga as sessões)
    python -m app.cli criar-espaco --nome "Nome" --plano demonstracao|ativo|somente_leitura
    python -m app.cli trocar-senha --email E --senha-stdin  (também encerra todas as sessões e
                                                              põe o aviso "senha alterada" na fila)
    python -m app.cli desligar-google --email E            (desfaz a ligação com a conta Google)
    python -m app.cli fila-email                            (quantos e-mails em cada estado)
    python -m app.cli limpar-demos                          (avisa e apaga demonstrações paradas há
                                                              180 dias; roda 1 vez por dia na VPS)

Não existe comando de remover membro: a assinatura é por CPF e cada espaço é da própria pessoa
(decisão do Hugo, 02/12/2026).

A senha vem SÓ do stdin (--senha-stdin): o getpass não funciona bem no Git Bash (mintty). No Git
Bash, sem a senha aparecer na tela nem ficar no histórico:

    read -rs SENHA; printf '%s' "$SENHA" | python -m app.cli criar-usuario ... --senha-stdin; unset SENHA

Usa DATABASE_URL (papel agro_app), como a API. Nunca imprime a senha nem o hash.
Veja docs/operacao/usuarios.md.
"""

from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from typing import TextIO

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import senhas
from app.core.permissoes import ESTADOS_PLANO, PAPEIS
from app.correio import fila
from app.models import User, Workspace, WorkspaceMember
from app.services.autenticacao import agora_utc, normalizar_email, revogar_todas_do_usuario


class ErroDoComando(Exception):
    """Erro para o operador (mensagem curta, sem senha)."""


def _ler_senha(entrada: TextIO) -> str:
    senha = entrada.read()
    # printf '%s' não põe quebra de linha; echo põe. Tira só a quebra final.
    if senha.endswith("\r\n"):
        senha = senha[:-2]
    elif senha.endswith("\n"):
        senha = senha[:-1]
    try:
        senhas.validar(senha)
    except senhas.SenhaInvalida as exc:
        raise ErroDoComando(str(exc)) from None
    return senha


def _usuario(db: Session, email: str) -> User:
    usuario = db.scalar(select(User).where(func.lower(User.email) == normalizar_email(email)))
    if usuario is None:
        raise ErroDoComando("Usuário não encontrado.")
    return usuario


def _workspace(db: Session, workspace_id: int) -> Workspace:
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise ErroDoComando(f"Espaço {workspace_id} não encontrado.")
    return ws


def _vincular(db: Session, ws: Workspace, usuario: User, papel: str) -> None:
    existe = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws.id,
                                                     WorkspaceMember.user_id == usuario.id))
    if existe is not None:
        raise ErroDoComando(f"O usuário já é membro do espaço {ws.id} (papel {existe.role}).")
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=usuario.id, role=papel))


def criar_usuario(db: Session, args: argparse.Namespace, entrada: TextIO) -> str:
    if not args.senha_stdin:
        raise ErroDoComando("Passe a senha pelo stdin com --senha-stdin (veja docs/operacao/usuarios.md).")
    senha = _ler_senha(entrada)
    email = args.email.strip()
    if "@" not in email or any(c.isspace() for c in email):
        raise ErroDoComando("E-mail inválido.")
    if db.scalar(select(User.id).where(func.lower(User.email) == normalizar_email(email))) is not None:
        raise ErroDoComando("Já existe um usuário com esse e-mail.")
    if args.espaco_novo:
        ws = Workspace(name=args.espaco_novo.strip(), plan_state=args.plano)
        db.add(ws)
        db.flush()
    else:
        ws = _workspace(db, args.workspace_id)
    usuario = User(email=email, name=args.nome.strip(), password_hash=senhas.gerar_hash(senha), is_active=True)
    db.add(usuario)
    db.flush()
    _vincular(db, ws, usuario, args.papel)
    return f"Usuário criado: id {usuario.id}, membro do espaço {ws.id} ({ws.name}) como {args.papel}."


def adicionar_membro(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    usuario = _usuario(db, args.email)
    ws = _workspace(db, args.workspace_id)
    _vincular(db, ws, usuario, args.papel)
    return f"Usuário {usuario.id} agora é membro do espaço {ws.id} ({ws.name}) como {args.papel}."


def criar_espaco(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    nome = args.nome.strip()
    if not nome or len(nome) > 120:
        raise ErroDoComando("O nome do espaço precisa ter de 1 a 120 caracteres.")
    ws = Workspace(name=nome, plan_state=args.plano)
    db.add(ws)
    db.flush()
    return f"Espaço criado: id {ws.id} ({ws.name}), plano {ws.plan_state}."


def trocar_senha(db: Session, args: argparse.Namespace, entrada: TextIO) -> str:
    if not args.senha_stdin:
        raise ErroDoComando("Passe a senha pelo stdin com --senha-stdin (veja docs/operacao/usuarios.md).")
    usuario = _usuario(db, args.email)
    senha = _ler_senha(entrada)
    usuario.password_hash = senhas.gerar_hash(senha)
    # Quem tinha a senha antiga não fica com sessão aberta (inclusive em outro aparelho).
    agora = agora_utc()
    revogadas = revogar_todas_do_usuario(db, usuario.id, agora=agora)
    # Aviso para a pessoa (se a fila estiver desligada, vence em 1 dia sem enviar).
    fila.enfileirar(db, tipo="senha_alterada", para=usuario.email, user_id=usuario.id, agora=agora,
                    dados={"nome": usuario.name, "quando": agora.isoformat()},
                    chave=f"senha_alterada:cli:{usuario.id}:{agora.isoformat()}", expira_em=agora + timedelta(days=1))
    return f"Senha trocada; {revogadas} sessões encerradas."


def desligar_google(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    usuario = _usuario(db, args.email)
    if usuario.google_sub is None:
        raise ErroDoComando("Este usuário não tem conta Google ligada.")
    usuario.google_sub = None
    revogadas = revogar_todas_do_usuario(db, usuario.id, agora=agora_utc())
    return f"Conta Google desligada do usuário {usuario.id}; {revogadas} sessão(ões) encerrada(s)."


def fila_email(db: Session, _args: argparse.Namespace, _entrada: TextIO) -> str:
    totais = fila.resumo(db)
    if not totais:
        return "Fila de e-mail vazia."
    ordem = ("pendente", "enviando", "enviado", "falhou", "expirado")
    return "Fila de e-mail: " + ", ".join(f"{estado} {totais.get(estado, 0)}" for estado in ordem)


def limpar_demos(db: Session, _args: argparse.Namespace, _entrada: TextIO) -> str:
    import os
    from pathlib import Path

    from app.services import demonstracao

    pasta = os.environ.get("UPLOAD_DIR", "").strip()
    if not pasta or not Path(pasta).is_dir():
        raise ErroDoComando("UPLOAD_DIR não está definido ou não é uma pasta.")
    motor = db.get_bind()
    db.rollback()
    r = demonstracao.limpar_demonstracoes(lambda: Session(motor), Path(pasta), agora=agora_utc())
    texto = (f"Demonstrações: {r.avisos} aviso(s) na fila, {len(r.apagados)} apagada(s), "
             f"{r.contas_apagadas} conta(s) apagada(s).")
    if r.falhas:
        raise ErroDoComando(f"{texto} {r.falhas} falha(s): veja o log.")
    return texto


def desativar_usuario(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    usuario = _usuario(db, args.email)
    usuario.is_active = False
    revogadas = revogar_todas_do_usuario(db, usuario.id, agora=agora_utc())
    return f"Usuário {usuario.id} desativado; {revogadas} sessão(ões) encerrada(s)."


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.cli", description="Usuários do Agro MRO Intelligence.")
    sub = p.add_subparsers(dest="comando", required=True)

    c = sub.add_parser("criar-usuario", help="cria um usuário e o vincula a um espaço")
    c.add_argument("--email", required=True)
    c.add_argument("--nome", required=True)
    destino = c.add_mutually_exclusive_group(required=True)
    destino.add_argument("--espaco-novo", metavar="NOME", help="cria um espaço novo com este nome")
    destino.add_argument("--workspace-id", type=int, help="espaço que já existe")
    c.add_argument("--plano", choices=ESTADOS_PLANO, help="estado do plano do espaço novo")
    c.add_argument("--papel", choices=PAPEIS, required=True)
    c.add_argument("--senha-stdin", action="store_true", help="lê a senha do stdin (obrigatório)")
    c.set_defaults(funcao=criar_usuario)

    m = sub.add_parser("adicionar-membro", help="vincula um usuário a outro espaço")
    m.add_argument("--email", required=True)
    m.add_argument("--workspace-id", type=int, required=True)
    m.add_argument("--papel", choices=PAPEIS, required=True)
    m.set_defaults(funcao=adicionar_membro)

    e = sub.add_parser("criar-espaco", help="cria um espaço (workspace) sem membros")
    e.add_argument("--nome", required=True)
    e.add_argument("--plano", choices=ESTADOS_PLANO, required=True, help="estado do plano (sem padrão)")
    e.set_defaults(funcao=criar_espaco)

    t = sub.add_parser("trocar-senha", help="troca a senha e encerra todas as sessões do usuário")
    t.add_argument("--email", required=True)
    t.add_argument("--senha-stdin", action="store_true", help="lê a senha nova do stdin (obrigatório)")
    t.set_defaults(funcao=trocar_senha)

    d = sub.add_parser("desativar-usuario", help="desativa o usuário e encerra as sessões")
    d.add_argument("--email", required=True)
    d.set_defaults(funcao=desativar_usuario)

    g = sub.add_parser("desligar-google", help="desfaz a ligação com a conta Google e encerra as sessões")
    g.add_argument("--email", required=True)
    g.set_defaults(funcao=desligar_google)

    f = sub.add_parser("fila-email", help="mostra quantos e-mails há em cada estado da fila")
    f.set_defaults(funcao=fila_email)

    lim = sub.add_parser("limpar-demos", help="avisa e apaga demonstrações sem acesso há 180 dias")
    lim.set_defaults(funcao=limpar_demos)
    return p


def main(argv: list[str] | None = None, *, entrada: TextIO | None = None, saida: TextIO | None = None,
         motor: Engine | None = None) -> int:
    # Git Bash (mintty) é UTF-8; sem isso o Python no Windows escreve em cp1252 num pipe.
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    parser = _parser()
    args = parser.parse_args(argv)
    saida = saida or sys.stdout
    if args.comando == "criar-usuario" and args.espaco_novo and not args.plano:
        parser.error("--espaco-novo exige --plano (demonstracao, ativo ou somente_leitura)")
    if args.comando == "criar-usuario" and args.workspace_id is not None and args.plano:
        parser.error("--plano só vale com --espaco-novo")
    if motor is None:
        from app.core.config import load_settings
        from app.db.base import make_engine

        motor = make_engine(load_settings())
    try:
        with Session(motor) as db:
            mensagem = args.funcao(db, args, entrada or sys.stdin)
            db.commit()
    except ErroDoComando as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    except IntegrityError:
        print("Erro: o banco recusou a gravação (dado repetido ou inválido). Nada foi gravado.", file=sys.stderr)
        return 1
    print(mensagem, file=saida)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
