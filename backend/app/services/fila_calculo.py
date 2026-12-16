"""Fila de recálculo da Visão geral no Postgres (tabela ``calculo_fila``, migração 0011).

Por que (16/12/2026): o recálculo de um espaço grande (15,6 mil posições) leva ~80 s de CPU e
~0,3 GB. Dentro da API (1 processo, 1 GB) vários ao mesmo tempo derrubavam o site, e a tarefa em
segundo plano se perdia quando o processo caía. Com a fila, a API só anota o pedido e o serviço
"calculo" (app/calculo/worker.py) calcula um espaço por vez, com a própria memória. Mesmo desenho
da fila de e-mail (app/correio/fila.py): nada novo para instalar, vigiar ou fazer backup.

Uma linha por (espaço, tipo). Estados: pendente → calculando → pronto | falhou.
- Pedir de novo enquanto está pendente não muda o lugar na fila (só a versão pedida).
- Enquanto calcula, pedidos novos não mexem na linha: quando termina, o próximo GET vê que a
  leitura da versão atual não existe e pede de novo.
- Falhou (exceção) ou o serviço morreu no meio (ex.: falta de memória): tenta de novo em 1 e 5
  min, no máximo 3 tentativas; depois, ``falhou``. Um pedido novo só reabre ``falhou`` com dados
  novos ou depois de 30 min (sem laço infinito de falhas). Repetir é seguro: o cálculo só lê os
  dados e grava o cache da Visão geral, que é refeito igual (não é escrita incerta, regra 7).
- Morreu no meio = linha ``calculando`` sem ninguém segurando a trava da Visão geral daquele
  espaço (``pg_advisory_xact_lock`` de ``visao_geral.obter``: a conexão caiu, a trava soltou).

Nenhuma função daqui faz commit: quem chama faz.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import CalculoFila

TIPO = "visao_geral"
MAX_TENTATIVAS = 3
ESPERAS = (timedelta(minutes=1), timedelta(minutes=5))
# "calculando" mais novo que isto não é conferido (entre pegar e travar há um instante sem trava).
CARENCIA = timedelta(minutes=1)
REABRIR_FALHA_APOS = timedelta(minutes=30)


@dataclass(frozen=True)
class Situacao:
    estado: str | None  # None = sem pedido
    a_frente: int = 0  # pedidos que serão calculados antes deste
    iniciado_em: datetime | None = None  # quando o cálculo começou (só "calculando")


def enfileirar(db: Session, workspace_id: int, versao: int, *, agora: datetime) -> None:
    """Pede o recálculo da versão ``versao`` dos dados do espaço."""
    db.execute(insert(CalculoFila).values(
        workspace_id=workspace_id, kind=TIPO, status="pendente", data_version=versao, attempts=0,
        requested_at=agora, next_attempt_at=agora,
    ).on_conflict_do_nothing(index_elements=["workspace_id", "kind"]))
    da_linha = and_(CalculoFila.workspace_id == workspace_id, CalculoFila.kind == TIPO)
    reabrir = or_(
        CalculoFila.status == "pronto",
        and_(CalculoFila.status == "falhou",
             or_(CalculoFila.data_version != versao, CalculoFila.finished_at < agora - REABRIR_FALHA_APOS)),
    )
    db.execute(update(CalculoFila).where(da_linha, reabrir).values(
        status="pendente", data_version=versao, attempts=0, requested_at=agora, next_attempt_at=agora,
        started_at=None, finished_at=None, last_error=None))
    db.execute(update(CalculoFila).where(da_linha, CalculoFila.status == "pendente",
                                         CalculoFila.data_version < versao).values(data_version=versao))


def situacao(db: Session, workspace_id: int) -> Situacao:
    linha = db.scalar(select(CalculoFila).where(CalculoFila.workspace_id == workspace_id, CalculoFila.kind == TIPO))
    if linha is None:
        return Situacao(None)
    if linha.status != "pendente":
        return Situacao(linha.status, iniciado_em=linha.started_at if linha.status == "calculando" else None)
    # Só a contagem de pedidos de outros espaços: nenhum dado deles sai daqui.
    a_frente = db.scalar(select(func.count()).select_from(CalculoFila).where(
        CalculoFila.workspace_id != workspace_id,
        or_(CalculoFila.status == "calculando",
            and_(CalculoFila.status == "pendente", CalculoFila.requested_at < linha.requested_at)))) or 0
    return Situacao("pendente", a_frente)


def pegar(db: Session, *, agora: datetime) -> CalculoFila | None:
    """O pedido mais antigo pronto para rodar, já marcado "calculando" (o serviço faz o commit)."""
    linha = db.scalar(select(CalculoFila).where(CalculoFila.status == "pendente",
                                                CalculoFila.next_attempt_at <= agora)
                      .order_by(CalculoFila.requested_at, CalculoFila.id).limit(1)
                      .with_for_update(skip_locked=True))
    if linha is None:
        return None
    linha.status = "calculando"
    linha.attempts += 1
    linha.started_at = agora
    linha.finished_at = None
    return linha


def concluir(linha: CalculoFila, *, agora: datetime, duracao_ms: int) -> None:
    linha.status = "pronto"
    linha.finished_at = agora
    linha.duration_ms = duracao_ms
    linha.last_error = None


def falhar(linha: CalculoFila, erro: str, *, agora: datetime) -> bool:
    """Registra a falha. Devolve True se vai tentar de novo."""
    linha.last_error = erro[:80]
    if linha.attempts >= MAX_TENTATIVAS:
        linha.status = "falhou"
        linha.finished_at = agora
        return False
    linha.status = "pendente"
    linha.next_attempt_at = agora + ESPERAS[min(linha.attempts, len(ESPERAS)) - 1]
    return True


def recuperar_interrompidos(db: Session, trava: int, *, agora: datetime) -> list[tuple[int, bool]]:
    """Pedidos "calculando" que ninguém está calculando (o serviço morreu no meio) viram falha.
    Devolve [(workspace_id, vai_tentar)]."""
    candidatos = db.scalars(select(CalculoFila).where(CalculoFila.status == "calculando",
                                                      CalculoFila.started_at < agora - CARENCIA)
                            .with_for_update(skip_locked=True)).all()
    out = []
    for linha in candidatos:
        # Conseguiu a trava = ninguém está calculando este espaço. Solta no commit de quem chamou.
        if db.scalar(select(func.pg_try_advisory_xact_lock(trava, linha.workspace_id))):
            out.append((linha.workspace_id, falhar(linha, "interrompido", agora=agora)))
    return out
