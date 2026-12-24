"""Notificações do sino (Notificacoes de frontend/src/api/tipos.ts). Só no app, sem e-mail (Hugo, 23/12/2026).

O que a pessoa recebe:

- **Casos de controle**: depois de cada cálculo da leitura (Visão geral), um aviso por alerta que
  ganhou posições novas ("Saldo negativo: 12 posições novas"). Compara as posições (material_id)
  com o cálculo anterior guardado em ``alert_states``: conta só quem ENTROU no alerta, nunca um
  aviso por item. O primeiro cálculo de um espaço só guarda o ponto de partida, sem aviso (senão
  todo espaço existente receberia os alertas de hoje como "novos" no dia do deploy). Vai para cada
  membro ativo do espaço que não desligou aquele alerta (``notification_preferences``). AM-DAD-001
  e AM-DAD-002 ficam de fora: a regra ainda não marca posição nenhuma.
- **Plano** (só os donos): fatura vencida e pagamento confirmado (webhook do Asaas), e o lembrete
  de vencimento da assinatura 5 dias e 1 dia antes (rotina diária, comando ``limpar-demos``).
- **Suporte**: a equipe respondeu o chamado da pessoa (app.services.suporte), só para ela.
- **Novidades do Agro MRO**: a equipe publica pelo comando ``python -m app.cli publicar-novidade``;
  aparece para todas as pessoas, em qualquer espaço, por 180 dias.

A ``key`` de cada aviso impede repetir o mesmo aviso (webhook repetido, recálculo da mesma versão,
rotina diária rodando duas vezes). Nada aqui calcula alerta: só lê o que o cálculo já marcou.
Avisos lidos há 90 dias e qualquer aviso com mais de 180 dias são apagados na rotina diária.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    AlertState,
    News,
    NewsRead,
    Notification,
    NotificationPreference,
    Subscription,
    SubscriptionInvoice,
    User,
    WorkspaceMember,
)
from app.models.notificacoes import TAMANHO_TEXTO, TAMANHO_TITULO, TIPOS_NOTIFICACAO
from app.services.importacao import iso_utc
from app.services.leitura_posicoes import CASOS, PENDENTES_DE_CONTRATO

LOG = logging.getLogger("agro_mro.notificacoes")

# Alertas que avisam no sino, na ordem da tela Casos de controle.
CASOS_DO_SINO = tuple(am for am in CASOS if am not in PENDENTES_DE_CONTRATO)
EXEMPLOS = 3  # SKUs citados no texto do aviso
LIMITE_AVISOS = 30  # na lista do sino
LIMITE_NOVIDADES = 10
NOVIDADE_VALE = timedelta(days=180)
GUARDAR_LIDAS = timedelta(days=90)
GUARDAR_TODAS = timedelta(days=180)
MARCOS_VENCIMENTO = (5, 1)  # dias antes do vencimento (Hugo, 23/12/2026)
LINK_PLANO = "/app/plano"
LINK_CASOS = "/app/casos-controle"


class NaoEncontrada(Exception):
    pass


class EntradaInvalida(Exception):
    pass


# --- textos ---------------------------------------------------------------------------------------

def _plural(n: int, um: str, varios: str) -> str:
    return um if n == 1 else varios


def _milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _data_br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _reais(valor: Decimal) -> str:
    inteiro, _, centavos = f"{valor:,.2f}".partition(".")
    return f"R$ {inteiro.replace(',', '.')},{centavos}"


def _nome_do_caso(am: str) -> str:
    from app.services.casos_controle import TEXTOS  # importa visao_geral: aqui evita o ciclo

    return TEXTOS[am][0]


def link_do_caso(am: str) -> str:
    """Materiais já filtrada pelo alerta (o mesmo destino da tela Casos de controle)."""
    from app.services.casos_controle import SINAL_DO_CASO

    sinal, filtro = SINAL_DO_CASO.get(am, (None, None))
    if filtro:
        return f"/app/materiais?filtro={filtro}"
    if sinal:
        return f"/app/materiais?sinal={sinal}"
    return LINK_CASOS


def texto_do_caso(novas: int, total: int, exemplos: list[str]) -> str:
    texto = (f"{_milhar(novas)} {_plural(novas, 'posição entrou', 'posições entraram')} neste alerta "
             f"na última atualização dos dados. Agora {_plural(total, 'é', 'são')} {_milhar(total)}.")
    if exemplos:
        texto += f" {_plural(len(exemplos), 'Posição', 'Entre elas')}: {', '.join(exemplos)}."
    return texto


# --- gravar ---------------------------------------------------------------------------------------

def _gravar(db: Session, ws: int, user_ids: list[int], *, tipo: str, chave: str, titulo: str, texto: str,
            link: str | None, agora: datetime) -> int:
    """Um aviso para cada pessoa. A mesma chave não entra duas vezes. Não faz commit."""
    assert tipo in TIPOS_NOTIFICACAO
    if not user_ids:
        return 0
    linhas = [{"workspace_id": ws, "user_id": uid, "kind": tipo, "key": chave[:120],
               "title": titulo[:TAMANHO_TITULO], "body": texto[:TAMANHO_TEXTO], "link": link,
               "created_at": agora} for uid in user_ids]
    feitas = db.execute(insert(Notification).values(linhas)
                        .on_conflict_do_nothing(index_elements=["workspace_id", "user_id", "key"])
                        .returning(Notification.id))
    return len(feitas.all())


def _membros(db: Session, ws: int, *, so_donos: bool = False) -> list[int]:
    consulta = (select(User.id).join(WorkspaceMember, WorkspaceMember.user_id == User.id)
                .where(WorkspaceMember.workspace_id == ws, User.is_active.is_(True)))
    if so_donos:
        consulta = consulta.where(WorkspaceMember.role == "dono")
    return list(db.scalars(consulta.order_by(User.id)))


def avisar_donos(db: Session, ws: int, *, chave: str, titulo: str, texto: str, link: str | None,
                 agora: datetime) -> int:
    return _gravar(db, ws, _membros(db, ws, so_donos=True), tipo="plano", chave=chave, titulo=titulo,
                   texto=texto, link=link, agora=agora)


def avisar_pessoa(db: Session, ws: int, user_id: int, *, tipo: str, chave: str, titulo: str, texto: str,
                  link: str | None, agora: datetime) -> int:
    """Um aviso só para esta pessoa, se ela for membro ativo do espaço. Não faz commit."""
    destino = [uid for uid in _membros(db, ws) if uid == user_id]
    return _gravar(db, ws, destino, tipo=tipo, chave=chave, titulo=titulo, texto=texto, link=link, agora=agora)


def _desligados(db: Session, ws: int) -> set[tuple[int, str]]:
    linhas = db.execute(select(NotificationPreference.user_id, NotificationPreference.case_code).where(
        NotificationPreference.workspace_id == ws, NotificationPreference.enabled.is_(False)))
    return {(uid, am) for uid, am in linhas}


def registrar_calculo(db: Session, ws: int, data_version: int, posicoes: list[dict[str, Any]], *,
                      agora: datetime) -> int:
    """Chamado com a leitura recém-calculada (visao_geral.obter), na mesma transação. Guarda as
    posições de cada alerta e avisa as que entraram. Devolve quantos avisos gravou. Não faz commit."""
    atuais: dict[str, list[int]] = {am: [] for am in CASOS_DO_SINO}
    rotulos: dict[int, str] = {}
    for r in posicoes:
        p = r["posicao"]
        for am in r["sinais"]:
            if am in atuais:
                atuais[am].append(p["material_id"])
                rotulos[p["material_id"]] = f"{p['code']} ({p['location']})"
    anteriores = {e.case_code: e for e in db.scalars(
        select(AlertState).where(AlertState.workspace_id == ws).with_for_update())}
    ponto_de_partida = not anteriores
    membros: list[int] | None = None
    desligados: set[tuple[int, str]] = set()
    gravados = 0
    for am, ids in atuais.items():
        ids = sorted(set(ids))
        estado = anteriores.get(am)
        if estado is None:
            db.add(AlertState(workspace_id=ws, case_code=am, material_ids=ids, data_version=data_version,
                              updated_at=agora))
            continue  # alerta sem histórico: só o ponto de partida
        novas = sorted(set(ids) - set(estado.material_ids))
        estado.material_ids, estado.data_version, estado.updated_at = ids, data_version, agora
        if ponto_de_partida or not novas:
            continue
        if membros is None:
            membros, desligados = _membros(db, ws), _desligados(db, ws)
        destino = [uid for uid in membros if (uid, am) not in desligados]
        exemplos = sorted(rotulos[m] for m in novas)[:EXEMPLOS]
        nome = _nome_do_caso(am)
        gravados += _gravar(
            db, ws, destino, tipo="casos", chave=f"caso:{am}:v{data_version}",
            titulo=f"{nome}: {_milhar(len(novas))} {_plural(len(novas), 'posição nova', 'posições novas')}",
            texto=texto_do_caso(len(novas), len(ids), exemplos), link=link_do_caso(am), agora=agora)
    return gravados


# --- plano ----------------------------------------------------------------------------------------

def avisar_fatura(db: Session, ws: int, fatura: SubscriptionInvoice, *, agora: datetime) -> int:
    """Webhook do Asaas: fatura vencida ou paga. Outros estados não avisam."""
    if fatura.status == "vencida":
        return avisar_donos(
            db, ws, chave=f"fatura_vencida:{fatura.id}", titulo="Fatura vencida",
            texto=(f"A fatura de {_reais(fatura.value)} venceu em {_data_br(fatura.due_date)}. Enquanto ela "
                   "estiver em aberto, a conta fica só para consulta. Pague em Seu plano para voltar a editar."),
            link=LINK_PLANO, agora=agora)
    if fatura.status == "paga":
        return avisar_donos(
            db, ws, chave=f"fatura_paga:{fatura.id}", titulo="Pagamento confirmado",
            texto=f"Recebemos o pagamento da fatura de {_reais(fatura.value)} com vencimento em "
                  f"{_data_br(fatura.due_date)}. Obrigado!",
            link=LINK_PLANO, agora=agora)
    return 0


def _proximo_vencimento(db: Session, sub: Subscription, hoje: date) -> tuple[date, SubscriptionInvoice | None] | None:
    lista = list(db.scalars(select(SubscriptionInvoice).where(SubscriptionInvoice.subscription_id == sub.id)))
    if any(f.status == "vencida" for f in lista):
        return None  # o aviso de fatura vencida já cobre
    pendentes = sorted((f for f in lista if f.status == "pendente" and f.due_date >= hoje), key=lambda f: f.due_date)
    if pendentes:
        return pendentes[0].due_date, pendentes[0]
    from app.services.cobranca import pago_ate

    proximo = pago_ate(db, sub)  # o Asaas ainda não criou a próxima fatura: vence quando o período pago acaba
    return (proximo, None) if proximo is not None and proximo >= hoje else None


def _marco(dias: int) -> int | None:
    """5 dias antes vale de 5 a 2 dias, 1 dia antes vale de 1 a 0: se a rotina falhar um dia, o
    aviso sai no dia seguinte (a chave garante que sai uma vez só)."""
    if 2 <= dias <= MARCOS_VENCIMENTO[0]:
        return MARCOS_VENCIMENTO[0]
    if 0 <= dias <= MARCOS_VENCIMENTO[1]:
        return MARCOS_VENCIMENTO[1]
    return None


def _quando(dias: int) -> str:
    return "hoje" if dias == 0 else "amanhã" if dias == 1 else f"em {dias} dias"


def avisar_vencimentos(db: Session, *, hoje: date, agora: datetime) -> int:
    """Rotina diária: lembrete 5 dias e 1 dia antes do vencimento das assinaturas ativas (só as que
    já pagaram uma vez). Devolve quantos avisos gravou. Não faz commit."""
    gravados = 0
    for sub in db.scalars(select(Subscription).where(Subscription.status == "ativa",
                                                     Subscription.first_paid_at.is_not(None))):
        prox = _proximo_vencimento(db, sub, hoje)
        if prox is None:
            continue
        vence, fatura = prox
        dias = (vence - hoje).days
        marco = _marco(dias)
        if marco is None:
            continue
        valor = fatura.value if fatura is not None else sub.value
        if fatura is not None and fatura.billing_type == "CREDIT_CARD":
            texto = (f"A renovação de {_reais(valor)} será cobrada no cartão cadastrado em {_data_br(vence)}. "
                     "Se quiser trocar a forma de pagamento, veja em Seu plano.")
        else:
            texto = (f"A próxima fatura de {_reais(valor)} vence em {_data_br(vence)}. Pague em Seu plano "
                     "para continuar editando sem interrupção.")
        gravados += avisar_donos(db, sub.workspace_id, chave=f"vencimento:{sub.id}:{vence.isoformat()}:{marco}",
                                 titulo=f"Sua assinatura vence {_quando(dias)}", texto=texto, link=LINK_PLANO,
                                 agora=agora)
    return gravados


def apagar_antigas(db: Session, *, agora: datetime) -> int:
    resultado = db.execute(delete(Notification).where(or_(
        and_(Notification.read_at.is_not(None), Notification.read_at < agora - GUARDAR_LIDAS),
        Notification.created_at < agora - GUARDAR_TODAS)))
    return resultado.rowcount or 0


@dataclass
class ResultadoRotina:
    vencimentos: int = 0
    apagadas: int = 0


def rotina_diaria(db: Session, *, hoje: date, agora: datetime) -> ResultadoRotina:
    """Lembretes de vencimento e limpeza. Não faz commit."""
    return ResultadoRotina(avisar_vencimentos(db, hoje=hoje, agora=agora), apagar_antigas(db, agora=agora))


# --- novidades ------------------------------------------------------------------------------------

def _texto_valido(valor: str | None, campo: str, limite: int) -> str:
    t = (valor or "").strip()
    if not t:
        raise EntradaInvalida(f"{campo} não pode ficar vazio.")
    if len(t) > limite:
        raise EntradaInvalida(f"{campo} passa de {limite} caracteres ({len(t)}).")
    return t


def link_valido(link: str | None) -> str | None:
    """Só tela do app (/app/...) ou endereço https. Nada de javascript:, http: ou outro domínio sem https."""
    t = (link or "").strip()
    if not t:
        return None
    if (t.startswith("/app/") or t == "/app" or t.startswith("https://")) and not any(c.isspace() for c in t):
        return t
    raise EntradaInvalida("O link precisa começar com /app/ (tela do sistema) ou https://.")


def publicar_novidade(db: Session, *, titulo: str, texto: str, link: str | None, agora: datetime) -> News:
    novidade = News(title=_texto_valido(titulo, "O título", TAMANHO_TITULO),
                    body=_texto_valido(texto, "O texto", TAMANHO_TEXTO), link=link_valido(link), published_at=agora)
    db.add(novidade)
    db.flush()
    return novidade


def remover_novidade(db: Session, novidade_id: int, *, agora: datetime) -> News:
    novidade = db.get(News, novidade_id)
    if novidade is None or novidade.removed_at is not None:
        raise NaoEncontrada(f"Novidade {novidade_id} não encontrada.")
    novidade.removed_at = agora
    return novidade


def listar_novidades_publicadas(db: Session) -> list[News]:
    return list(db.scalars(select(News).where(News.removed_at.is_(None)).order_by(News.published_at.desc())
                           .limit(50)))


def _novidades_visiveis(agora: datetime):  # noqa: ANN202
    return (News.removed_at.is_(None), News.published_at <= agora, News.published_at > agora - NOVIDADE_VALE)


# --- sino (API) -----------------------------------------------------------------------------------

def ler(db: Session, ws: int, user_id: int, *, agora: datetime) -> dict[str, Any]:
    avisos = db.scalars(select(Notification).where(Notification.workspace_id == ws, Notification.user_id == user_id)
                        .order_by(Notification.created_at.desc(), Notification.id.desc()).limit(LIMITE_AVISOS))
    lidas = select(NewsRead.news_id).where(NewsRead.user_id == user_id)
    novidades = db.execute(select(News, News.id.in_(lidas)).where(*_novidades_visiveis(agora))
                           .order_by(News.published_at.desc(), News.id.desc()).limit(LIMITE_NOVIDADES)).all()
    itens = [{"id": f"a{n.id}", "tipo": n.kind, "titulo": n.title, "texto": n.body, "link": n.link,
              "criada_em": iso_utc(n.created_at), "lida": n.read_at is not None, "_quando": n.created_at}
             for n in avisos]
    itens += [{"id": f"n{n.id}", "tipo": "novidade", "titulo": n.title, "texto": n.body, "link": n.link,
               "criada_em": iso_utc(n.published_at), "lida": bool(lida), "_quando": n.published_at}
              for n, lida in novidades]
    itens.sort(key=lambda i: i["_quando"], reverse=True)
    for i in itens:
        del i["_quando"]
    return {"itens": itens, "nao_lidas": contar_nao_lidas(db, ws, user_id, agora=agora)}


def contar_nao_lidas(db: Session, ws: int, user_id: int, *, agora: datetime) -> int:
    avisos = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.workspace_id == ws, Notification.user_id == user_id, Notification.read_at.is_(None))) or 0
    lidas = select(NewsRead.news_id).where(NewsRead.user_id == user_id)
    novidades = db.scalar(select(func.count()).select_from(News).where(
        *_novidades_visiveis(agora), News.id.not_in(lidas))) or 0
    return min(avisos, 999) + novidades


def marcar_lida(db: Session, ws: int, user_id: int, ident: str, *, agora: datetime) -> None:
    """``ident``: "a<id>" (aviso) ou "n<id>" (novidade). De outra pessoa, de outro espaço, removida ou
    fora do prazo: NaoEncontrada (a rota responde 404). Não faz commit."""
    prefixo, numero = ident[:1], ident[1:]
    if not numero.isdigit() or len(numero) > 9:
        raise NaoEncontrada(ident)
    if prefixo == "a":
        feito = db.execute(update(Notification).where(
            Notification.id == int(numero), Notification.workspace_id == ws, Notification.user_id == user_id)
            .values(read_at=func.coalesce(Notification.read_at, agora)).returning(Notification.id)).first()
        if feito is None:
            raise NaoEncontrada(ident)
        return
    if prefixo == "n":
        if db.scalar(select(News.id).where(News.id == int(numero), *_novidades_visiveis(agora))) is None:
            raise NaoEncontrada(ident)
        db.execute(insert(NewsRead).values(user_id=user_id, news_id=int(numero), read_at=agora)
                   .on_conflict_do_nothing(index_elements=["user_id", "news_id"]))
        return
    raise NaoEncontrada(ident)


def marcar_todas(db: Session, ws: int, user_id: int, *, agora: datetime) -> None:
    db.execute(update(Notification).where(Notification.workspace_id == ws, Notification.user_id == user_id,
                                          Notification.read_at.is_(None)).values(read_at=agora))
    ids = list(db.scalars(select(News.id).where(*_novidades_visiveis(agora))))
    if ids:
        db.execute(insert(NewsRead).values([{"user_id": user_id, "news_id": i, "read_at": agora} for i in ids])
                   .on_conflict_do_nothing(index_elements=["user_id", "news_id"]))


# --- preferências ---------------------------------------------------------------------------------

def preferencias(db: Session, ws: int, user_id: int) -> dict[str, Any]:
    desligados = {am for uid, am in _desligados(db, ws) if uid == user_id}
    return {"casos": [{"codigo": am, "nome": _nome_do_caso(am), "ligado": am not in desligados}
                      for am in CASOS_DO_SINO]}


def salvar_preferencias(db: Session, ws: int, user_id: int, casos: dict[str, bool]) -> None:
    desconhecidos = sorted(set(casos) - set(CASOS_DO_SINO))
    if desconhecidos:
        raise NaoEncontrada(", ".join(desconhecidos))
    for am, ligado in casos.items():
        if ligado:  # ligado é o padrão: sem linha
            db.execute(delete(NotificationPreference).where(
                NotificationPreference.workspace_id == ws, NotificationPreference.user_id == user_id,
                NotificationPreference.case_code == am))
        else:
            db.execute(insert(NotificationPreference).values(workspace_id=ws, user_id=user_id, case_code=am,
                                                             enabled=False)
                       .on_conflict_do_nothing(index_elements=["workspace_id", "user_id", "case_code"]))
