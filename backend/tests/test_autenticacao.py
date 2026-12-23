"""Senhas, matriz de permissões e serviço de autenticação (sem rota), com relógio controlado."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import senhas
from app.core.permissoes import PERMISSOES, permissoes
from app.models import LoginAttempt, User, UserSession
from app.services import autenticacao as A
from tests.sessao_teste import criar_espaco, criar_pessoa, email_novo, senha_nova, vincular

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
IP = "203.0.113.10"


# --- senhas ------------------------------------------------------------------------------

def test_argon2id_confere_e_recusa() -> None:
    senha = senha_nova()
    h = senhas.gerar_hash(senha)
    assert h.startswith("$argon2id$") and senha not in h
    assert senhas.conferir(h, senha)
    assert not senhas.conferir(h, senha + "x")
    assert not senhas.conferir("lixo", senha)
    assert not senhas.precisa_regravar(h)
    assert senhas.conferir_sem_usuario(senha) is False


@pytest.mark.parametrize("tamanho", [0, 7, 129])
def test_senha_fora_de_8_a_128_e_recusada_sem_ecoar(tamanho: int) -> None:
    senha = "s" * tamanho
    with pytest.raises(senhas.SenhaInvalida) as info:
        senhas.gerar_hash(senha)
    assert "8 a 128" in str(info.value) and (not senha or senha not in str(info.value))


@pytest.mark.parametrize("tamanho", [8, 128])
def test_senha_nos_limites_e_aceita(tamanho: int) -> None:
    assert senhas.gerar_hash("s" * tamanho)


def test_hash_antigo_pede_regravacao() -> None:
    from argon2 import PasswordHasher

    fraco = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(senha_nova())
    assert senhas.precisa_regravar(fraco)


# --- permissões (3 papéis × 3 planos) --------------------------------------------------------

TODAS = set(PERMISSOES)
ESPERADO = {
    ("dono", "ativo"): TODAS,
    ("dono", "demonstracao"): TODAS - {"exportar_excel"},
    ("dono", "somente_leitura"): set(),
    ("analista", "ativo"): TODAS - {"gerenciar_espaco"},
    ("analista", "demonstracao"): TODAS - {"gerenciar_espaco", "exportar_excel"},
    ("analista", "somente_leitura"): set(),
    ("leitura", "ativo"): set(),
    ("leitura", "demonstracao"): set(),
    ("leitura", "somente_leitura"): set(),
}


@pytest.mark.parametrize(("papel", "plano"), list(ESPERADO))
def test_matriz_de_permissoes(papel: str, plano: str) -> None:
    p = permissoes(papel, plano)
    assert set(p) == TODAS
    assert {k for k, v in p.items() if v} == ESPERADO[(papel, plano)]


@pytest.mark.parametrize(("papel", "plano"), [("chefe", "ativo"), ("dono", "bloqueado"), ("", "")])
def test_papel_ou_plano_desconhecido_nao_libera_nada(papel: str, plano: str) -> None:
    assert not any(permissoes(papel, plano).values())


# --- sessões ----------------------------------------------------------------------------------

@pytest.fixture
def db(app_engine: Engine):
    with Session(app_engine) as s:
        yield s


def test_sessao_guarda_so_o_hash_do_token(db: Session) -> None:
    p = criar_pessoa(db)
    token, sessao = A.criar_sessao(db, p.user_id, persistente=False, workspace_id=None, agora=T0)
    assert len(token) >= 43 and sessao.token_hash == A.hash_token(token) and token not in sessao.token_hash
    assert (sessao.idle_expires_at, sessao.absolute_expires_at) == (T0 + timedelta(hours=12), T0 + timedelta(days=7))
    _, outra = A.criar_sessao(db, p.user_id, persistente=True, workspace_id=None, agora=T0)
    assert (outra.idle_expires_at, outra.absolute_expires_at) == (T0 + timedelta(days=7), T0 + timedelta(days=30))


def test_ler_sessao_valida_ociosa_absoluta_revogada_e_inativo(db: Session) -> None:
    p = criar_pessoa(db)
    token, sessao = A.criar_sessao(db, p.user_id, persistente=False, workspace_id=None, agora=T0)
    assert A.ler_sessao(db, token, agora=T0 + timedelta(hours=11, minutes=59)) is not None
    assert A.ler_sessao(db, token, agora=T0 + timedelta(hours=12)) is None  # ociosa
    assert A.ler_sessao(db, "outro-token", agora=T0) is None
    assert A.ler_sessao(db, None, agora=T0) is None

    # Usar a cada 11 h estica a ociosidade, mas não passa dos 7 dias.
    agora = T0
    while agora < T0 + timedelta(days=7) - timedelta(hours=11):
        agora += timedelta(hours=11)
        assert A.ler_sessao(db, token, agora=agora) is not None
        assert A.renovar(sessao, agora=agora)
    assert sessao.idle_expires_at <= sessao.absolute_expires_at
    assert A.ler_sessao(db, token, agora=T0 + timedelta(days=7)) is None  # absoluta

    token2, _ = A.criar_sessao(db, p.user_id, persistente=False, workspace_id=None, agora=T0)
    A.revogar_sessao(db, token2, agora=T0)
    assert A.ler_sessao(db, token2, agora=T0) is None

    token3, _ = A.criar_sessao(db, p.user_id, persistente=False, workspace_id=None, agora=T0)
    db.get(User, p.user_id).is_active = False
    assert A.ler_sessao(db, token3, agora=T0) is None


def _persistente(db: Session):
    p = criar_pessoa(db)
    return A.criar_sessao(db, p.user_id, persistente=True, workspace_id=None, agora=T0)


def test_persistente_usada_no_dia_6_continua_valida_no_dia_12(db: Session) -> None:
    token, sessao = _persistente(db)
    dia6 = T0 + timedelta(days=6)
    assert A.ler_sessao(db, token, agora=dia6) is not None
    assert A.renovar(sessao, agora=dia6)
    assert sessao.idle_expires_at == dia6 + timedelta(days=7)
    assert A.ler_sessao(db, token, agora=T0 + timedelta(days=12)) is not None  # deslizou
    # Sem a renovação do dia 6, o dia 12 já teria passado dos 7 dias sem uso.
    token2, _ = _persistente(db)
    assert A.ler_sessao(db, token2, agora=T0 + timedelta(days=12)) is None


def test_persistente_parada_por_7_dias_e_1_minuto_expira(db: Session) -> None:
    token, _ = _persistente(db)
    assert A.ler_sessao(db, token, agora=T0 + timedelta(days=7) - timedelta(minutes=1)) is not None
    assert A.ler_sessao(db, token, agora=T0 + timedelta(days=7, minutes=1)) is None


def test_persistente_usada_todo_dia_expira_no_dia_30(db: Session) -> None:
    token, sessao = _persistente(db)
    teto = T0 + timedelta(days=30)
    for dia in range(1, 30):
        agora = T0 + timedelta(days=dia)
        assert A.ler_sessao(db, token, agora=agora) is not None, dia
        A.renovar(sessao, agora=agora)
        assert sessao.idle_expires_at <= teto  # nunca passa do teto
    assert sessao.idle_expires_at == teto  # no fim, a ociosidade encosta no teto
    assert A.ler_sessao(db, token, agora=teto - timedelta(minutes=1)) is not None
    assert A.ler_sessao(db, token, agora=teto) is None
    # Mesmo renovando em cima do teto, não empurra além dele.
    A.renovar(sessao, agora=teto - timedelta(minutes=1))
    assert sessao.idle_expires_at == teto


def test_normal_parada_por_12_horas_e_1_minuto_expira(db: Session) -> None:
    p = criar_pessoa(db)
    token, _ = A.criar_sessao(db, p.user_id, persistente=False, workspace_id=None, agora=T0)
    assert A.ler_sessao(db, token, agora=T0 + timedelta(hours=12) - timedelta(minutes=1)) is not None
    assert A.ler_sessao(db, token, agora=T0 + timedelta(hours=12, minutes=1)) is None


def test_renovar_no_maximo_a_cada_5_minutos(db: Session) -> None:
    p = criar_pessoa(db)
    _, sessao = A.criar_sessao(db, p.user_id, persistente=False, workspace_id=None, agora=T0)
    assert not A.renovar(sessao, agora=T0 + timedelta(minutes=4, seconds=59))
    assert sessao.last_seen_at == T0
    assert A.renovar(sessao, agora=T0 + timedelta(minutes=5))
    assert sessao.last_seen_at == T0 + timedelta(minutes=5)
    assert sessao.idle_expires_at == T0 + timedelta(minutes=5, hours=12)


def test_revogar_todas_do_usuario(db: Session) -> None:
    p, outro = criar_pessoa(db), criar_pessoa(db)
    tokens = [A.criar_sessao(db, p.user_id, persistente=i % 2 == 0, workspace_id=None, agora=T0)[0]
              for i in range(3)]
    token_outro, _ = A.criar_sessao(db, outro.user_id, persistente=False, workspace_id=None, agora=T0)
    assert A.revogar_todas_do_usuario(db, p.user_id, agora=T0) == 3
    assert all(A.ler_sessao(db, t, agora=T0) is None for t in tokens)
    assert A.ler_sessao(db, token_outro, agora=T0) is not None


# --- bloqueio ----------------------------------------------------------------------------------

def _falhas(db: Session, email: str, n: int, *, ip: str = IP, inicio: datetime = T0) -> datetime:
    agora = inicio
    for i in range(n):
        agora = inicio + timedelta(seconds=i)
        A.registrar_tentativa(db, email, ip, sucesso=False, agora=agora)
    return agora


def test_cinco_falhas_do_email_bloqueiam_15_minutos(db: Session) -> None:
    email = email_novo()
    assert A.conferir_bloqueio(db, email, IP, agora=T0) is None
    ultima = _falhas(db, email, 4)
    assert A.conferir_bloqueio(db, email, IP, agora=ultima) is None
    ultima = _falhas(db, email, 1, inicio=ultima + timedelta(seconds=1))
    assert A.conferir_bloqueio(db, email, IP, agora=ultima) == 15 * 60 + 1
    # Mesma pessoa, e-mail com maiúsculas e espaços: é o mesmo e-mail.
    assert A.conferir_bloqueio(db, f"  {email.upper()} ", "198.51.100.1", agora=ultima) is not None
    # Outro IP com o mesmo e-mail continua bloqueado; outro e-mail no mesmo IP não.
    assert A.conferir_bloqueio(db, email_novo(), IP, agora=ultima) is None
    assert A.conferir_bloqueio(db, email, IP, agora=ultima + timedelta(minutes=15)) is None


def test_trinta_falhas_do_ip_bloqueiam_e_sucesso_nao_zera_o_ip(db: Session) -> None:
    ultima = T0
    for i in range(30):
        ultima = _falhas(db, email_novo(), 1, inicio=T0 + timedelta(seconds=i))
    A.registrar_tentativa(db, email_novo(), IP, sucesso=True, agora=ultima)
    assert A.conferir_bloqueio(db, email_novo(), IP, agora=ultima) is not None
    assert A.conferir_bloqueio(db, email_novo(), "198.51.100.2", agora=ultima) is None


def test_sucesso_zera_so_o_contador_do_email(db: Session) -> None:
    email = email_novo()
    ultima = _falhas(db, email, 4)
    A.registrar_tentativa(db, email, IP, sucesso=True, agora=ultima + timedelta(seconds=1))
    ultima = _falhas(db, email, 4, inicio=ultima + timedelta(seconds=2))
    assert A.conferir_bloqueio(db, email, IP, agora=ultima) is None


def test_email_guardado_so_como_hash(db: Session) -> None:
    email = email_novo()
    A.registrar_tentativa(db, email, IP, sucesso=False, agora=T0)
    gravado = db.scalar(select(LoginAttempt.email_hash))
    assert gravado == A.hash_email(email) and len(gravado) == 64 and "@" not in gravado


def test_limpeza_apaga_tentativas_com_mais_de_24_horas(db: Session) -> None:
    email = email_novo()
    _falhas(db, email, 3, inicio=T0 - timedelta(hours=25))
    _falhas(db, email, 2, inicio=T0 - timedelta(hours=1))
    A.limpar_tentativas(db, agora=T0)
    assert db.scalar(select(func.count()).select_from(LoginAttempt)) == 2


# --- espaços e login ---------------------------------------------------------------------------

def test_escolher_espaco_so_como_membro(db: Session) -> None:
    p = criar_pessoa(db)
    meu, alheio = criar_espaco(db, "Meu"), criar_espaco(db, "Alheio")
    vincular(db, meu, p.user_id, "analista")
    _, sessao = A.criar_sessao(db, p.user_id, persistente=False, workspace_id=None, agora=T0)
    assert [e.nome for e in A.membros_do_usuario(db, p.user_id)] == ["Meu"]
    assert A.escolher_workspace(db, sessao, meu).papel == "analista" and sessao.workspace_id == meu
    for alvo in (alheio, 999_999):
        with pytest.raises(A.EspacoNaoEncontrado):
            A.escolher_workspace(db, sessao, alvo)
    assert sessao.workspace_id == meu


def test_entrar_com_um_espaco_ja_escolhe_e_com_dois_nao(db: Session) -> None:
    p = criar_pessoa(db)
    a = criar_espaco(db, "A")
    vincular(db, a, p.user_id)
    login = A.entrar(db, p.email.upper(), p.senha, IP, manter_conectado=False, agora=T0)
    assert login.espaco_atual_id == a and [e.id for e in login.espacos] == [a]
    sessao = db.scalar(select(UserSession).where(UserSession.token_hash == A.hash_token(login.token)))
    assert sessao.workspace_id == a and sessao.persistent is False
    assert db.get(User, p.user_id).last_login_at == T0

    vincular(db, criar_espaco(db, "B"), p.user_id, "leitura")
    login2 = A.entrar(db, p.email, p.senha, IP, manter_conectado=True, agora=T0 + timedelta(seconds=1))
    assert login2.espaco_atual_id is None and len(login2.espacos) == 2 and login2.token != login.token


@pytest.mark.parametrize("caso", ["senha_errada", "inexistente", "inativo", "sem_espaco"])
def test_entrar_recusa_com_o_mesmo_erro_e_conta_a_tentativa(db: Session, caso: str) -> None:
    p = criar_pessoa(db, ativo=caso != "inativo")
    if caso != "sem_espaco":
        vincular(db, criar_espaco(db), p.user_id)
    email = email_novo() if caso == "inexistente" else p.email
    senha = p.senha + "x" if caso == "senha_errada" else p.senha
    with pytest.raises(A.CredenciaisInvalidas):
        A.entrar(db, email, senha, IP, manter_conectado=False, agora=T0)
    assert db.scalar(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.success.is_(False))) == 1
    assert db.scalar(select(func.count()).select_from(UserSession)) == 0


def test_entrar_bloqueado_mesmo_com_a_senha_certa(db: Session) -> None:
    p = criar_pessoa(db)
    vincular(db, criar_espaco(db), p.user_id)
    ultima = _falhas(db, p.email, 5)
    with pytest.raises(A.Bloqueado) as info:
        A.entrar(db, p.email, p.senha, IP, manter_conectado=False, agora=ultima)
    assert info.value.segundos > 0
    login = A.entrar(db, p.email, p.senha, IP, manter_conectado=False, agora=ultima + timedelta(minutes=15))
    assert login.token


def test_entrar_regrava_hash_antigo(db: Session) -> None:
    from argon2 import PasswordHasher

    p = criar_pessoa(db)
    vincular(db, criar_espaco(db), p.user_id)
    db.get(User, p.user_id).password_hash = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(p.senha)
    A.entrar(db, p.email, p.senha, IP, manter_conectado=False, agora=T0)
    assert not senhas.precisa_regravar(db.get(User, p.user_id).password_hash)


# --- esquema (0004) ----------------------------------------------------------------------------

def test_email_unico_sem_diferenciar_maiusculas(app_engine: Engine) -> None:
    email = email_novo()
    with Session(app_engine) as db:
        criar_pessoa(db, email=email)
        db.commit()
    with pytest.raises(IntegrityError, match="uq_users_email_lower"):
        with Session(app_engine) as db:
            criar_pessoa(db, email=email.upper())
            db.commit()


@pytest.mark.parametrize(("sql", "restricao"), [
    ("INSERT INTO workspaces (name, plan_state) VALUES ('X', 'cancelado')", "ck_workspaces_plan_state_valido"),
    ("INSERT INTO workspaces (name) VALUES ('X')", "plan_state"),
])
def test_plan_state_sem_padrao_e_so_os_estados_validos(app_engine: Engine, sql: str, restricao: str) -> None:
    with pytest.raises(IntegrityError, match=restricao):
        with app_engine.begin() as conn:
            conn.execute(text(sql))


def test_papel_so_dono_analista_leitura(app_engine: Engine) -> None:
    with pytest.raises(IntegrityError, match="ck_workspace_members_role_valido"):
        with Session(app_engine) as db:
            p = criar_pessoa(db)
            vincular(db, criar_espaco(db), p.user_id, "chefe")
            db.commit()
