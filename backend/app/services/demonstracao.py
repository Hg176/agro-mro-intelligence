"""Vida do espaço de demonstração (Hugo e Sander, 10/12/2026).

- Último acesso: cada pedido de um membro dentro do espaço grava ``workspaces.last_access_at``
  (no máximo 1 vez por hora) e zera os avisos. Basta entrar uma vez para zerar o prazo.
- Sem acesso há 165 dias: e-mail "sua demonstração será apagada em 15 dias" aos donos.
  Há 179 dias: o aviso de 1 dia. Há 180 dias (e ao menos 20 h depois do último aviso, para o
  e-mail ter chance de chegar): o espaço é apagado com tudo o que tem (dados, cargas, arquivos,
  fotos), e cada membro que não tem outro espaço tem a conta apagada também. Os donos recebem o
  e-mail "sua demonstração foi apagada".
- Só espaços em ``demonstracao``. Plano pago (ativo ou somente leitura) nunca é tocado aqui.

``limpar_demonstracoes`` roda 1 vez por dia (comando ``python -m app.cli limpar-demos``, timer
na VPS). Cada espaço é apagado na sua própria transação; uma falha em um não para os outros.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import Table, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.correio import fila
from app.db.base import Base
from app.models import ClosedAccount, Subscription, User, Workspace, WorkspaceMember
from app.services.cobranca import guardar_pagamentos, tem_assinatura_aberta

LOG = logging.getLogger("agro_mro.demonstracao")

PRAZO = timedelta(days=180)
AVISOS = (timedelta(days=15), timedelta(days=1))  # antes do PRAZO: 1º e 2º aviso
INTERVALO_MINIMO = timedelta(hours=20)  # entre o último aviso e o apagamento
REGISTRO_ACESSO = timedelta(hours=1)
PASTAS_DO_ESPACO = ("{ws}", "importacoes/{ws}")  # fotos e arquivos de importação no UPLOAD_DIR


def registrar_acesso(db: Session, workspace_id: int, *, agora: datetime) -> None:
    """Uma escrita no máximo por hora por espaço. Não faz commit."""
    db.execute(update(Workspace)
               .where(Workspace.id == workspace_id,
                      or_(Workspace.last_access_at.is_(None), Workspace.last_access_at < agora - REGISTRO_ACESSO))
               .values(last_access_at=agora, demo_warnings_sent=0, demo_warned_at=None))


def ultimo_acesso(ws: Workspace) -> datetime:
    return ws.last_access_at or ws.created_at


def data_de_apagar(ws: Workspace) -> datetime:
    return ultimo_acesso(ws) + PRAZO


def _donos(db: Session, workspace_id: int) -> list[User]:
    return list(db.scalars(select(User).join(WorkspaceMember, WorkspaceMember.user_id == User.id)
                           .where(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.role == "dono",
                                  User.is_active.is_(True))))


def _avisar(db: Session, ws: Workspace, numero: int, *, agora: datetime) -> None:
    apagar_em = data_de_apagar(ws)
    for dono in _donos(db, ws.id):
        fila.enfileirar(db, tipo="demo_aviso", para=dono.email, user_id=dono.id, agora=agora,
                        dados={"nome": dono.name, "espaco": ws.name, "apagar_em": apagar_em.isoformat()},
                        chave=f"demo_aviso:{ws.id}:{ultimo_acesso(ws).isoformat()}:{numero}",
                        expira_em=apagar_em)
    ws.demo_warnings_sent, ws.demo_warned_at = numero, agora


def _tabelas_do_espaco() -> list[Table]:
    """Tabelas com workspace_id, na ordem certa para apagar (filhas antes das mães)."""
    tabelas = [t for t in Base.metadata.sorted_tables if "workspace_id" in t.c and t.name != "user_sessions"]
    return list(reversed(tabelas))


def _registrar_encerrada(db: Session, ws: Workspace, *, agora: datetime) -> None:
    """Só as datas, sem nada da pessoa: os números do painel continuam certos depois do apagamento
    (services/painel.numeros). Conta da equipe não entra nos números."""
    da_equipe = db.scalar(select(func.count()).select_from(WorkspaceMember).join(
        User, User.id == WorkspaceMember.user_id).where(WorkspaceMember.workspace_id == ws.id, User.is_staff.is_(True)))
    if da_equipe:
        return
    pago, cancelou = db.execute(select(func.min(Subscription.first_paid_at), func.max(Subscription.canceled_at)).where(
        Subscription.workspace_id == ws.id, Subscription.first_paid_at.is_not(None))).one()
    db.execute(insert(ClosedAccount).values(
        account_ref=ws.id, opened_at=ws.created_at, first_paid_on=pago,
        canceled_at=(cancelou or agora) if pago is not None else None, closed_at=agora,
    ).on_conflict_do_nothing(index_elements=["account_ref"]))


def apagar_espaco(db: Session, upload_dir: Path, ws: Workspace, *, agora: datetime, avisar: bool = True,
                  registrar: bool = True) -> int:
    """Apaga o espaço e as contas que ficam sem espaço. Devolve quantas contas foram apagadas.
    Não faz commit. Os arquivos só são apagados depois do commit (``apagar_arquivos``).
    ``avisar=False``: sem o e-mail "sua demonstração foi apagada" (comando ``apagar-espaco``).
    ``registrar=False``: fora dos números do negócio (espaço de teste, comando ``apagar-espaco``)."""
    membros = list(db.scalars(select(WorkspaceMember.user_id).where(WorkspaceMember.workspace_id == ws.id)))
    for dono in (_donos(db, ws.id) if avisar else []):
        fila.enfileirar(db, tipo="demo_apagada", para=dono.email, user_id=None, agora=agora,
                        dados={"nome": dono.name, "espaco": ws.name},
                        chave=f"demo_apagada:{ws.id}", expira_em=agora + timedelta(days=3))
    if registrar:
        _registrar_encerrada(db, ws, agora=agora)
    guardar_pagamentos(db, ws.id, agora=agora)  # faturas pagas ficam 5 anos (decisão de 12/12/2026)
    for tabela in _tabelas_do_espaco():
        db.execute(delete(tabela).where(tabela.c.workspace_id == ws.id))
    sozinhos = [uid for uid in membros if not db.scalar(
        select(func.count()).select_from(WorkspaceMember).where(WorkspaceMember.user_id == uid))]
    if sozinhos:
        db.execute(delete(User).where(User.id.in_(sozinhos)))  # sessões e tokens vão em cascata
    db.execute(delete(Workspace).where(Workspace.id == ws.id))  # sessões no espaço vão em cascata
    return len(sozinhos)


def apagar_arquivos(upload_dir: Path, workspace_id: int) -> None:
    raiz = upload_dir.resolve()
    for modelo in PASTAS_DO_ESPACO:
        pasta = (raiz / modelo.format(ws=int(workspace_id))).resolve()
        if pasta.parent != raiz and pasta.parent.parent != raiz:  # nunca sai do UPLOAD_DIR
            continue
        shutil.rmtree(pasta, ignore_errors=True)


@dataclass
class Resultado:
    avisos: int = 0
    apagados: list[int] = field(default_factory=list)
    contas_apagadas: int = 0
    falhas: int = 0


def limpar_demonstracoes(novo_db, upload_dir: Path, *, agora: datetime, fotos_r2=None) -> Resultado:  # noqa: ANN001
    """``novo_db``: fábrica de Session (cada espaço numa transação). ``fotos_r2``: o
    ArmazenamentoR2 quando FOTOS_ARMAZENAMENTO=r2 (as fotos do espaço saem do bucket também)."""
    resultado = Resultado()
    with novo_db() as db:
        ids = list(db.scalars(select(Workspace.id).where(
            Workspace.plan_state == "demonstracao",
            func.coalesce(Workspace.last_access_at, Workspace.created_at) <= agora - (PRAZO - AVISOS[0]))
            .order_by(Workspace.id)))
    for wid in ids:
        try:
            with novo_db() as db:
                ws = db.scalar(select(Workspace).where(Workspace.id == wid, Workspace.plan_state == "demonstracao")
                               .with_for_update())
                if ws is not None and tem_assinatura_aberta(db, [ws.id]):
                    # Começou a assinar e não pagou: apagar aqui deixaria o Asaas cobrando. Fica
                    # para o suporte (cancelar a assinatura antes).
                    LOG.warning("demonstração com assinatura aberta não apagada workspace_id=%s", ws.id)
                    continue
                if ws is None:
                    continue
                parado = agora - ultimo_acesso(ws)
                apagou = False
                if (parado >= PRAZO and ws.demo_warnings_sent >= len(AVISOS) and ws.demo_warned_at is not None
                        and agora - ws.demo_warned_at >= INTERVALO_MINIMO):
                    resultado.contas_apagadas += apagar_espaco(db, upload_dir, ws, agora=agora)
                    apagou = True
                else:
                    for numero, antes in enumerate(AVISOS, start=1):
                        if ws.demo_warnings_sent < numero and parado >= PRAZO - antes:
                            _avisar(db, ws, numero, agora=agora)
                            resultado.avisos += 1
                            break
                db.commit()
            if apagou:
                apagar_arquivos(upload_dir, wid)
                if fotos_r2 is not None:
                    try:
                        fotos_r2.apagar_espaco(wid)
                    except Exception:  # o banco já foi; o que sobrar no bucket a limpeza de órfãos tira
                        LOG.warning("demonstracao: fotos no R2 não apagadas", extra={"workspace_id": wid})
                resultado.apagados.append(wid)
                LOG.info("demonstracao apagada", extra={"workspace_id": wid})
        except Exception:
            resultado.falhas += 1
            LOG.exception("demonstracao: falha ao limpar", extra={"workspace_id": wid})
    return resultado
