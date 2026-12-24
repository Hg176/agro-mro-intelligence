"""Tela Minha conta (/api/v1/conta) no PostgreSQL. E-mails @exemplo.test, senhas geradas aqui."""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.cli import main as cli
from app.core import senhas
from app.db.base import Base
from app.main import create_app
from app.models import (
    AccountDeletion,
    EmailChangeRequest,
    EmailOutbox,
    Material,
    Movement,
    User,
    UserSession,
    Workspace,
    WorkspaceMember,
)
from app.services import conta as servico
from app.services import exportacao_conta
from app.services.autenticacao import agora_utc, criar_sessao, hash_email
from tests.conta_teste import ligar_conta
from tests.sessao_teste import (
    CABECALHO_CSRF,
    COOKIE,
    Acesso,
    cliente_logado,
    criar_pessoa,
    email_novo,
    senha_nova,
    vincular,
)


def _logado(engine: Engine, *, papel: str = "dono", plano: str = "ativo", email: bool = False,
            monkeypatch: pytest.MonkeyPatch | None = None, nome_espaco: str = "Espaço de teste") -> Acesso:
    if email:
        assert monkeypatch is not None
        ligar_conta(monkeypatch, email=True, google=False)
    return cliente_logado(create_app(), engine, papel=papel, plano=plano, nome_espaco=nome_espaco)


def _outra_sessao(engine: Engine, user_id: int, workspace_id: int) -> int:
    with Session(engine) as db:
        _, s = criar_sessao(db, user_id, persistente=False, workspace_id=workspace_id, agora=agora_utc())
        db.commit()
        return s.id


def _outbox(engine: Engine, tipo: str) -> list[EmailOutbox]:
    with Session(engine) as db:
        return list(db.scalars(select(EmailOutbox).where(EmailOutbox.kind == tipo).order_by(EmailOutbox.id)))


# --- leitura, nome e espaço ------------------------------------------------------------------------


def test_ler_conta(app_engine: Engine) -> None:
    a = _logado(app_engine, nome_espaco="Usina Fictícia")
    _outra_sessao(app_engine, a.pessoa.user_id, a.workspace_id)
    with a.cliente as c:
        r = c.get("/api/v1/conta")
    assert r.status_code == 200, r.text
    corpo = r.json()
    aparelhos = corpo.pop("aparelhos")
    assert [(x["atual"], x["nome"]) for x in aparelhos] == [(True, None), (False, None)]  # este primeiro
    assert corpo == {
        "nome": "Pessoa de teste", "email": a.pessoa.email, "google_ligado": False, "outras_sessoes": 1,
        "email_pendente": None, "troca_email_disponivel": False,
        "exclusao": {"pode_excluir": True, "motivo": None, "prazo_dias": 15},
        "pode_exportar": True,
    }


def test_analista_nao_exporta(app_engine: Engine) -> None:
    a = _logado(app_engine, papel="analista")
    with a.cliente as c:
        d = c.get("/api/v1/conta").json()
        assert d["pode_exportar"] is False
        assert c.get("/api/v1/conta/exportar").status_code == 403


def test_alterar_nome(app_engine: Engine) -> None:
    a = _logado(app_engine)
    with a.cliente as c:
        r = c.patch("/api/v1/conta", json={"nome": "  Ana   Souza "})
        assert r.status_code == 200 and r.json() == {"nome": "Ana Souza"}
        assert c.get("/api/v1/me").json()["usuario"]["nome"] == "Ana Souza"
        r = c.patch("/api/v1/conta", json={"nome": "A"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "nome_invalido"
        assert c.patch("/api/v1/conta", json={"nome": "Ana", "email": "x@y.z"}).status_code == 422


def test_conta_nao_mostra_nem_renomeia_espaco(app_engine: Engine) -> None:
    """Cliente tem um espaço só (assinatura por CPF): a tela não fala de espaço (Hugo, 17/12/2026)."""
    a = _logado(app_engine, nome_espaco="Meu espaço")
    with a.cliente as c:
        assert "espaco" not in c.get("/api/v1/conta").json()
        assert c.patch("/api/v1/conta/espaco", json={"nome": "Outro"}).status_code in (404, 405)
    with Session(app_engine) as db:
        assert db.get(Workspace, a.workspace_id).name == "Meu espaço"


def test_sem_sessao_401(client: TestClient) -> None:
    for metodo, rota in (("get", "/api/v1/conta"), ("patch", "/api/v1/conta"), ("post", "/api/v1/conta/senha"),
                         ("get", "/api/v1/conta/exportar"), ("post", "/api/v1/conta/excluir")):
        r = client.request(metodo.upper(), rota, json={}, headers=CABECALHO_CSRF)
        assert r.status_code == 401, rota


# --- senha e sessões --------------------------------------------------------------------------------


def test_trocar_senha(app_engine: Engine) -> None:
    a = _logado(app_engine)
    outra = _outra_sessao(app_engine, a.pessoa.user_id, a.workspace_id)
    nova = senha_nova()
    with a.cliente as c:
        r = c.post("/api/v1/conta/senha", json={"senha_atual": a.pessoa.senha, "senha_nova": nova})
        assert r.status_code == 200, r.text
        assert r.json() == {"outras_sessoes_encerradas": 1}
        assert c.get("/api/v1/conta").status_code == 200  # a sessão desta tela continua
    with Session(app_engine) as db:
        assert db.get(UserSession, outra).revoked_at is not None
    assert len(_outbox(app_engine, "senha_alterada")) == 1
    with TestClient(create_app()) as c2:
        assert c2.post("/api/v1/sessao", json={"email": a.pessoa.email, "senha": nova},
                       headers=CABECALHO_CSRF).status_code == 200


def test_trocar_senha_erros_e_bloqueio(app_engine: Engine) -> None:
    a = _logado(app_engine)
    with a.cliente as c:
        r = c.post("/api/v1/conta/senha", json={"senha_atual": a.pessoa.senha, "senha_nova": "curta"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "senha_invalida"
        for _ in range(5):
            r = c.post("/api/v1/conta/senha", json={"senha_atual": "errada-123", "senha_nova": senha_nova()})
            assert r.status_code == 400 and r.json()["detail"]["code"] == "senha_atual_incorreta"
        r = c.post("/api/v1/conta/senha", json={"senha_atual": a.pessoa.senha, "senha_nova": senha_nova()})
        assert r.status_code == 429 and r.json()["detail"]["code"] == "muitas_tentativas"
        assert int(r.headers["Retry-After"]) > 0
    assert _outbox(app_engine, "senha_alterada") == []


def test_encerrar_outras_sessoes(app_engine: Engine) -> None:
    a = _logado(app_engine)
    outra = _outra_sessao(app_engine, a.pessoa.user_id, a.workspace_id)
    b = _logado(app_engine)  # sessão de outra pessoa não é tocada
    with a.cliente as c:
        assert c.post("/api/v1/conta/sessoes/encerrar-outras").json() == {"encerradas": 1}
        assert c.get("/api/v1/conta").json()["outras_sessoes"] == 0
    with Session(app_engine) as db:
        assert db.get(UserSession, outra).revoked_at is not None
    with b.cliente as c:
        assert c.get("/api/v1/conta").status_code == 200


UA_WINDOWS = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")
UA_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
             "Version/18.1 Mobile/15E148 Safari/604.1")


@pytest.mark.parametrize(("ua", "rotulo"), [
    (UA_WINDOWS, "Chrome no Windows"),
    (UA_IPHONE, "Safari no iPhone"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
     "CriOS/131.0 Mobile/15E148 Safari/604.1", "Chrome no iPhone"),
    ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile "
     "Safari/537.36", "Chrome no Android"),
    ("Mozilla/5.0 (Linux; Android 14; SM-S911B) AppleWebKit/537.36 (KHTML, like Gecko) "
     "SamsungBrowser/26.0 Chrome/122.0.0.0 Mobile Safari/537.36", "Samsung Internet no Android"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 "
     "Safari/537.36 Edg/131.0.0.0", "Edge no Windows"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:133.0) Gecko/20100101 Firefox/133.0", "Firefox no Mac"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
     "Version/18.1 Safari/605.1.15", "Safari no Mac"),
    ("curl/8.5.0", None),
    (None, None),
    ("", None),
])
def test_rotulo_do_aparelho(ua: str | None, rotulo: str | None) -> None:
    from app.core.aparelho import descrever
    assert descrever(ua) == rotulo


def test_login_grava_o_aparelho_e_a_conta_lista(app_engine: Engine) -> None:
    a = _logado(app_engine)
    with Session(app_engine) as db:  # senha conhecida para entrar pelo formulário
        db.get(User, a.pessoa.user_id).password_hash = senhas.gerar_hash("uma senha boa")
        db.commit()
    with TestClient(create_app()) as cel:
        r = cel.post("/api/v1/sessao", json={"email": a.pessoa.email, "senha": "uma senha boa",
                                              "manter_conectado": False},
                     headers={**CABECALHO_CSRF, "User-Agent": UA_IPHONE})
        assert r.status_code == 200, r.text
    with a.cliente as c:
        aparelhos = c.get("/api/v1/conta").json()["aparelhos"]
    assert [(x["atual"], x["nome"]) for x in aparelhos] == [(True, None), (False, "Safari no iPhone")]
    with Session(app_engine) as db:  # só o rótulo, nunca o User-Agent inteiro
        assert db.scalar(select(func.count()).select_from(UserSession).where(
            UserSession.device_label.contains("Mozilla"))) == 0


def test_sair_de_um_aparelho(app_engine: Engine) -> None:
    a = _logado(app_engine)
    outra = _outra_sessao(app_engine, a.pessoa.user_id, a.workspace_id)
    mais_uma = _outra_sessao(app_engine, a.pessoa.user_id, a.workspace_id)
    b = _logado(app_engine)
    do_vizinho = _outra_sessao(app_engine, b.pessoa.user_id, b.workspace_id)
    with a.cliente as c:
        assert c.post(f"/api/v1/conta/sessoes/{outra}/encerrar").status_code == 204
        ids = [x["id"] for x in c.get("/api/v1/conta").json()["aparelhos"]]
        assert outra not in ids and mais_uma in ids
        # Já encerrada, de outra pessoa ou inexistente: a mesma resposta (404).
        for alvo in (outra, do_vizinho, 999_999):
            r = c.post(f"/api/v1/conta/sessoes/{alvo}/encerrar")
            assert r.status_code == 404 and r.json()["detail"]["code"] == "nao_encontrado"
        atual = next(x["id"] for x in c.get("/api/v1/conta").json()["aparelhos"] if x["atual"])
        r = c.post(f"/api/v1/conta/sessoes/{atual}/encerrar")
        assert r.status_code == 422 and r.json()["detail"]["code"] == "sessao_atual"
    with Session(app_engine) as db:
        assert db.get(UserSession, do_vizinho).revoked_at is None
        assert db.get(UserSession, mais_uma).revoked_at is None


# --- troca de e-mail --------------------------------------------------------------------------------


def _token_confirmar(engine: Engine) -> str:
    linhas = _outbox(engine, "confirmar_email")
    assert linhas and linhas[-1].payload is not None
    return linhas[-1].payload["token"]


def test_troca_de_email_desligada_404(app_engine: Engine) -> None:
    a = _logado(app_engine)
    with a.cliente as c:
        r = c.post("/api/v1/conta/email", json={"email": email_novo(), "senha_atual": a.pessoa.senha})
    assert r.status_code == 404


def test_troca_de_email_completa(app_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _logado(app_engine, email=True, monkeypatch=monkeypatch)
    novo = email_novo("novo")
    with a.cliente as c:
        r = c.post("/api/v1/conta/email", json={"email": novo, "senha_atual": a.pessoa.senha})
        assert r.status_code == 202, r.text
        assert r.json()["email"] == novo
        pendente = c.get("/api/v1/conta").json()["email_pendente"]
        assert pendente["email"] == novo
        token = _token_confirmar(app_engine)
        assert _outbox(app_engine, "confirmar_email")[-1].to_email == novo
        # Até o clique, o e-mail antigo vale.
        assert c.get("/api/v1/conta").json()["email"] == a.pessoa.email
    with Session(app_engine) as db:  # a conta entrava com o Google do e-mail antigo
        db.get(User, a.pessoa.user_id).google_sub = "google-do-email-antigo"
        db.commit()
    with TestClient(create_app()) as anonimo:  # o link abre sem sessão
        assert anonimo.post("/api/v1/conta/email/confirmar", json={"token": token},
                            headers=CABECALHO_CSRF).status_code == 204
        r = anonimo.post("/api/v1/conta/email/confirmar", json={"token": token}, headers=CABECALHO_CSRF)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "link_invalido"
    with Session(app_engine) as db:
        assert db.get(User, a.pessoa.user_id).email == novo
        assert db.get(User, a.pessoa.user_id).google_sub is None  # o Google antigo não entra mais
    aviso = _outbox(app_engine, "email_alterado")
    assert len(aviso) == 1 and aviso[0].to_email == a.pessoa.email
    assert "@exemplo.test" in aviso[0].payload["novo_mascarado"] and novo not in str(aviso[0].payload)


def test_troca_de_email_erros(app_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _logado(app_engine, email=True, monkeypatch=monkeypatch)
    with a.cliente as c:
        r = c.post("/api/v1/conta/email", json={"email": "sem-arroba", "senha_atual": a.pessoa.senha})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "email_invalido"
        r = c.post("/api/v1/conta/email", json={"email": a.pessoa.email.upper(), "senha_atual": a.pessoa.senha})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "email_igual"
        r = c.post("/api/v1/conta/email", json={"email": email_novo(), "senha_atual": "errada-123"})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "senha_atual_incorreta"
        for _ in range(3):
            assert c.post("/api/v1/conta/email",
                          json={"email": email_novo(), "senha_atual": a.pessoa.senha}).status_code == 202
        r = c.post("/api/v1/conta/email", json={"email": email_novo(), "senha_atual": a.pessoa.senha})
        assert r.status_code == 429 and r.json()["detail"]["code"] == "muitos_pedidos"
        # A mensagem diz quanto falta (os 3 pedidos foram agora: libera em 60 min).
        assert "daqui a 60 minutos" in r.json()["detail"]["message"], r.json()
    # Pedir de novo invalida o link anterior: só o último vale.
    with Session(app_engine) as db:
        assert db.scalar(select(func.count()).select_from(EmailChangeRequest)
                         .where(EmailChangeRequest.used_at.is_(None))) == 1


def test_email_de_outra_conta_nao_recebe_link(app_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _logado(app_engine, email=True, monkeypatch=monkeypatch)
    with Session(app_engine) as db:
        ocupado = criar_pessoa(db).email
        db.commit()
    with a.cliente as c:
        r = c.post("/api/v1/conta/email", json={"email": ocupado, "senha_atual": a.pessoa.senha})
    assert r.status_code == 202  # mesma resposta: não revela quem tem conta
    assert _outbox(app_engine, "confirmar_email") == []


def test_cancelar_troca_de_email(app_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _logado(app_engine, email=True, monkeypatch=monkeypatch)
    with a.cliente as c:
        c.post("/api/v1/conta/email", json={"email": email_novo(), "senha_atual": a.pessoa.senha})
        token = _token_confirmar(app_engine)
        assert c.delete("/api/v1/conta/email").status_code == 204
        assert c.get("/api/v1/conta").json()["email_pendente"] is None
        assert c.post("/api/v1/conta/email/confirmar", json={"token": token}).status_code == 400


# --- cópia dos dados ------------------------------------------------------------------------------------


def _posicao(db: Session, ws: int, code: str, descricao: str) -> int:
    m = Material(workspace_id=ws, code=code, location="ALMOX-01", short_description=descricao, unit="UN")
    db.add(m)
    db.flush()
    db.add(Movement(workspace_id=ws, material_id=m.id, occurred_on=date(2026, 9, 1), direction="OUT",
                    quantity=Decimal("2.5"), source="teste"))
    return m.id


def _csv(zipado: zipfile.ZipFile, nome: str) -> list[list[str]]:
    texto = zipado.read(nome).decode("utf-8-sig")
    return list(csv.reader(io.StringIO(texto), delimiter=";"))


def test_exportar_so_o_proprio_espaco(app_engine: Engine) -> None:
    a = _logado(app_engine, nome_espaco="Meu espaço")
    b = _logado(app_engine, nome_espaco="Vizinho")
    with Session(app_engine) as db:
        _posicao(db, a.workspace_id, "000123", "=HYPERLINK(\"http://exemplo.invalid\")")
        _posicao(db, b.workspace_id, "999999", "Peça do vizinho")
        db.commit()
    with a.cliente as c:
        r = c.get("/api/v1/conta/exportar")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "application/zip"
        assert "attachment" in r.headers["content-disposition"]
        segunda = c.get("/api/v1/conta/exportar")
        assert segunda.status_code == 429 and segunda.json()["detail"]["code"] == "muitos_pedidos"
        assert "daqui a 5 minutos" in segunda.json()["detail"]["message"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"LEIA-ME.txt", "conta.csv", "plano.csv", "acessos.csv", "dias_de_uso.csv", *exportacao_conta.NA_COPIA} == set(z.namelist())
    materiais = _csv(z, "materiais.csv")
    assert "workspace_id" not in materiais[0]
    assert len(materiais) == 2 and materiais[1][materiais[0].index("code")] == "000123"
    assert materiais[1][materiais[0].index("short_description")].startswith("'=")  # nunca fórmula
    movimentos = _csv(z, "movimentos.csv")
    assert len(movimentos) == 2
    assert movimentos[1][movimentos[0].index("sku")] == "000123"
    assert movimentos[1][movimentos[0].index("quantity")].startswith("2,5")
    assert _csv(z, "conta.csv")[1][1] == a.pessoa.email
    assert _csv(z, "plano.csv")[0] == ["plano", "criado_em"]
    assert "Meu espaço".encode() not in z.read("LEIA-ME.txt")
    tudo = b"".join(z.read(n) for n in z.namelist())
    assert b"999999" not in tudo and "Peça do vizinho".encode() not in tudo


def test_toda_tabela_de_espaco_esta_na_copia_ou_tem_motivo() -> None:
    do_espaco = {t.name for t in Base.metadata.sorted_tables if "workspace_id" in t.c}
    na_copia = set(exportacao_conta.NA_COPIA.values())
    fora = set(exportacao_conta.FORA_DA_COPIA)
    assert na_copia.isdisjoint(fora)
    assert do_espaco == na_copia | fora, f"tabela de espaço sem decisão: {do_espaco - na_copia - fora}"


# --- exclusão -----------------------------------------------------------------------------------------------


def test_excluir_conta_bloqueia_na_hora(app_engine: Engine) -> None:
    a = _logado(app_engine)
    outra = _outra_sessao(app_engine, a.pessoa.user_id, a.workspace_id)
    with a.cliente as c:
        r = c.post("/api/v1/conta/excluir", json={"senha_atual": a.pessoa.senha, "confirmacao": "excluir"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "confirmacao_invalida"
        r = c.post("/api/v1/conta/excluir", json={"senha_atual": "errada-123", "confirmacao": "EXCLUIR"})
        assert r.status_code == 400
        r = c.post("/api/v1/conta/excluir", json={"senha_atual": a.pessoa.senha, "confirmacao": "EXCLUIR"})
        assert r.status_code == 200, r.text
        apagar_em = datetime.fromisoformat(r.json()["apagar_em"])
        assert timedelta(days=14, hours=23) < apagar_em - agora_utc() <= timedelta(days=15)
        assert COOKIE in r.headers.get("set-cookie", "") and "Max-Age=0" in r.headers["set-cookie"]
    with Session(app_engine) as db:
        u = db.get(User, a.pessoa.user_id)
        assert u.is_active is False and u.deletion_requested_at is not None
        assert db.get(UserSession, outra).revoked_at is not None
        assert db.get(Workspace, a.workspace_id) is not None  # ainda não apagou
    assert len(_outbox(app_engine, "exclusao_pedida")) == 1
    with TestClient(create_app()) as c2:
        assert c2.post("/api/v1/sessao", json={"email": a.pessoa.email, "senha": a.pessoa.senha},
                       headers=CABECALHO_CSRF).status_code == 401


def test_dono_de_espaco_com_outras_pessoas_nao_exclui_pela_tela(app_engine: Engine) -> None:
    a = _logado(app_engine)
    with Session(app_engine) as db:
        vincular(db, a.workspace_id, criar_pessoa(db).user_id, "analista")
        db.commit()
    with a.cliente as c:
        d = c.get("/api/v1/conta").json()["exclusao"]
        assert d["pode_excluir"] is False and d["motivo"]
        r = c.post("/api/v1/conta/excluir", json={"senha_atual": a.pessoa.senha, "confirmacao": "EXCLUIR"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "espaco_com_outras_pessoas"
    with Session(app_engine) as db:
        assert db.get(User, a.pessoa.user_id).is_active is True


def _pedir_exclusao(engine: Engine, user_id: int, senha: str, quando: datetime) -> None:
    with Session(engine) as db:
        servico.pedir_exclusao(db, user_id, senha, "EXCLUIR", "127.0.0.1", agora=quando)
        db.commit()


def test_apagar_contas_excluidas_depois_de_15_dias(app_engine: Engine, tmp_path: Path) -> None:
    agora = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    a = _logado(app_engine)
    vizinho = _logado(app_engine)
    with Session(app_engine) as db:
        # A pessoa também é analista no espaço do vizinho: sai de lá, o espaço fica.
        vincular(db, vizinho.workspace_id, a.pessoa.user_id, "analista")
        _posicao(db, a.workspace_id, "000123", "Peça")
        _posicao(db, vizinho.workspace_id, "000999", "Peça do vizinho")
        db.execute(User.__table__.update().where(User.id == a.pessoa.user_id)
                   .values(terms_version="t-1", terms_accepted_at=agora - timedelta(days=100)))
        db.commit()
    _pedir_exclusao(app_engine, a.pessoa.user_id, a.pessoa.senha, agora - timedelta(days=14))
    novo_db = lambda: Session(app_engine)  # noqa: E731

    r = servico.apagar_contas_excluidas(novo_db, tmp_path, agora=agora)
    assert r.contas == 0
    with Session(app_engine) as db:
        assert db.get(User, a.pessoa.user_id) is not None

    r = servico.apagar_contas_excluidas(novo_db, tmp_path, agora=agora + timedelta(days=1))
    assert r.contas == 1 and r.espacos == [a.workspace_id] and r.falhas == 0
    with Session(app_engine) as db:
        assert db.get(User, a.pessoa.user_id) is None
        assert db.get(Workspace, a.workspace_id) is None
        assert db.scalar(select(func.count()).select_from(Material)
                         .where(Material.workspace_id == a.workspace_id)) == 0
        assert db.get(Workspace, vizinho.workspace_id) is not None
        assert db.scalar(select(func.count()).select_from(Material)
                         .where(Material.workspace_id == vizinho.workspace_id)) == 1
        assert db.scalar(select(func.count()).select_from(WorkspaceMember)
                         .where(WorkspaceMember.user_id == a.pessoa.user_id)) == 0
        registro = db.scalars(select(AccountDeletion)).one()
        assert registro.email_hash == hash_email(a.pessoa.email) and registro.terms_version == "t-1"
    apagada = _outbox(app_engine, "conta_apagada")
    assert len(apagada) == 1 and apagada[0].to_email == a.pessoa.email and apagada[0].user_id is None


def test_cli_cancelar_exclusao(app_engine: Engine) -> None:
    a = _logado(app_engine)
    _pedir_exclusao(app_engine, a.pessoa.user_id, a.pessoa.senha, agora_utc())
    saida = io.StringIO()
    assert cli(["cancelar-exclusao", "--email", a.pessoa.email], saida=saida, motor=app_engine) == 0
    with Session(app_engine) as db:
        u = db.get(User, a.pessoa.user_id)
        assert u.is_active is True and u.deletion_requested_at is None
    assert cli(["cancelar-exclusao", "--email", a.pessoa.email], saida=io.StringIO(), motor=app_engine) == 1

