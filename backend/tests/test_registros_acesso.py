"""Registros de acesso por 6 meses (migração 0022): gravação, prazo, exclusão da conta e consulta."""

from __future__ import annotations

import csv
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import cli
from app.api import conta as rota_conta
from app.api.deps import relogio
from app.main import create_app
from app.models import AccessRecord, AccessRecordView, User
from app.services import conta, registros_acesso
from app.services.autenticacao import agora_utc, hash_email
from tests.conftest import alembic_downgrade, alembic_upgrade
from tests.sessao_teste import CABECALHO_CSRF, cliente_logado, criar_espaco, criar_pessoa, vincular

T0 = datetime(2026, 12, 24, 12, 2, tzinfo=UTC)


def _registros(engine: Engine) -> list[AccessRecord]:
    with Session(engine) as db:
        return list(db.scalars(select(AccessRecord).order_by(AccessRecord.id)))


def _gravar(db: Session, *, user_id: int, email: str, quando: datetime, ip: str = "203.0.113.7",
            sessao_id: int = 1, porta: int | None = 40001) -> bool:
    return registros_acesso.registrar(db, sessao_id=sessao_id, user_id=user_id, email=email, ip=ip, porta=porta,
                                      agora=quando)


@pytest.fixture
def atras_do_nginx(app_engine: Engine):
    """A API como em produção: o IP e a porta vêm do X-Forwarded-For escrito pelo Nginx."""
    relogio_teste = {"t": T0}
    app = create_app()
    app.dependency_overrides[relogio] = lambda: relogio_teste["t"]
    with Session(app_engine) as db:
        p = criar_pessoa(db)
        vincular(db, criar_espaco(db), p.user_id)
        db.commit()
    with TestClient(ProxyHeadersMiddleware(app, trusted_hosts="testclient")) as c:
        yield c, p, relogio_teste


def _de(endereco: str) -> dict[str, str]:
    return {**CABECALHO_CSRF, "X-Forwarded-For": endereco}


def test_login_e_uso_viram_uma_linha_por_hora_e_ip(atras_do_nginx, app_engine: Engine) -> None:
    c, p, t = atras_do_nginx
    r = c.post("/api/v1/sessao", json={"email": p.email, "senha": p.senha}, headers=_de("203.0.113.7:40001"))
    assert r.status_code == 200, r.text
    (login,) = _registros(app_engine)
    assert (login.ip, login.port, login.first_at, login.last_at) == ("203.0.113.7", 40001, T0, T0)
    assert login.user_ref == p.user_id and login.email_hash == hash_email(p.email)

    t["t"] = T0 + timedelta(minutes=3)  # menos de 5 min: não grava
    assert c.get("/api/v1/me", headers=_de("203.0.113.7:40002")).status_code == 200
    assert _registros(app_engine)[0].last_at == T0
    t["t"] = T0 + timedelta(minutes=20)
    c.get("/api/v1/me", headers=_de("203.0.113.7:40003"))
    (linha,) = _registros(app_engine)
    assert linha.last_at == t["t"] and linha.port == 40001  # a porta é a do primeiro uso

    c.get("/api/v1/me", headers=_de("[2001:db8::7]:51000"))  # trocou de rede: linha nova, na hora
    t["t"] = T0 + timedelta(hours=1)
    c.get("/api/v1/me", headers=_de("[2001:db8::7]:51000"))  # outra hora do relógio
    linhas = _registros(app_engine)
    assert [(x.ip, x.port, x.hour.hour) for x in linhas[1:]] == [("2001:db8::7", 51000, 12), ("2001:db8::7", 51000, 13)]


def test_proxy_sem_porta_guarda_o_ip_e_porta_vazia(atras_do_nginx, app_engine: Engine) -> None:
    c, p, _ = atras_do_nginx
    c.post("/api/v1/sessao", json={"email": p.email, "senha": p.senha}, headers=_de("203.0.113.7"))
    (linha,) = _registros(app_engine)
    assert (linha.ip, linha.port) == ("203.0.113.7", None)


def test_login_recusado_e_pedido_sem_sessao_nao_viram_registro(atras_do_nginx, app_engine: Engine) -> None:
    c, p, _ = atras_do_nginx
    assert c.post("/api/v1/sessao", json={"email": p.email, "senha": "errada-123"},
                  headers=_de("203.0.113.7:1")).status_code == 401
    assert c.get("/api/v1/me", headers=_de("203.0.113.7:1")).status_code == 401
    assert _registros(app_engine) == []


def test_pedidos_em_paralelo_ficam_numa_linha_so(app_engine: Engine) -> None:
    def um(i: int) -> None:
        with Session(app_engine) as db:
            _gravar(db, user_id=1, email="a@exemplo.test", quando=T0 + timedelta(seconds=i))
            db.commit()

    with ThreadPoolExecutor(8) as grupo:
        list(grupo.map(um, range(16)))
    (linha,) = _registros(app_engine)
    assert linha.last_at >= linha.first_at


def test_rotina_diaria_apaga_so_o_que_passou_de_6_meses(app_engine: Engine) -> None:
    agora = agora_utc()
    with Session(app_engine) as db:
        _gravar(db, user_id=1, email="a@exemplo.test", quando=agora - timedelta(days=185), sessao_id=1)
        _gravar(db, user_id=1, email="a@exemplo.test", quando=agora - timedelta(days=183), sessao_id=2)
        db.commit()
    saida = io.StringIO()
    assert cli.main(["limpar-demos"], saida=saida, motor=app_engine) == 0
    assert "Registros de acesso com mais de 6 meses apagados: 1." in saida.getvalue()
    assert [x.session_ref for x in _registros(app_engine)] == [2]


def test_registro_continua_depois_da_conta_apagada(app_engine: Engine, tmp_path: Path) -> None:
    a = cliente_logado(create_app(), app_engine)
    with a.cliente as c:
        assert c.get("/api/v1/me").status_code == 200
    with Session(app_engine) as db:
        conta.pedir_exclusao(db, a.pessoa.user_id, a.pessoa.senha, "EXCLUIR", "127.0.0.1", agora=agora_utc())
        db.commit()
    r = conta.apagar_contas_excluidas(lambda: Session(app_engine), tmp_path, agora=agora_utc() + timedelta(days=16))
    assert r.contas == 1 and r.falhas == 0
    with Session(app_engine) as db:
        assert db.get(User, a.pessoa.user_id) is None
    (linha,) = _registros(app_engine)
    assert linha.email_hash == hash_email(a.pessoa.email)

    saida = io.StringIO()  # e a consulta ainda acha pela conta apagada
    assert cli.main(["consultar-acessos", "--email", a.pessoa.email, "--responsavel", "Pessoa Um",
                     "--motivo", "Processo de teste"], saida=saida, motor=app_engine) == 0
    assert len(saida.getvalue().splitlines()) == 2


def test_consulta_respeita_periodo_troca_de_email_e_anota_quem_viu(app_engine: Engine) -> None:
    with Session(app_engine) as db:
        p, vizinho = criar_pessoa(db), criar_pessoa(db)
        _gravar(db, user_id=p.user_id, email="antigo@exemplo.test", quando=T0 - timedelta(days=2), sessao_id=1)
        _gravar(db, user_id=p.user_id, email=p.email, quando=T0, sessao_id=2)
        _gravar(db, user_id=vizinho.user_id, email=vizinho.email, quando=T0, sessao_id=3, ip="198.51.100.9")
        db.commit()
    base = ["consultar-acessos", "--email", p.email, "--responsavel", "Pessoa Um", "--motivo", "Processo 123"]

    saida = io.StringIO()
    assert cli.main(base, saida=saida, motor=app_engine) == 0
    linhas = list(csv.DictReader(io.StringIO(saida.getvalue()), delimiter=";"))
    assert [(x["sessao"], x["email_confere"]) for x in linhas] == [("1", "nao"), ("2", "sim")]
    assert linhas[1]["ip"] == "203.0.113.7" and linhas[1]["porta"] == "40001"
    assert "198.51.100.9" not in saida.getvalue()

    saida = io.StringIO()
    assert cli.main([*base, "--de", "2026-12-24", "--ate", "2026-12-24"], saida=saida, motor=app_engine) == 0
    assert len(saida.getvalue().splitlines()) == 2
    with Session(app_engine) as db:
        vistas = db.scalars(select(AccessRecordView).order_by(AccessRecordView.id)).all()
        assert [(v.viewed_by, v.reason, v.row_count) for v in vistas] == [
            ("Pessoa Um", "Processo 123", 2), ("Pessoa Um", "Processo 123", 1)]
        assert vistas[0].email_hash == hash_email(p.email) and vistas[0].duration_ms >= 0
        assert vistas[1].period_to == datetime(2026, 12, 25, tzinfo=UTC)
        assert p.email not in str(db.execute(text("SELECT * FROM access_record_views")).all())


@pytest.mark.parametrize("extra", [
    ["--responsavel", " ", "--motivo", "Processo 123"],
    ["--responsavel", "Pessoa Um", "--motivo", "x"],
    ["--responsavel", "Pessoa Um", "--motivo", "Processo 123", "--de", "2026-12-25", "--ate", "2026-12-24"],
])
def test_consulta_sem_responsavel_motivo_ou_periodo_certo_nao_sai(app_engine: Engine, extra: list[str]) -> None:
    saida = io.StringIO()
    assert cli.main(["consultar-acessos", "--email", "a@exemplo.test", *extra], saida=saida, motor=app_engine) == 1
    assert saida.getvalue() == ""
    with Session(app_engine) as db:
        assert db.scalar(select(func.count()).select_from(AccessRecordView)) == 0


def test_copia_dos_dados_traz_so_os_proprios_acessos(app_engine: Engine) -> None:
    rota_conta.zerar_limites()
    a = cliente_logado(create_app(), app_engine)
    b = cliente_logado(create_app(), app_engine, workspace_id=a.workspace_id, papel="analista")
    with Session(app_engine) as db:
        _gravar(db, user_id=b.pessoa.user_id, email=b.pessoa.email, quando=T0, ip="198.51.100.9", sessao_id=99)
        db.commit()
    with a.cliente as c:
        r = c.get("/api/v1/conta/exportar")
    assert r.status_code == 200, r.text
    texto = zipfile.ZipFile(io.BytesIO(r.content)).read("acessos.csv").decode("utf-8-sig")
    linhas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    assert linhas[0] == ["primeiro_uso_em", "ultimo_uso_em", "ip", "porta"]
    assert len(linhas) == 2 and "198.51.100.9" not in texto


def test_0022_ida_e_volta(owner_engine: Engine) -> None:
    def tabelas() -> set[str]:
        with owner_engine.connect() as conn:
            return set(conn.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")))

    novas = {"access_records", "access_record_views"}
    try:
        alembic_downgrade("0021")
        assert not novas & tabelas()
        alembic_upgrade("0022")
        assert novas <= tabelas()
    finally:
        alembic_upgrade("head")
