"""Vida da demonstração: último acesso, avisos 15 e 1 dia antes e apagar após 180 dias sem acesso.

Dados sintéticos; e-mails @exemplo.test. UPLOAD_DIR é a pasta temporária da sessão (conftest).
"""

from __future__ import annotations

import io
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app import cli
from app.models import EmailOutbox, Material, Movement, User, UserSession, Workspace
from app.services import demonstracao
from app.services.autenticacao import agora_utc, criar_sessao
from tests.sessao_teste import COOKIE, criar_espaco, criar_pessoa, vincular

AGORA = datetime(2026, 12, 10, 13, 0, tzinfo=agora_utc().tzinfo)


def _demo(engine: Engine, *, plano: str = "demonstracao", dias_parado: int = 0, outro_espaco: bool = False,
          membro_extra: bool = False) -> tuple[int, int]:
    """Espaço com uma posição, um movimento e arquivos no disco. Devolve (workspace_id, user_id)."""
    with Session(engine) as db:
        wid = criar_espaco(db, "Demonstração de Ana", plano)
        p = criar_pessoa(db, nome="Ana Teste")
        vincular(db, wid, p.user_id, "dono")
        if outro_espaco:
            vincular(db, criar_espaco(db, "Outro"), p.user_id, "analista")
        if membro_extra:
            vincular(db, wid, criar_pessoa(db).user_id, "leitura")
        m = Material(workspace_id=wid, code="000001", location="1001", short_description="Peça", unit="UN")
        db.add(m)
        db.flush()
        db.add(Movement(workspace_id=wid, material_id=m.id, occurred_on=date(2026, 1, 1), direction="OUT",
                        quantity=Decimal(1), source="teste"))
        db.execute(update(Workspace).where(Workspace.id == wid)
                   .values(last_access_at=AGORA - timedelta(days=dias_parado)))
        db.commit()
    raiz = Path(os.environ["UPLOAD_DIR"])
    for chave in (f"{wid}/1/foto.webp", f"importacoes/{wid}/planilha.csv"):
        (raiz / chave).parent.mkdir(parents=True, exist_ok=True)
        (raiz / chave).write_bytes(b"x")
    return wid, p.user_id


def _limpar(engine: Engine, agora: datetime) -> demonstracao.Resultado:
    return demonstracao.limpar_demonstracoes(lambda: Session(engine), Path(os.environ["UPLOAD_DIR"]), agora=agora)


def _estado(engine: Engine, wid: int) -> tuple[int, int] | None:
    with Session(engine) as db:
        ws = db.get(Workspace, wid)
        return None if ws is None else (ws.demo_warnings_sent, db.scalar(
            select(func.count()).select_from(EmailOutbox).where(EmailOutbox.kind == "demo_aviso")))


def test_avisa_15_e_1_dia_antes_e_apaga_aos_180(app_engine: Engine, owner_engine: Engine) -> None:
    wid, uid = _demo(app_engine, dias_parado=164)
    assert _limpar(app_engine, AGORA).avisos == 0 and _estado(app_engine, wid) == (0, 0)
    assert _limpar(app_engine, AGORA + timedelta(days=1)).avisos == 1  # 165 dias: 1º aviso
    assert _estado(app_engine, wid) == (1, 1)
    assert _limpar(app_engine, AGORA + timedelta(days=2)).avisos == 0  # não repete
    assert _limpar(app_engine, AGORA + timedelta(days=15)).avisos == 1  # 179 dias: 2º aviso
    assert _estado(app_engine, wid) == (2, 2)
    with Session(owner_engine) as db:
        aviso = db.scalars(select(EmailOutbox).where(EmailOutbox.kind == "demo_aviso")
                           .order_by(EmailOutbox.id.desc())).first()
        assert aviso.payload["apagar_em"] == (AGORA - timedelta(days=164) + timedelta(days=180)).isoformat()
    r = _limpar(app_engine, AGORA + timedelta(days=16))  # 180 dias
    assert r.apagados == [wid] and r.contas_apagadas == 1
    raiz = Path(os.environ["UPLOAD_DIR"])
    assert not (raiz / str(wid)).exists() and not (raiz / "importacoes" / str(wid)).exists()
    with Session(owner_engine) as db:
        assert db.get(Workspace, wid) is None and db.get(User, uid) is None
        for tabela in ("materials", "movements", "workspace_members"):
            assert db.execute(text(f"SELECT count(*) FROM {tabela} WHERE workspace_id = :w"),
                              {"w": wid}).scalar_one() == 0
        apagada = db.scalars(select(EmailOutbox).where(EmailOutbox.kind == "demo_apagada")).one()
        assert apagada.user_id is None and apagada.payload["espaco"] == "Demonstração de Ana"


def test_quem_ja_passou_dos_180_recebe_os_dois_avisos_antes(app_engine: Engine) -> None:
    """Demonstração antiga (ex.: logo depois do deploy): nunca apaga sem os dois avisos e 20 h."""
    wid, _ = _demo(app_engine, dias_parado=400)
    assert _limpar(app_engine, AGORA).avisos == 1
    assert _limpar(app_engine, AGORA + timedelta(hours=1)).avisos == 1
    assert _limpar(app_engine, AGORA + timedelta(hours=2)).apagados == []  # menos de 20 h do último aviso
    assert _limpar(app_engine, AGORA + timedelta(hours=21)).apagados == [wid]


def test_entrar_zera_o_prazo(app_engine: Engine) -> None:
    wid, uid = _demo(app_engine, dias_parado=170)
    _limpar(app_engine, AGORA)
    assert _estado(app_engine, wid) == (1, 1)
    with Session(app_engine) as db:
        demonstracao.registrar_acesso(db, wid, agora=AGORA + timedelta(minutes=5))
        db.commit()
        ws = db.get(Workspace, wid)
        assert ws.demo_warnings_sent == 0 and ws.demo_warned_at is None
    assert _limpar(app_engine, AGORA + timedelta(days=100)).avisos == 0


def test_registrar_acesso_no_maximo_uma_vez_por_hora(app_engine: Engine) -> None:
    wid, _ = _demo(app_engine)
    with Session(app_engine) as db:
        demonstracao.registrar_acesso(db, wid, agora=AGORA + timedelta(minutes=30))
        db.commit()
        assert db.get(Workspace, wid).last_access_at == AGORA
        demonstracao.registrar_acesso(db, wid, agora=AGORA + timedelta(minutes=61))
        db.commit()
        db.expire_all()
        assert db.get(Workspace, wid).last_access_at == AGORA + timedelta(minutes=61)


def test_pedido_no_espaco_grava_o_acesso(app_engine: Engine) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app
    wid, uid = _demo(app_engine, dias_parado=10)
    with Session(app_engine) as db:
        token, _ = criar_sessao(db, uid, persistente=False, workspace_id=wid, agora=agora_utc())
        db.commit()
    with TestClient(create_app()) as c:
        c.cookies.set(COOKIE, token)
        assert c.get("/api/v1/me").status_code == 200
    with Session(app_engine) as db:
        assert agora_utc() - db.get(Workspace, wid).last_access_at < timedelta(minutes=1)


def test_plano_pago_nunca_e_tocado(app_engine: Engine) -> None:
    ativo, _ = _demo(app_engine, plano="ativo", dias_parado=900)
    leitura, _ = _demo(app_engine, plano="somente_leitura", dias_parado=900)
    for dias in (0, 1, 2):
        r = _limpar(app_engine, AGORA + timedelta(days=dias))
        assert r.avisos == 0 and r.apagados == []
    with Session(app_engine) as db:
        assert db.get(Workspace, ativo) is not None and db.get(Workspace, leitura) is not None
    assert (Path(os.environ["UPLOAD_DIR"]) / "importacoes" / str(ativo) / "planilha.csv").exists()


def test_conta_com_outro_espaco_fica(app_engine: Engine) -> None:
    wid, uid = _demo(app_engine, dias_parado=300, outro_espaco=True, membro_extra=True)
    for horas in (0, 1, 22):
        _limpar(app_engine, AGORA + timedelta(hours=horas))
    with Session(app_engine) as db:
        assert db.get(Workspace, wid) is None
        assert db.get(User, uid) is not None  # é analista em outro espaço
        assert db.scalar(select(func.count()).select_from(User)) == 1  # o membro extra (só esta demo) saiu
        assert db.scalar(select(func.count()).select_from(UserSession)) == 0


def test_espaco_novo_sem_acesso_usa_a_data_de_criacao(app_engine: Engine) -> None:
    with Session(app_engine) as db:
        wid = criar_espaco(db, "Demo sem acesso", "demonstracao")
        db.execute(update(Workspace).where(Workspace.id == wid).values(created_at=AGORA - timedelta(days=170)))
        db.commit()
    assert _limpar(app_engine, AGORA).avisos == 1  # sem dono: nenhum e-mail, mas o estágio avança
    assert _estado(app_engine, wid) == (1, 0)


def test_comando_limpar_demos(app_engine: Engine) -> None:
    _demo(app_engine, dias_parado=170)
    saida = io.StringIO()
    assert cli.main(["limpar-demos"], saida=saida, motor=app_engine) == 0
    assert "1 aviso(s) na fila, 0 apagada(s)" in saida.getvalue()


def test_apagar_arquivos_nunca_sai_do_upload_dir(tmp_path: Path) -> None:
    (tmp_path / "importacoes").mkdir()
    fora = tmp_path.parent / "nao-apagar"
    fora.mkdir(exist_ok=True)
    with pytest.raises((TypeError, ValueError)):
        demonstracao.apagar_arquivos(tmp_path, "../nao-apagar")  # type: ignore[arg-type]
    assert fora.exists()
