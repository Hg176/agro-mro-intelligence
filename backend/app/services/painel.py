"""O que o painel da equipe mostra (/api/v1/admin, app/api/admin.py). Só leitura.

Atravessa contas de propósito: só o painel, que exige marca de equipe e confirmação, chama daqui.
Nunca lê dado de estoque do cliente (SKU, material, saldo, preço, arquivo): só QUANTOS itens ele tem e
QUANDO foi a última importação (LGPD; combinado com o Hugo em 24/12/2026).

"Conta" é o espaço (1 cliente = 1 espaço). O nome e o e-mail mostrados são os do dono.
Tudo que é cálculo (tempo de espera, dias, percentual, prazo) sai pronto daqui; o front só exibe.
"""

from __future__ import annotations

import shutil
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.orm import Session

from app.correio import fila
from app.models import (
    CalculoFila,
    ClosedAccount,
    EmailOutbox,
    ImportLoad,
    Material,
    MaterialMasterData,
    StaffLog,
    Subscription,
    SubscriptionInvoice,
    SupportTicket,
    User,
    Workspace,
    WorkspaceMember,
)
from app.services import conta as servico_conta
from app.services import suporte
from app.services.cobranca import mais_um_mes
from app.services.importacao import iso_utc
from app.services.importacao_carga import LIMITE_DEMONSTRACAO
from app.services.plano import LIMITE_INTELLIGENCE

POR_PAGINA = 50
PERTO_DE_VENCER = timedelta(days=7)
MESES_NOS_NUMEROS = 6
FILTROS_CLIENTE = ("todos", "demonstracao", "ativo", "somente_leitura", "bloqueado", "exclusao_pedida")
ESTADOS_CHAMADOS = ("aberto", "respondido", "resolvido")

# Saúde: a partir de quando a tela pede atenção.
EMAIL_PARADO = timedelta(minutes=15)
CALCULO_PARADO = timedelta(minutes=30)
FALHAS_RECENTES = timedelta(days=7)
BACKUP_ATRASADO = timedelta(hours=26)  # é diário (06:15 UTC): 24 h + folga
DISCO_CHEIO = Decimal("0.80")

TIPOS_DE_EMAIL = {
    "redefinir_senha": "Redefinir senha", "senha_alterada": "Senha alterada",
    "google_vinculado": "Google ligado", "confirmar_cadastro": "Confirmar cadastro",
    "conta_existente": "Conta já existe", "demo_aviso": "Demonstração perto de ser apagada",
    "demo_apagada": "Demonstração apagada", "confirmar_email": "Confirmar e-mail novo",
    "email_alterado": "E-mail alterado", "exclusao_pedida": "Exclusão pedida",
    "conta_apagada": "Conta apagada", "suporte_equipe": "Aviso de chamado para a equipe",
    "suporte_resposta": "Resposta do suporte", "painel_acesso": "Acesso ao painel",
}


class NaoEncontrado(Exception):
    pass


# --- textos e datas -------------------------------------------------------------------------------

def duracao(delta: timedelta) -> str:
    """Tempo passado em uma palavra só: "agora", "12 min", "3 h", "2 dias". Sempre para baixo."""
    minutos = max(0, int(delta.total_seconds() // 60))
    if minutos < 1:
        return "agora"
    if minutos < 60:
        return f"{minutos} min"
    if minutos < 24 * 60:
        return f"{minutos // 60} h"
    dias = minutos // (24 * 60)
    return "1 dia" if dias == 1 else f"{dias} dias"


def prazo_de_resposta(desde: datetime, fuso: ZoneInfo) -> datetime:
    """"Em até 1 dia útil" (Seu plano, assinatura ativa): a mesma hora do dia útil seguinte. Chegou no
    fim de semana, conta a partir de segunda. Não conhece feriado."""
    local = desde.astimezone(fuso)
    if local.weekday() >= 5:
        local = (local + timedelta(days=7 - local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    local += timedelta(days=1)
    while local.weekday() >= 5:
        local += timedelta(days=1)
    return local.astimezone(UTC)


# --- contas ---------------------------------------------------------------------------------------

def _donos() -> Any:
    """Uma pessoa por conta: o dono; sem dono, o membro mais antigo."""
    return (select(WorkspaceMember.workspace_id, WorkspaceMember.user_id)
            .distinct(WorkspaceMember.workspace_id)
            .order_by(WorkspaceMember.workspace_id, case((WorkspaceMember.role == "dono", 0), else_=1),
                      WorkspaceMember.id).subquery("donos"))


def _contas(*colunas: Any) -> Any:
    donos = _donos()
    return (select(*colunas).select_from(Workspace)
            .outerjoin(donos, donos.c.workspace_id == Workspace.id).outerjoin(User, User.id == donos.c.user_id))


def _tem_equipe() -> Any:
    """A conta é da equipe: algum membro tem a marca. Fica fora dos números do negócio."""
    pessoa = User.__table__.alias("pessoa_equipe")
    return exists(select(WorkspaceMember.id).join(pessoa, pessoa.c.id == WorkspaceMember.user_id)
                  .where(WorkspaceMember.workspace_id == Workspace.id, pessoa.c.is_staff.is_(True)))


def _nome(ws: Workspace, dono: User | None) -> str:
    return dono.name if dono is not None else ws.name


def _assinaturas(db: Session, ids: list[int]) -> dict[int, Subscription]:
    """A assinatura que vale em cada conta: a aberta; sem ela, a última cancelada."""
    achadas: dict[int, Subscription] = {}
    for sub in db.scalars(select(Subscription).where(Subscription.workspace_id.in_(ids)).order_by(Subscription.id)):
        atual = achadas.get(sub.workspace_id)
        if atual is None or atual.status == "cancelada":
            achadas[sub.workspace_id] = sub
    return achadas


def _situacao(sub: Subscription | None, vencidas: set[int]) -> str:
    if sub is None:
        return "sem_assinatura"
    if sub.id in vencidas:
        return "vencida"
    return "em_dia" if sub.status == "ativa" else sub.status


def _com_vencida(db: Session, ids: list[int]) -> set[int]:
    return set(db.scalars(select(SubscriptionInvoice.subscription_id).where(
        SubscriptionInvoice.workspace_id.in_(ids), SubscriptionInvoice.status == "vencida")))


def _linhas(db: Session, contas: list[tuple[Workspace, User | None]]) -> list[dict[str, Any]]:
    ids = [ws.id for ws, _ in contas]
    if not ids:
        return []

    def contar(modelo: Any) -> dict[int, int]:
        return dict(db.execute(select(modelo.workspace_id, func.count()).where(modelo.workspace_id.in_(ids))
                               .group_by(modelo.workspace_id)).tuples().all())

    posicoes, com_md = contar(Material), contar(MaterialMasterData)
    importou = dict(db.execute(
        select(ImportLoad.workspace_id, func.max(func.coalesce(ImportLoad.terminado_em, ImportLoad.iniciado_em)))
        .where(ImportLoad.workspace_id.in_(ids), ImportLoad.estado == "completed")
        .group_by(ImportLoad.workspace_id)).tuples().all())
    da_equipe = set(db.scalars(select(WorkspaceMember.workspace_id).join(User, User.id == WorkspaceMember.user_id)
                               .where(WorkspaceMember.workspace_id.in_(ids), User.is_staff.is_(True))))
    subs, vencidas = _assinaturas(db, ids), _com_vencida(db, ids)
    linhas = []
    for ws, dono in contas:
        demo = ws.plan_state == "demonstracao"
        pedida = dono.deletion_requested_at if dono is not None else None
        linhas.append({
            "id": ws.id,
            "nome": _nome(ws, dono),
            "email": dono.email if dono is not None else None,
            "plano": ws.plan_state,
            "assinatura": _situacao(subs.get(ws.id), vencidas),
            # Na demonstração contam as linhas do MD, como no GET /me e em Seu plano.
            "itens_usados": (com_md if demo else posicoes).get(ws.id, 0),
            "itens_limite": LIMITE_DEMONSTRACAO if demo else LIMITE_INTELLIGENCE,
            "ultimo_acesso": iso_utc(ws.last_access_at),
            "ultima_importacao": iso_utc(importou.get(ws.id)),
            "criada_em": iso_utc(ws.created_at),
            "exclusao_em": iso_utc(servico_conta.data_de_apagar(pedida)) if pedida is not None else None,
            "da_equipe": ws.id in da_equipe,
        })
    return linhas


def _escapar(busca: str) -> str:
    for c in ("\\", "%", "_"):
        busca = busca.replace(c, "\\" + c)
    return f"%{busca}%"


def listar_clientes(db: Session, *, busca: str, filtro: str, pagina: int) -> dict[str, Any]:
    """Quem acessou por último primeiro. 50 por página."""
    condicoes: list[Any] = []
    busca = busca.replace("\x00", "").strip()
    if busca:
        padrao = _escapar(busca)
        condicoes.append(or_(User.name.ilike(padrao, escape="\\"), User.email.ilike(padrao, escape="\\"),
                             Workspace.name.ilike(padrao, escape="\\")))
    if filtro == "exclusao_pedida":
        condicoes.append(User.deletion_requested_at.is_not(None))
    elif filtro != "todos":
        condicoes.append(Workspace.plan_state == filtro)
    total = db.scalar(_contas(func.count(Workspace.id)).where(*condicoes)) or 0
    contas = [(ws, u) for ws, u in db.execute(
        _contas(Workspace, User).where(*condicoes)
        .order_by(Workspace.last_access_at.desc().nulls_last(), Workspace.id.desc())
        .limit(POR_PAGINA).offset((pagina - 1) * POR_PAGINA))]
    return {"itens": _linhas(db, contas), "total": total, "pagina": pagina,
            "paginas": max(1, -(-total // POR_PAGINA))}


def _uma(db: Session, conta_id: int) -> tuple[Workspace, User | None]:
    achada = db.execute(_contas(Workspace, User).where(Workspace.id == conta_id)).one_or_none()
    if achada is None:
        raise NaoEncontrado
    return achada[0], achada[1]


def cartao(db: Session, conta_id: int) -> dict[str, Any]:
    """O resumo da conta ao lado do chamado: a mesma linha da lista de clientes."""
    return _linhas(db, [_uma(db, conta_id)])[0]


def ler_cliente(db: Session, conta_id: int) -> dict[str, Any]:
    ws, dono = _uma(db, conta_id)
    linha = _linhas(db, [(ws, dono)])[0]
    sub = _assinaturas(db, [ws.id]).get(ws.id)
    faturas = list(db.scalars(select(SubscriptionInvoice).where(
        SubscriptionInvoice.workspace_id == ws.id, SubscriptionInvoice.status != "removida")
        .order_by(SubscriptionInvoice.due_date.desc(), SubscriptionInvoice.id.desc()).limit(6)))
    chamados = list(db.scalars(select(SupportTicket).where(SupportTicket.workspace_id == ws.id)
                               .order_by(SupportTicket.updated_at.desc(), SupportTicket.id.desc()).limit(5)))
    return {
        **linha,
        "assinatura_detalhe": None if sub is None else {
            "valor": str(sub.value), "desde": sub.first_paid_at.isoformat() if sub.first_paid_at else None,
            "cancelada_em": iso_utc(sub.canceled_at),
            "ativa_ate": sub.active_until.isoformat() if sub.active_until else None},
        "faturas": [{"id": f.id, "valor": str(f.value), "vencimento": f.due_date.isoformat(), "situacao": f.status,
                     "paga_em": f.paid_on.isoformat() if f.paid_on else None} for f in faturas],
        "chamados": [{"id": t.id, "titulo": t.title, "estado": t.status, "atualizado_em": iso_utc(t.updated_at)}
                     for t in chamados],
        "acoes": {"desbloquear": ws.plan_state == "bloqueado", "cancelar_exclusao": linha["exclusao_em"] is not None},
    }


def dono_com_exclusao(db: Session, conta_id: int) -> int | None:
    """O id do dono se ele pediu a exclusão. Erro: NaoEncontrado (conta que não existe)."""
    _, dono = _uma(db, conta_id)
    return dono.id if dono is not None and dono.deletion_requested_at is not None else None


# --- chamados -------------------------------------------------------------------------------------

def _chamado(t: SupportTicket, pessoa: User, plano: str, *, agora: datetime, fuso: ZoneInfo) -> dict[str, Any]:
    desde = t.waiting_since
    return {
        "id": t.id, "titulo": t.title, "assunto": suporte.ROTULOS[t.topic], "estado": t.status,
        "conta_id": t.workspace_id, "pessoa": pessoa.name, "plano": plano,
        "esperando_desde": iso_utc(desde), "espera": duracao(agora - desde) if desde is not None else None,
        # A promessa de 1 dia útil é só de quem assina (Seu plano).
        "fora_do_prazo": (desde is not None and plano == "ativo" and agora > prazo_de_resposta(desde, fuso)),
        "criado_em": iso_utc(t.created_at), "atualizado_em": iso_utc(t.updated_at),
    }


def listar_chamados(db: Session, *, estado: str, pagina: int, agora: datetime, fuso: ZoneInfo) -> dict[str, Any]:
    """``aberto``: a fila, quem espera há mais tempo primeiro. Os outros: o mais recente primeiro."""
    totais = dict(db.execute(select(SupportTicket.status, func.count()).group_by(SupportTicket.status)).tuples().all())
    ordem = ((SupportTicket.waiting_since, SupportTicket.id) if estado == "aberto"
             else (SupportTicket.updated_at.desc(), SupportTicket.id.desc()))
    linhas = db.execute(
        select(SupportTicket, User, Workspace.plan_state).join(User, User.id == SupportTicket.user_id)
        .join(Workspace, Workspace.id == SupportTicket.workspace_id).where(SupportTicket.status == estado)
        .order_by(*ordem).limit(POR_PAGINA).offset((pagina - 1) * POR_PAGINA)).all()
    total = totais.get(estado, 0)
    return {"itens": [_chamado(t, u, plano, agora=agora, fuso=fuso) for t, u, plano in linhas],
            "totais": {e: totais.get(e, 0) for e in ESTADOS_CHAMADOS},
            "pagina": pagina, "paginas": max(1, -(-total // POR_PAGINA))}


def ler_chamado(db: Session, chamado_id: int, *, agora: datetime, fuso: ZoneInfo) -> dict[str, Any]:
    """Erro: suporte.NaoEncontrado."""
    t, pessoa, mensagens = suporte.ler_da_equipe(db, chamado_id)
    conta = cartao(db, t.workspace_id)
    return {**_chamado(t, pessoa, conta["plano"], agora=agora, fuso=fuso),
            "email_da_pessoa": pessoa.email, "pessoa_ativa": pessoa.is_active, "conta": conta,
            "mensagens": [{"id": m.id, "autor": m.author, "texto": m.body, "criada_em": iso_utc(m.created_at)}
                          for m in mensagens]}


# --- cobrança -------------------------------------------------------------------------------------

def _dias(n: int) -> str:
    return "hoje" if n == 0 else "1 dia" if n == 1 else f"{n} dias"


def cobranca(db: Session, *, hoje: date) -> dict[str, Any]:
    """Faturas vencidas (a mais antiga primeiro) e o que vence nos próximos 7 dias: a renovação de
    quem está ativo e o fim do período pago de quem cancelou."""
    contas = {ws.id: (ws, u) for ws, u in db.execute(
        _contas(Workspace, User).where(exists(select(Subscription.id).where(
            Subscription.workspace_id == Workspace.id))))}

    def linha(ws_id: int, valor: Decimal, dia: date, **mais: Any) -> dict[str, Any]:
        ws, dono = contas[ws_id]
        return {"conta_id": ws_id, "nome": _nome(ws, dono), "email": dono.email if dono else None,
                "valor": str(valor), "em": dia.isoformat(), "dias": _dias(abs((dia - hoje).days)), **mais}

    vencidas = [linha(f.workspace_id, f.value, f.due_date, fatura_id=f.id) for f in db.scalars(
        select(SubscriptionInvoice).where(SubscriptionInvoice.status == "vencida")
        .order_by(SubscriptionInvoice.due_date, SubscriptionInvoice.id))]

    ativas = list(db.scalars(select(Subscription).where(Subscription.status == "ativa",
                                                        Subscription.first_paid_at.is_not(None))))
    por_sub: dict[int, list[SubscriptionInvoice]] = defaultdict(list)
    if ativas:
        for f in db.scalars(select(SubscriptionInvoice).where(
                SubscriptionInvoice.subscription_id.in_([s.id for s in ativas]),
                SubscriptionInvoice.status.in_(("pendente", "paga", "vencida")))):
            por_sub[f.subscription_id].append(f)
    limite = hoje + PERTO_DE_VENCER
    perto: list[tuple[date, dict[str, Any]]] = []
    for sub in ativas:
        lista = por_sub[sub.id]
        if any(f.status == "vencida" for f in lista):
            continue  # já está na outra lista
        pendentes = sorted((f for f in lista if f.status == "pendente" and f.due_date >= hoje),
                           key=lambda f: f.due_date)
        pagas = [f.due_date for f in lista if f.status == "paga"]
        # A mesma regra do lembrete do sino (services/notificacoes.py): sem a próxima fatura criada
        # pelo Asaas, vence quando o período pago acaba.
        dia = pendentes[0].due_date if pendentes else mais_um_mes(max(pagas)) if pagas else None
        if dia is not None and hoje <= dia <= limite:
            perto.append((dia, linha(sub.workspace_id, pendentes[0].value if pendentes else sub.value, dia,
                                     tipo="renovacao")))
    abertas = {s for s in db.scalars(select(Subscription.workspace_id).where(Subscription.status != "cancelada"))}
    for sub in db.scalars(select(Subscription).where(Subscription.status == "cancelada",
                                                     Subscription.active_until.between(hoje, limite))):
        if sub.workspace_id not in abertas and sub.active_until is not None:
            perto.append((sub.active_until, linha(sub.workspace_id, sub.value, sub.active_until,
                                                  tipo="fim_do_periodo")))
    perto.sort(key=lambda p: (p[0], p[1]["conta_id"]))
    return {"vencidas": vencidas, "total_vencido": str(sum((Decimal(v["valor"]) for v in vencidas), Decimal(0))),
            "perto_de_vencer": [p for _, p in perto], "janela_dias": PERTO_DE_VENCER.days,
            "assinaturas_ativas": len(ativas)}


# --- saúde ----------------------------------------------------------------------------------------

def _saude_email(db: Session, *, ligado: bool, agora: datetime) -> dict[str, Any]:
    totais = fila.resumo(db)
    na_fila = totais.get("pendente", 0) + totais.get("enviando", 0)
    mais_antigo = db.scalar(select(func.min(EmailOutbox.created_at)).where(
        EmailOutbox.status.in_(("pendente", "enviando"))))
    recentes = and_(EmailOutbox.status == "falhou", EmailOutbox.finished_at > agora - FALHAS_RECENTES)
    falhas = db.scalar(select(func.count()).select_from(EmailOutbox).where(recentes)) or 0
    ultimas = db.scalars(select(EmailOutbox).where(recentes).order_by(EmailOutbox.finished_at.desc()).limit(5))
    parado = mais_antigo is not None and agora - mais_antigo > EMAIL_PARADO
    if not ligado:
        estado, frase = "sem_informacao", "O envio de e-mail está desligado neste servidor."
    elif parado and mais_antigo is not None:
        estado = "atencao"
        frase = f"Há e-mail parado na fila há {duracao(agora - mais_antigo)}. Confira o serviço de e-mail."
    elif falhas:
        estado = "atencao"
        frase = f"{falhas} e-mail não saiu nos últimos 7 dias." if falhas == 1 else (
            f"{falhas} e-mails não saíram nos últimos 7 dias.")
    else:
        estado, frase = "ok", "Os e-mails estão saindo."
    return {"estado": estado, "frase": frase, "na_fila": na_fila, "falhas_7_dias": falhas,
            "ultimas_falhas": [{"id": e.id, "tipo": TIPOS_DE_EMAIL.get(e.kind, e.kind),
                                "em": iso_utc(e.finished_at), "erro": e.last_error} for e in ultimas]}


def _saude_calculo(db: Session, *, agora: datetime) -> dict[str, Any]:
    totais = dict(db.execute(select(CalculoFila.status, func.count()).group_by(CalculoFila.status)).tuples().all())
    mais_antigo = db.scalar(select(func.min(CalculoFila.requested_at)).where(
        CalculoFila.status.in_(("pendente", "calculando"))))
    falhas = db.scalars(select(CalculoFila).where(CalculoFila.status == "falhou")
                        .order_by(CalculoFila.finished_at.desc()).limit(5)).all()
    nomes = {ws.id: _nome(ws, u) for ws, u in db.execute(
        _contas(Workspace, User).where(Workspace.id.in_([f.workspace_id for f in falhas])))} if falhas else {}
    n_falhas = totais.get("falhou", 0)
    if mais_antigo is not None and agora - mais_antigo > CALCULO_PARADO:
        estado = "atencao"
        frase = f"Há cálculo esperando há {duracao(agora - mais_antigo)}. Confira o serviço de cálculo."
    elif n_falhas:
        estado = "atencao"
        frase = "1 conta está com o cálculo parado por erro." if n_falhas == 1 else (
            f"{n_falhas} contas estão com o cálculo parado por erro.")
    else:
        estado, frase = "ok", "Os cálculos estão em dia."
    return {"estado": estado, "frase": frase, "na_fila": totais.get("pendente", 0),
            "calculando": totais.get("calculando", 0), "falhas": n_falhas,
            "ultimas_falhas": [{"conta_id": f.workspace_id, "nome": nomes.get(f.workspace_id, ""),
                                "em": iso_utc(f.finished_at), "erro": f.last_error} for f in falhas]}


def _saude_backup(estado_dir: Path | None, *, agora: datetime) -> dict[str, Any]:
    """Lê o arquivo que o backup_diario.sh grava só quando TUDO deu certo. Sem arquivo ou ilegível é
    "sem informação", nunca "ok"."""
    vazio = {"estado": "sem_informacao", "frase": "Ainda não há registro de backup para mostrar.", "em": None,
             "fora_do_servidor": None}
    if estado_dir is None:
        return vazio
    try:
        with (estado_dir / "backup").open(encoding="utf-8") as arquivo:
            linhas = arquivo.read(500).splitlines()
        em = datetime.strptime(linhas[0].strip(), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except (OSError, ValueError, IndexError):
        return vazio
    fora = len(linhas) > 1 and "r2_bytes=" in linhas[1]
    idade = agora - em
    if idade > BACKUP_ATRASADO:
        estado = "atencao"
        frase = f"O último backup completo foi há {duracao(idade)}. Era para ter um por dia."
    elif not fora:
        estado, frase = "atencao", "O backup está em dia, mas só no próprio servidor: falta a cópia externa."
    else:
        estado, frase = "ok", "O backup está em dia, com cópia fora do servidor."
    return {"estado": estado, "frase": frase, "em": iso_utc(em), "fora_do_servidor": fora}


def _saude_disco(pasta: Path) -> dict[str, Any]:
    try:
        uso = shutil.disk_usage(pasta)
        fracao = Decimal(uso.used) / Decimal(uso.used + uso.free)
    except (OSError, ArithmeticError):
        return {"estado": "sem_informacao", "frase": "Não foi possível ler o disco.", "livre_gb": None,
                "total_gb": None, "fracao_usada": None}

    def gb(b: int) -> str:
        return str((Decimal(b) / Decimal(1024 ** 3)).quantize(Decimal("0.1")))

    cheio = fracao >= DISCO_CHEIO
    return {"estado": "atencao" if cheio else "ok",
            "frase": "O disco está enchendo. Limpe arquivos antigos ou aumente o servidor." if cheio
            else "O disco tem folga.",
            "livre_gb": gb(uso.free), "total_gb": gb(uso.used + uso.free),
            "fracao_usada": str(fracao.quantize(Decimal("0.001")))}


def saude(db: Session, *, email_ligado: bool, estado_dir: Path | None, upload_dir: Path,
          agora: datetime) -> dict[str, Any]:
    partes = {"email": _saude_email(db, ligado=email_ligado, agora=agora),
              "calculo": _saude_calculo(db, agora=agora),
              "backup": _saude_backup(estado_dir, agora=agora), "disco": _saude_disco(upload_dir)}
    return {**partes, "atencao": sum(p["estado"] == "atencao" for p in partes.values()),
            "sem_informacao": sum(p["estado"] == "sem_informacao" for p in partes.values())}


# --- números do negócio ---------------------------------------------------------------------------

def _mes(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _ultimos_meses(hoje: date, quantos: int) -> list[str]:
    ano, mes, lista = hoje.year, hoje.month, []
    for _ in range(quantos):
        lista.append(f"{ano:04d}-{mes:02d}")
        ano, mes = (ano - 1, 12) if mes == 1 else (ano, mes - 1)
    return list(reversed(lista))


def numeros(db: Session, *, hoje: date, fuso: ZoneInfo) -> dict[str, Any]:
    """Contas novas, quantas viraram assinatura e cancelamentos, nos últimos 6 meses.

    - Sem as contas da equipe. Conta = espaço com pessoa dentro.
    - "Virou assinatura" = pagou a primeira fatura. O percentual é das contas abertas no período:
      quantas DELAS já pagaram. Sem conta nova no período, não há percentual (None, não zero).
    - Cancelamento = assinatura que já tinha sido paga e foi cancelada, ou a conta paga apagada.
    - Conta apagada continua contando por ``closed_accounts`` (só datas). As apagadas antes da
      migração 0021 não deixaram registro e não entram.
    """
    contas: dict[int, tuple[date, date | None, list[date]]] = {}
    ids = {}
    for ws_id, criada, estado in db.execute(
            select(Workspace.id, Workspace.created_at, Workspace.plan_state)
            .where(exists(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == Workspace.id)),
                   ~_tem_equipe())):
        ids[ws_id] = estado
        contas[ws_id] = (criada.astimezone(fuso).date(), None, [])
    ativas, mensal = 0, Decimal(0)
    for sub in db.scalars(select(Subscription).where(Subscription.first_paid_at.is_not(None))):
        if sub.workspace_id not in contas or sub.first_paid_at is None:
            continue
        aberta, pagou, cancelou = contas[sub.workspace_id]
        if sub.canceled_at is not None:
            cancelou.append(sub.canceled_at.astimezone(fuso).date())
        contas[sub.workspace_id] = (aberta, min(pagou or sub.first_paid_at, sub.first_paid_at), cancelou)
        if sub.status == "ativa":
            ativas, mensal = ativas + 1, mensal + sub.value
    for c in db.scalars(select(ClosedAccount)):
        contas[c.account_ref] = (c.opened_at.astimezone(fuso).date(), c.first_paid_on,
                                 [c.canceled_at.astimezone(fuso).date()] if c.canceled_at else [])

    meses = _ultimos_meses(hoje, MESES_NOS_NUMEROS)
    novas = Counter(_mes(aberta) for aberta, _, _ in contas.values())
    pagaram = Counter(_mes(pagou) for _, pagou, _ in contas.values() if pagou)
    cancelaram = Counter(_mes(d) for _, _, lista in contas.values() for d in lista)
    do_periodo = [pagou for aberta, pagou, _ in contas.values() if _mes(aberta) in meses]
    viraram = sum(p is not None for p in do_periodo)
    planos = Counter(ids.values())
    return {
        "meses": [{"mes": m, "contas_novas": novas[m], "viraram_assinatura": pagaram[m],
                   "cancelamentos": cancelaram[m]} for m in reversed(meses)],
        "periodo": {"contas_novas": len(do_periodo), "viraram_assinatura": viraram,
                    "percentual": str((Decimal(100 * viraram) / len(do_periodo)).quantize(Decimal(1)))
                    if do_periodo else None,
                    "cancelamentos": sum(cancelaram[m] for m in meses)},
        "hoje": {"contas": len(ids), "demonstracao": planos["demonstracao"], "ativo": planos["ativo"],
                 "somente_leitura": planos["somente_leitura"], "bloqueado": planos["bloqueado"],
                 "assinaturas_ativas": ativas, "valor_mensal": str(mensal)},
    }


# --- contadores do menu e registro ----------------------------------------------------------------

def contadores(db: Session, *, email_ligado: bool, estado_dir: Path | None, upload_dir: Path,
               agora: datetime) -> dict[str, int]:
    """O que pede ação agora, para o menu do painel."""
    def contar(consulta: Any) -> int:
        return db.scalar(consulta) or 0

    return {
        "chamados": contar(select(func.count()).select_from(SupportTicket).where(SupportTicket.status == "aberto")),
        # Exclusão pedida não entra: não pede nada da equipe, e o número ficaria 15 dias no menu.
        "clientes": contar(select(func.count(Workspace.id)).where(Workspace.plan_state == "bloqueado")),
        "cobranca": contar(select(func.count()).select_from(SubscriptionInvoice).where(
            SubscriptionInvoice.status == "vencida")),
        "saude": saude(db, email_ligado=email_ligado, estado_dir=estado_dir, upload_dir=upload_dir,
                       agora=agora)["atencao"],
    }


def ler_registro(db: Session, *, pagina: int) -> dict[str, Any]:
    """O que a equipe fez, do mais novo para o mais antigo. ``conta_nome`` é None quando a conta já foi
    apagada (ou quando a ação não é de uma conta)."""
    total = db.scalar(select(func.count()).select_from(StaffLog)) or 0
    linhas = list(db.scalars(select(StaffLog).order_by(StaffLog.id.desc())
                             .limit(POR_PAGINA).offset((pagina - 1) * POR_PAGINA)))
    refs = {r.account_ref for r in linhas if r.account_ref is not None}
    nomes = {ws.id: _nome(ws, u) for ws, u in db.execute(
        _contas(Workspace, User).where(Workspace.id.in_(refs)))} if refs else {}
    return {"total": total, "pagina": pagina, "paginas": max(1, -(-total // POR_PAGINA)), "itens": [
        {"id": r.id, "quem": r.user_name, "acao": r.action, "conta_id": r.account_ref,
         "conta_nome": nomes.get(r.account_ref) if r.account_ref is not None else None,
         "item_id": r.item_id, "em": iso_utc(r.created_at)} for r in linhas]}
