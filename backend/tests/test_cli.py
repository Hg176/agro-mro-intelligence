"""python -m app.cli no banco de teste. Senhas geradas aqui; e-mails @exemplo.test."""

from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.cli import main
from app.core import senhas
from app.models import User, UserSession, Workspace, WorkspaceMember
from tests.sessao_teste import CABECALHO_CSRF, criar_espaco, email_novo, senha_nova

BACKEND = Path(__file__).resolve().parents[1]


def _rodar(motor: Engine, *argv: str, senha: str = "") -> tuple[int, str, str]:
    saida, erro = io.StringIO(), io.StringIO()
    antigo = sys.stderr
    sys.stderr = erro
    try:
        codigo = main(list(argv), entrada=io.StringIO(senha), saida=saida, motor=motor)
    finally:
        sys.stderr = antigo
    return codigo, saida.getvalue(), erro.getvalue()


def test_criar_usuario_com_espaco_novo_e_entrar(app_engine: Engine, client: TestClient) -> None:
    email, senha = email_novo(), senha_nova()
    codigo, out, err = _rodar(app_engine, "criar-usuario", "--email", email, "--nome", "Dona de Teste",
                              "--espaco-novo", "Usina Fictícia", "--plano", "demonstracao", "--papel", "dono",
                              "--senha-stdin", senha=senha + "\n")
    assert codigo == 0, err
    assert senha not in out + err and "$argon2" not in out + err
    with Session(app_engine) as db:
        user = db.scalar(select(User).where(User.email == email))
        assert user.is_active and senhas.conferir(user.password_hash, senha)
        ws = db.scalar(select(Workspace).where(Workspace.name == "Usina Fictícia"))
        assert ws.plan_state == "demonstracao"
        assert db.scalar(select(WorkspaceMember.role).where(WorkspaceMember.user_id == user.id)) == "dono"
    r = client.post("/api/v1/sessao", json={"email": email, "senha": senha}, headers=CABECALHO_CSRF)
    assert r.status_code == 200 and r.json()["espaco_atual_id"] == ws.id


def test_criar_usuario_em_espaco_existente_e_adicionar_membro(app_engine: Engine) -> None:
    with Session(app_engine) as db:
        a, b = criar_espaco(db, "A"), criar_espaco(db, "B")
        db.commit()
    email = email_novo()
    assert _rodar(app_engine, "criar-usuario", "--email", email, "--nome", "Ana", "--workspace-id", str(a),
                  "--papel", "analista", "--senha-stdin", senha=senha_nova())[0] == 0
    assert _rodar(app_engine, "adicionar-membro", "--email", email.upper(), "--workspace-id", str(b),
                  "--papel", "leitura")[0] == 0
    codigo, _, err = _rodar(app_engine, "adicionar-membro", "--email", email, "--workspace-id", str(b),
                            "--papel", "dono")
    assert codigo == 1 and "já é membro" in err
    with Session(app_engine) as db:
        papeis = dict(db.execute(select(WorkspaceMember.workspace_id, WorkspaceMember.role)).all())
    assert papeis == {a: "analista", b: "leitura"}


@pytest.mark.parametrize(("senha", "trecho"), [("curta", "8 a 128"), ("x" * 129, "8 a 128"), ("", "8 a 128")])
def test_senha_invalida_nao_grava_nada(app_engine: Engine, senha: str, trecho: str) -> None:
    codigo, out, err = _rodar(app_engine, "criar-usuario", "--email", email_novo(), "--nome", "X",
                              "--espaco-novo", "E", "--plano", "ativo", "--papel", "dono", "--senha-stdin",
                              senha=senha)
    assert codigo == 1 and trecho in err and (not senha or senha not in err)
    with Session(app_engine) as db:
        assert db.scalar(select(User.id)) is None and db.scalar(select(Workspace.id)) is None


def test_email_repetido_espaco_inexistente_e_sem_senha_stdin(app_engine: Engine) -> None:
    email = email_novo()
    base = ["criar-usuario", "--email", email, "--nome", "X", "--espaco-novo", "E", "--plano", "ativo",
            "--papel", "dono"]
    assert _rodar(app_engine, *base, "--senha-stdin", senha=senha_nova())[0] == 0
    assert "Já existe" in _rodar(app_engine, *base[:2], email.upper(), *base[3:], "--senha-stdin",
                                 senha=senha_nova())[2]
    assert "não encontrado" in _rodar(app_engine, "criar-usuario", "--email", email_novo(), "--nome", "X",
                                      "--workspace-id", "999999", "--papel", "dono", "--senha-stdin",
                                      senha=senha_nova())[2]
    codigo, _, err = _rodar(app_engine, "criar-usuario", "--email", email_novo(), "--nome", "X",
                            "--espaco-novo", "E", "--plano", "ativo", "--papel", "dono")
    assert codigo == 1 and "--senha-stdin" in err


def test_criar_espaco_sem_membros_e_depois_usar_no_criar_usuario(app_engine: Engine) -> None:
    codigo, out, err = _rodar(app_engine, "criar-espaco", "--nome", "  Espaço Fictício Dev ", "--plano", "ativo")
    assert codigo == 0, err
    with Session(app_engine) as db:
        ws = db.scalar(select(Workspace))
        assert (ws.name, ws.plan_state) == ("Espaço Fictício Dev", "ativo")
        assert db.scalar(select(WorkspaceMember.id)) is None
    assert out.strip() == f"Espaço criado: id {ws.id} (Espaço Fictício Dev), plano ativo."
    assert _rodar(app_engine, "criar-usuario", "--email", email_novo(), "--nome", "X", "--workspace-id",
                  str(ws.id), "--papel", "dono", "--senha-stdin", senha=senha_nova())[0] == 0


def test_criar_espaco_exige_plano_valido_e_nome(app_engine: Engine) -> None:
    with pytest.raises(SystemExit):
        _rodar(app_engine, "criar-espaco", "--nome", "Sem plano")
    with pytest.raises(SystemExit):
        _rodar(app_engine, "criar-espaco", "--nome", "X", "--plano", "bloqueado")
    codigo, _, err = _rodar(app_engine, "criar-espaco", "--nome", "   ", "--plano", "ativo")
    assert codigo == 1 and "1 a 120" in err
    with Session(app_engine) as db:
        assert db.scalar(select(Workspace.id)) is None


def test_trocar_senha_derruba_as_sessoes_e_so_a_nova_entra(app_engine: Engine, client: TestClient) -> None:
    email, antiga, nova = email_novo(), senha_nova(), senha_nova()
    _rodar(app_engine, "criar-usuario", "--email", email, "--nome", "X", "--espaco-novo", "E", "--plano",
           "ativo", "--papel", "dono", "--senha-stdin", senha=antiga)
    outro = TestClient(client.app)
    for c in (client, outro):  # duas sessões, dois aparelhos
        assert c.post("/api/v1/sessao", json={"email": email, "senha": antiga},
                      headers=CABECALHO_CSRF).status_code == 200
        assert c.get("/api/v1/me").status_code == 200

    codigo, out, err = _rodar(app_engine, "trocar-senha", "--email", email.upper(), "--senha-stdin",
                              senha=nova + "\n")
    assert codigo == 0, err
    assert out.strip() == "Senha trocada; 2 sessões encerradas."
    for texto in (out, err):
        assert antiga not in texto and nova not in texto and "$argon2" not in texto
    assert client.get("/api/v1/me").status_code == 401
    assert outro.get("/api/v1/me").status_code == 401
    entrar = lambda senha: client.post("/api/v1/sessao", json={"email": email, "senha": senha},  # noqa: E731
                                       headers=CABECALHO_CSRF).status_code
    assert entrar(antiga) == 401
    assert entrar(nova) == 200


def test_trocar_senha_de_email_inexistente_ou_senha_invalida_nao_grava(app_engine: Engine) -> None:
    email, senha = email_novo(), senha_nova()
    _rodar(app_engine, "criar-usuario", "--email", email, "--nome", "X", "--espaco-novo", "E", "--plano",
           "ativo", "--papel", "dono", "--senha-stdin", senha=senha)
    with Session(app_engine) as db:
        hash_antes = db.scalar(select(User.password_hash))
    nova = senha_nova()
    codigo, out, err = _rodar(app_engine, "trocar-senha", "--email", "ninguem@exemplo.test", "--senha-stdin",
                              senha=nova)
    assert codigo == 1 and "não encontrado" in err and nova not in out + err
    codigo, _, err = _rodar(app_engine, "trocar-senha", "--email", email, "--senha-stdin", senha="curta")
    assert codigo == 1 and "8 a 128" in err
    codigo, _, err = _rodar(app_engine, "trocar-senha", "--email", email)
    assert codigo == 1 and "--senha-stdin" in err
    with Session(app_engine) as db:
        assert db.scalar(select(User.password_hash)) == hash_antes


def test_desativar_usuario_revoga_as_sessoes(app_engine: Engine, client: TestClient) -> None:
    email, senha = email_novo(), senha_nova()
    _rodar(app_engine, "criar-usuario", "--email", email, "--nome", "X", "--espaco-novo", "E", "--plano",
           "ativo", "--papel", "dono", "--senha-stdin", senha=senha)
    client.post("/api/v1/sessao", json={"email": email, "senha": senha}, headers=CABECALHO_CSRF)
    assert client.get("/api/v1/me").status_code == 200
    codigo, out, _ = _rodar(app_engine, "desativar-usuario", "--email", email)
    assert codigo == 0 and "1 sessão" in out
    assert client.get("/api/v1/me").status_code == 401
    with Session(app_engine) as db:
        assert db.scalar(select(UserSession.revoked_at)) is not None
    r = client.post("/api/v1/sessao", json={"email": email, "senha": senha}, headers=CABECALHO_CSRF)
    assert r.status_code == 401


def test_processo_de_verdade_le_a_senha_do_stdin(app_engine: Engine) -> None:
    """Como no Git Bash: printf '%s' "$SENHA" | python -m app.cli ... --senha-stdin."""
    email, senha = email_novo(), senha_nova()
    proc = subprocess.run(
        [sys.executable, "-m", "app.cli", "criar-usuario", "--email", email, "--nome", "Processo",
         "--espaco-novo", "Espaço do processo", "--plano", "ativo", "--papel", "dono", "--senha-stdin"],
        input=senha, cwd=BACKEND, env=dict(os.environ), capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert senha not in proc.stdout + proc.stderr
    with Session(app_engine) as db:
        assert senhas.conferir(db.scalar(select(User.password_hash).where(User.email == email)), senha)


def test_trocar_senha_avisa_por_email_e_fila_email_mostra(app_engine: Engine) -> None:
    from app.models import EmailOutbox

    email = email_novo()
    _rodar(app_engine, "criar-usuario", "--email", email, "--nome", "Ana Souza", "--espaco-novo", "E", "--plano",
           "ativo", "--papel", "dono", "--senha-stdin", senha=senha_nova())
    assert _rodar(app_engine, "fila-email")[1].strip() == "Fila de e-mail vazia."
    assert _rodar(app_engine, "trocar-senha", "--email", email, "--senha-stdin", senha=senha_nova())[0] == 0
    with Session(app_engine) as db:
        aviso = db.scalars(select(EmailOutbox)).one()
        assert (aviso.kind, aviso.to_email, aviso.payload["nome"]) == ("senha_alterada", email, "Ana Souza")
        assert aviso.expires_at is not None
    codigo, out, _ = _rodar(app_engine, "fila-email")
    assert codigo == 0
    assert out.strip() == "Fila de e-mail: pendente 1, enviando 0, enviado 0, falhou 0, expirado 0"


def test_desligar_google(app_engine: Engine) -> None:
    email = email_novo()
    _rodar(app_engine, "criar-usuario", "--email", email, "--nome", "X", "--espaco-novo", "E", "--plano",
           "ativo", "--papel", "dono", "--senha-stdin", senha=senha_nova())
    codigo, _, err = _rodar(app_engine, "desligar-google", "--email", email)
    assert codigo == 1 and "não tem conta Google" in err
    with Session(app_engine) as db:
        db.scalars(select(User)).one().google_sub = "sub-123"
        db.commit()
    codigo, out, _ = _rodar(app_engine, "desligar-google", "--email", email)
    assert codigo == 0 and "Conta Google desligada" in out
    with Session(app_engine) as db:
        assert db.scalars(select(User)).one().google_sub is None


def test_apagar_espaco_exige_o_nome_e_apaga_tudo_sem_aviso(app_engine: Engine) -> None:
    from sqlalchemy import func

    from app.models import CalculoFila, EmailOutbox
    from app.services.autenticacao import agora_utc

    with Session(app_engine) as db:
        teste = criar_espaco(db, "Teste carga 15 mil")
        outro = criar_espaco(db, "Espaço que fica")
        db.commit()
    so_teste, nos_dois = email_novo(), email_novo()
    assert _rodar(app_engine, "criar-usuario", "--email", so_teste, "--nome", "Só teste",
                  "--workspace-id", str(teste), "--papel", "dono", "--senha-stdin", senha=senha_nova())[0] == 0
    assert _rodar(app_engine, "criar-usuario", "--email", nos_dois, "--nome", "Nos dois",
                  "--workspace-id", str(outro), "--papel", "dono", "--senha-stdin", senha=senha_nova())[0] == 0
    assert _rodar(app_engine, "adicionar-membro", "--email", nos_dois, "--workspace-id", str(teste),
                  "--papel", "dono")[0] == 0
    with Session(app_engine) as db:
        db.add(CalculoFila(workspace_id=teste, kind="visao_geral", status="pronto", data_version=0,
                           requested_at=agora_utc(), next_attempt_at=agora_utc()))
        db.commit()
    pasta = Path(os.environ["UPLOAD_DIR"]) / "importacoes" / str(teste)
    pasta.mkdir(parents=True)
    (pasta / "md.xlsx").write_bytes(b"x")

    codigo, _, erro = _rodar(app_engine, "apagar-espaco", "--workspace-id", str(teste), "--confirmar-nome", "Teste")
    assert codigo == 1 and "Nada foi apagado" in erro
    with Session(app_engine) as db:
        assert db.get(Workspace, teste) is not None

    codigo, saida, _ = _rodar(app_engine, "apagar-espaco", "--workspace-id", str(teste),
                              "--confirmar-nome", "Teste carga 15 mil")
    assert codigo == 0 and "1 conta(s)" in saida
    with Session(app_engine) as db:
        assert db.get(Workspace, teste) is None and db.get(Workspace, outro) is not None
        assert db.scalar(select(User).where(User.email == so_teste)) is None
        assert db.scalar(select(User).where(User.email == nos_dois)) is not None
        assert db.scalar(select(func.count()).select_from(CalculoFila)) == 0
        assert db.scalar(select(func.count()).select_from(EmailOutbox)
                         .where(EmailOutbox.kind == "demo_apagada")) == 0
    assert not pasta.exists()
