"""Sessões encerradas somem 30 dias depois do fim (rotina diária limpar-demos)."""

from __future__ import annotations

import io
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app import cli
from app.models import AccessRecord, StaffAccessToken, UserSession
from app.services import autenticacao as auth
from app.services import registros_acesso
from app.services.autenticacao import GUARDAR_ENCERRADAS, agora_utc, hash_token
from tests.sessao_teste import criar_pessoa

MINUTO = timedelta(minutes=1)


def _abrir(db: Session, user_id: int, *, em: datetime, persistente: bool = False,
           saiu_em: datetime | None = None) -> int:
    _, sessao = auth.criar_sessao(db, user_id, persistente=persistente, workspace_id=None, agora=em)
    sessao.revoked_at = saiu_em
    db.flush()
    return sessao.id


def _ids(db: Session) -> set[int]:
    return set(db.scalars(select(UserSession.id)))


def test_apaga_so_o_que_terminou_ha_mais_de_30_dias(app_engine: Engine) -> None:
    agora = agora_utc()
    limite = agora - GUARDAR_ENCERRADAS
    with Session(app_engine) as db:
        p = criar_pessoa(db)
        saiu_antes = _abrir(db, p.user_id, em=limite - timedelta(hours=1), saiu_em=limite - MINUTO)
        saiu_depois = _abrir(db, p.user_id, em=limite - timedelta(hours=1), saiu_em=limite + MINUTO)
        # Nunca clicou em sair: o fim é o prazo de 12 h sem uso.
        venceu_antes = _abrir(db, p.user_id, em=limite - auth.OCIOSA_NORMAL - MINUTO)
        venceu_depois = _abrir(db, p.user_id, em=limite - auth.OCIOSA_NORMAL + MINUTO)
        # Saiu há pouco de uma sessão que já tinha vencido há muito: vale o fim mais antigo.
        saiu_ja_vencida = _abrir(db, p.user_id, em=limite - timedelta(days=5), saiu_em=agora)
        # Aberta há 29 dias com "manter conectado" e usada hoje: continua.
        aberta = _abrir(db, p.user_id, em=agora - timedelta(days=29), persistente=True)
        sessao = db.get(UserSession, aberta)
        assert sessao is not None and auth.renovar(sessao, agora=agora)
        nova = _abrir(db, p.user_id, em=agora)
        db.commit()

        assert auth.apagar_sessoes_encerradas(db, agora=agora) == 3
        db.commit()
        assert _ids(db) == {saiu_depois, venceu_depois, aberta, nova}
        assert not {saiu_antes, venceu_antes, saiu_ja_vencida} & _ids(db)
        assert auth.apagar_sessoes_encerradas(db, agora=agora) == 0


def test_rotina_diaria_apaga_e_mantem_o_registro_de_acesso(app_engine: Engine) -> None:
    antes = agora_utc() - GUARDAR_ENCERRADAS - timedelta(days=1)
    with Session(app_engine) as db:
        p = criar_pessoa(db)
        velha = _abrir(db, p.user_id, em=antes, saiu_em=antes)
        aberta = _abrir(db, p.user_id, em=agora_utc())
        assert registros_acesso.registrar(db, sessao_id=velha, user_id=p.user_id, email=p.email, ip="203.0.113.7",
                                          porta=40001, agora=antes)
        # Link antigo do painel da equipe preso à sessão: vai junto (cascata), sem travar a limpeza.
        db.add(StaffAccessToken(token_hash=hash_token("teste"), user_id=p.user_id, session_id=velha, created_at=antes,
                                expires_at=antes))
        db.commit()
    saida = io.StringIO()
    assert cli.main(["limpar-demos"], saida=saida, motor=app_engine) == 0
    assert "Sessões encerradas há mais de 30 dias apagadas: 1." in saida.getvalue()
    with Session(app_engine) as db:
        assert _ids(db) == {aberta}
        assert db.scalar(select(func.count()).select_from(StaffAccessToken)) == 0
        assert db.scalar(select(AccessRecord.session_ref)) == velha
