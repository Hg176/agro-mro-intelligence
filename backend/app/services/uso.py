"""Uso do sistema: o que é contado e a tela Uso do painel da equipe (migração 0023).

Feito em casa, sem Google Analytics, sem cookie novo e sem IP (24/12/2026: a Política de privacidade
descreve esta contagem própria e não admite cookie novo nem ferramenta de terceiros).

O que é contado:
- **Dia de uso** (``usage_days``): a pessoa logada usou o sistema naquele dia (horário de Cuiabá).
  Grava no login e quando a sessão renova (``app/api/deps.py``, no máximo a cada 5 minutos).
- **Tela aberta** (``screen_views_daily``): o app avisa a cada troca de tela (``POST /uso/tela``).
  Só o total por tela e por dia, sem dizer quem abriu.
- **Visita** (``site_visits_daily``): a landing e a página de criar conta avisam ao abrir
  (``POST /uso/visita``, sem login). Só o total por dia: sem cookie não dá para separar pessoas.

As contas da equipe não são contadas (nem gravadas, nem somadas). Tudo é guardado 13 meses e o
``limpar-demos`` apaga o resto, 1 vez por dia. Nenhuma função faz commit.

"Online agora" (migração 0024): a aba do app aberta e visível avisa a cada 30 segundos
(``POST /uso/presenca``), que grava ``user_sessions.presence_at``. Online = sinal nos últimos 2 minutos
(ou a sessão renovou nesse tempo, para quem acabou de entrar). O sinal não renova a sessão nem conta
como uso: aba esquecida aberta não segura a sessão viva nem vira dia de uso.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Date, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import ScreenViewDay, SiteVisitDay, Subscription, UsageDay, User, UserSession, Workspace
from app.models import WorkspaceMember
from app.services.importacao import iso_utc
from app.services.painel import _contas, _nome, _tem_equipe, duracao

GUARDAR = timedelta(days=400)  # 13 meses: dá para comparar com o mesmo mês do ano anterior
ONLINE = timedelta(minutes=2)
PRESENCA_MINIMA = timedelta(seconds=20)  # sinais mais próximos que isso não gravam de novo
PAROU = timedelta(days=14)
JANELA_DIAS = 30
MAXIMO_NA_LISTA = 50

# Chave que o front manda → nome na tela. Chave fora da lista é recusada (422).
TELAS: dict[str, str] = {
    "visao_geral": "Visão geral",
    "materiais": "Materiais",
    "ficha_material": "Ficha do material",
    "analise_material": "Analisar material",
    "planejamento": "Planejamento",
    "importar": "Importar dados",
    "saude_dados": "Saúde dos dados",
    "regras": "Regras e letras",
    "tipos_movimento": "Tipos de movimento",
    "nivel_servico": "Nível de serviço",
    "tmer": "Matriz TMER",
    "casos_controle": "Casos de controle",
    "academia": "Academia",
    "aula": "Aula da Academia",
    "suporte": "Suporte",
    "plano": "Seu plano",
    "conta": "Minha conta",
}
PAGINAS: dict[str, str] = {"landing": "Página inicial", "criar_conta": "Criar conta"}


def dia_local(agora: datetime, fuso: ZoneInfo) -> date:
    return agora.astimezone(fuso).date()


def _inicio_do_dia(dia: date, fuso: ZoneInfo) -> datetime:
    return datetime.combine(dia, time.min, tzinfo=fuso).astimezone(UTC)


# --- gravar ---------------------------------------------------------------------------------------

def registrar_dia(db: Session, user_id: int, *, agora: datetime, fuso: ZoneInfo) -> None:
    """A pessoa usou hoje. Repetir no mesmo dia não faz nada."""
    db.execute(insert(UsageDay).values(user_id=user_id, day=dia_local(agora, fuso))
               .on_conflict_do_nothing(index_elements=["user_id", "day"]))


def _somar(db: Session, modelo: type[ScreenViewDay] | type[SiteVisitDay], coluna: str, chave: str, *,
           agora: datetime, fuso: ZoneInfo) -> None:
    novo = insert(modelo).values({"day": dia_local(agora, fuso), coluna: chave, "views": 1})
    db.execute(novo.on_conflict_do_update(index_elements=["day", coluna],
                                          set_={"views": modelo.views + 1}))


def contar_tela(db: Session, tela: str, *, agora: datetime, fuso: ZoneInfo) -> None:
    if tela not in TELAS:
        raise ValueError(tela)
    _somar(db, ScreenViewDay, "screen", tela, agora=agora, fuso=fuso)


def contar_visita(db: Session, pagina: str, *, agora: datetime, fuso: ZoneInfo) -> None:
    if pagina not in PAGINAS:
        raise ValueError(pagina)
    _somar(db, SiteVisitDay, "page", pagina, agora=agora, fuso=fuso)


def marcar_presenca(db: Session, sessao: UserSession, *, agora: datetime) -> bool:
    """A aba está aberta e visível. True se gravou (no máximo a cada 20 s por sessão)."""
    if sessao.presence_at is not None and agora - sessao.presence_at < PRESENCA_MINIMA:
        return False
    sessao.presence_at = agora
    return True


def apagar_antigos(db: Session, *, hoje: date) -> int:
    """Diário (limpar-demos): o que passou de 13 meses."""
    limite = hoje - GUARDAR
    total = 0
    for modelo in (UsageDay, ScreenViewDay, SiteVisitDay):
        total += db.execute(delete(modelo).where(modelo.day < limite)).rowcount or 0
    return total


# --- tela Uso -------------------------------------------------------------------------------------

def _online(db: Session, *, agora: datetime) -> list[dict[str, Any]]:
    """Quem tem sessão viva com sinal (ou renovação) nos últimos 2 minutos. Uma linha por pessoa: a
    sessão mais recente dela."""
    visto_em = func.greatest(UserSession.presence_at, UserSession.last_seen_at)  # NULL é ignorado
    linhas = db.execute(
        select(UserSession.user_id, User.name, UserSession.workspace_id, Workspace.plan_state, visto_em)
        .join(User, User.id == UserSession.user_id)
        .outerjoin(Workspace, Workspace.id == UserSession.workspace_id)
        .where(visto_em >= agora - ONLINE, UserSession.revoked_at.is_(None),
               UserSession.idle_expires_at > agora, UserSession.absolute_expires_at > agora,
               User.is_staff.is_(False), User.is_active.is_(True))
        .order_by(visto_em.desc())).all()
    vistos: dict[int, dict[str, Any]] = {}
    for user_id, nome, ws_id, plano, visto in linhas:
        if user_id not in vistos:
            vistos[user_id] = {"conta_id": ws_id, "nome": nome, "plano": plano, "visto_em": iso_utc(visto),
                               "visto_ha": duracao(agora - visto)}
    return list(vistos.values())


def _ativos(db: Session, desde: date) -> int:
    return db.scalar(select(func.count(func.distinct(UsageDay.user_id)))
                     .join(User, User.id == UsageDay.user_id)
                     .where(UsageDay.day >= desde, User.is_staff.is_(False))) or 0


def _por_dia(db: Session, inicio: date, hoje: date) -> list[dict[str, Any]]:
    contagem = dict(db.execute(
        select(UsageDay.day, func.count()).join(User, User.id == UsageDay.user_id)
        .where(UsageDay.day >= inicio, User.is_staff.is_(False)).group_by(UsageDay.day)).tuples().all())
    dias = [inicio + timedelta(days=n) for n in range((hoje - inicio).days + 1)]
    return [{"dia": d.isoformat(), "ativos": contagem.get(d, 0)} for d in dias]


def _telas(db: Session, inicio: date) -> list[dict[str, Any]]:
    linhas = db.execute(select(ScreenViewDay.screen, func.sum(ScreenViewDay.views))
                        .where(ScreenViewDay.day >= inicio).group_by(ScreenViewDay.screen)).tuples().all()
    total = sum(int(v) for _, v in linhas)
    itens = sorted(((t, int(v)) for t, v in linhas if t in TELAS), key=lambda p: (-p[1], TELAS[p[0]]))
    return [{"tela": t, "nome": TELAS[t], "aberturas": v,
             # Fração de 0 a 1, com 3 casas (o front formata); sem abertura nenhuma, não há lista.
             "fracao": f"{v / total:.3f}"} for t, v in itens]


def _pararam(db: Session, *, agora: datetime) -> tuple[list[dict[str, Any]], int]:
    """Assinantes e demonstrações sem acesso há mais de 14 dias. O que parou há menos tempo vem primeiro:
    é quem ainda dá para chamar de volta."""
    ultimo = func.coalesce(Workspace.last_access_at, Workspace.created_at)
    condicoes = (Workspace.plan_state.in_(("ativo", "demonstracao")), ultimo < agora - PAROU, ~_tem_equipe(),
                 select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == Workspace.id).exists())
    total = db.scalar(select(func.count(Workspace.id)).where(*condicoes)) or 0
    contas = db.execute(_contas(Workspace, User).where(*condicoes)
                        .order_by(ultimo.desc(), Workspace.id.desc()).limit(MAXIMO_NA_LISTA)).all()
    itens = []
    for ws, dono in contas:
        visto = ws.last_access_at or ws.created_at
        itens.append({"conta_id": ws.id, "nome": _nome(ws, dono), "email": dono.email if dono else None,
                      "plano": ws.plan_state, "ultimo_acesso": iso_utc(visto),
                      "parado_ha": duracao(agora - visto)})
    return itens, total


def _funil(db: Session, inicio: date, *, fuso: ZoneInfo) -> dict[str, int]:
    visitas = dict(db.execute(select(SiteVisitDay.page, func.sum(SiteVisitDay.views))
                              .where(SiteVisitDay.day >= inicio).group_by(SiteVisitDay.page)).tuples().all())
    com_gente = select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == Workspace.id).exists()
    novas = db.scalar(select(func.count(Workspace.id)).where(
        Workspace.created_at >= _inicio_do_dia(inicio, fuso), com_gente, ~_tem_equipe())) or 0
    # A primeira fatura paga de cada conta caiu no período (o mesmo "assinou" da tela Números).
    primeira = (select(Subscription.workspace_id, func.min(Subscription.first_paid_at).label("dia"))
                .where(Subscription.first_paid_at.is_not(None)).group_by(Subscription.workspace_id).subquery())
    assinaram = db.scalar(select(func.count()).select_from(primeira)
                          .join(Workspace, Workspace.id == primeira.c.workspace_id)
                          .where(primeira.c.dia.cast(Date) >= inicio, ~_tem_equipe())) or 0
    return {"visitas_landing": int(visitas.get("landing", 0)),
            "visitas_criar_conta": int(visitas.get("criar_conta", 0)),
            "contas_novas": novas, "assinaram": assinaram}


def resumo(db: Session, *, agora: datetime, fuso: ZoneInfo) -> dict[str, Any]:
    hoje = dia_local(agora, fuso)
    inicio = hoje - timedelta(days=JANELA_DIAS - 1)
    online = _online(db, agora=agora)
    pararam, total_pararam = _pararam(db, agora=agora)
    return {
        "online": {"total": len(online), "minutos": int(ONLINE.total_seconds() // 60),
                   "pessoas": online[:MAXIMO_NA_LISTA]},
        "ativos": {"hoje": _ativos(db, hoje), "dias_7": _ativos(db, hoje - timedelta(days=6)),
                   "dias_30": _ativos(db, inicio)},
        "por_dia": _por_dia(db, inicio, hoje),
        "telas": _telas(db, inicio),
        "pararam": {"itens": pararam, "total": total_pararam, "dias": PAROU.days},
        "funil": _funil(db, inicio, fuso=fuso),
        "janela_dias": JANELA_DIAS,
        "desde": inicio.isoformat(),
    }
