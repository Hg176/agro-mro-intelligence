"""Suporte: chamados e conversa (Suporte e Chamado de frontend/src/api/tipos.ts).

Quem vê o quê: cada pessoa vê SÓ os próprios chamados, no espaço da sessão. Chamado de outra pessoa
ou de outro espaço é ``NaoEncontrado`` (404). Qualquer papel e qualquer plano abre chamado, inclusive
somente leitura e bloqueado: pedir ajuda não muda dado do espaço, e quem está bloqueado depende do
suporte para liberar.

Avisos (sempre na mesma transação da mensagem, pela fila de e-mail e pelo sino):
- a pessoa abriu ou respondeu → e-mail para a equipe (``SUPORTE_EMAIL``), sem o texto da mensagem;
- a equipe respondeu (``responder``, painel ou comando da VPS) → sino e e-mail para a pessoa.
Com o e-mail desligado, o chamado é gravado do mesmo jeito e aparece em ``listar-chamados``.

As funções da equipe (``listar_da_equipe``, ``ler_da_equipe``, ``responder``, ``resolver_pela_equipe``)
atravessam espaços de propósito: só o ``app.cli`` e o painel da equipe (``app/api/admin.py``, que exige
a marca de equipe e a confirmação por e-mail) podem chamar. Nenhuma outra rota.
Nenhuma função daqui faz commit.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.limites import JanelaDeslizante
from app.correio import fila
from app.models import SupportMessage, SupportTicket, User
from app.models.suporte import ASSUNTOS, TAMANHO_MENSAGEM, TAMANHO_TITULO_CHAMADO
from app.services import notificacoes
from app.services.importacao import iso_utc

ROTULOS = {
    "importacao": "Importação de dados",
    "calculo": "Números e cálculo",
    "cobranca": "Plano e pagamento",
    "acesso": "Conta e acesso",
    "sugestao": "Sugestão",
    "outro": "Outro assunto",
}
assert set(ROTULOS) == set(ASSUNTOS)

ABERTURAS_POR_HORA = JanelaDeslizante(5, 3600)
MENSAGENS_POR_HORA = JanelaDeslizante(30, 3600)
LIMITE_LISTA = 50  # os mais recentes na tela
MAX_MENSAGENS = 200  # por chamado
EMAIL_VALE = timedelta(days=3)  # parado na fila mais que isso, o aviso não serve mais


class NaoEncontrado(Exception):
    pass


class EntradaInvalida(Exception):
    pass


class MuitosPedidos(Exception):
    def __init__(self, espera_s: int) -> None:
        super().__init__(espera_s)
        self.espera_s = espera_s


def link_do_chamado(chamado_id: int) -> str:
    return f"/app/suporte?chamado={chamado_id}"


def _texto(valor: str, campo: str, limite: int) -> str:
    # O Postgres recusa NUL em texto; quebra de linha do Windows vira \n.
    t = valor.replace("\x00", "").replace("\r\n", "\n").strip()
    if not t:
        raise EntradaInvalida(f"{campo} não pode ficar em branco.")
    if len(t) > limite:
        raise EntradaInvalida(f"{campo} passa de {limite} caracteres.")
    return t


def _frear(janela: JanelaDeslizante, user_id: int) -> None:
    espera = janela.tentar(user_id)
    if espera is not None:
        raise MuitosPedidos(espera)


# --- a pessoa (rotas) -----------------------------------------------------------------------------

def _resumo(t: SupportTicket) -> dict[str, Any]:
    return {"id": t.id, "assunto": t.topic, "assunto_rotulo": ROTULOS[t.topic], "titulo": t.title,
            "estado": t.status, "criado_em": iso_utc(t.created_at), "atualizado_em": iso_utc(t.updated_at)}


def _buscar(db: Session, ws: int, user_id: int, chamado_id: int, *, travar: bool = False) -> SupportTicket:
    consulta = select(SupportTicket).where(SupportTicket.id == chamado_id, SupportTicket.workspace_id == ws,
                                           SupportTicket.user_id == user_id)
    chamado = db.scalar(consulta.with_for_update() if travar else consulta)
    if chamado is None:
        raise NaoEncontrado
    return chamado


def _mensagens(db: Session, t: SupportTicket) -> list[SupportMessage]:
    return list(db.scalars(select(SupportMessage).where(
        SupportMessage.ticket_id == t.id, SupportMessage.workspace_id == t.workspace_id)
        .order_by(SupportMessage.id)))


def listar(db: Session, ws: int, user_id: int) -> dict[str, Any]:
    linhas = db.scalars(select(SupportTicket)
                        .where(SupportTicket.workspace_id == ws, SupportTicket.user_id == user_id)
                        .order_by(SupportTicket.updated_at.desc(), SupportTicket.id.desc()).limit(LIMITE_LISTA))
    totais = dict(db.execute(
        select(SupportTicket.status, func.count())
        .where(SupportTicket.workspace_id == ws, SupportTicket.user_id == user_id)
        .group_by(SupportTicket.status)).tuples().all())
    return {"chamados": [_resumo(t) for t in linhas],
            "abertos": totais.get("aberto", 0), "respondidos": totais.get("respondido", 0),
            "assuntos": [{"codigo": c, "rotulo": ROTULOS[c]} for c in ASSUNTOS]}


def ler(db: Session, ws: int, user_id: int, chamado_id: int) -> dict[str, Any]:
    t = _buscar(db, ws, user_id, chamado_id)
    return {**_resumo(t), "mensagens": [
        {"id": m.id, "autor": m.author, "texto": m.body, "criada_em": iso_utc(m.created_at)}
        for m in _mensagens(db, t)]}


def _avisar_equipe(db: Session, t: SupportTicket, m: SupportMessage, *, para: str | None, novo: bool,
                   agora: datetime) -> None:
    """Sem o texto da mensagem e sem os dados da pessoa: o e-mail só diz que há chamado para ler."""
    if para is None:
        return
    fila.enfileirar(db, tipo="suporte_equipe", para=para, agora=agora, chave=f"suporte_equipe:{m.id}",
                    dados={"nome": "equipe", "chamado": t.id, "assunto": ROTULOS[t.topic], "novo": novo},
                    expira_em=agora + EMAIL_VALE)


def _escrever(db: Session, t: SupportTicket, autor: str, texto: str, estado: str, agora: datetime) -> SupportMessage:
    m = SupportMessage(workspace_id=t.workspace_id, ticket_id=t.id, author=autor, body=texto, created_at=agora)
    db.add(m)
    if estado != "aberto":
        t.waiting_since = None
    elif t.status != "aberto" or t.waiting_since is None:
        t.waiting_since = agora  # quem já esperava continua esperando desde antes
    t.status, t.updated_at = estado, agora
    db.flush()
    return m


def abrir(db: Session, ws: int, user_id: int, *, assunto: str, titulo: str, mensagem: str,
          email_equipe: str | None, agora: datetime) -> int:
    if assunto not in ROTULOS:
        raise EntradaInvalida("Escolha um assunto da lista.")
    titulo = _texto(" ".join(titulo.split()), "O título", TAMANHO_TITULO_CHAMADO)
    mensagem = _texto(mensagem, "A mensagem", TAMANHO_MENSAGEM)
    _frear(ABERTURAS_POR_HORA, user_id)
    t = SupportTicket(workspace_id=ws, user_id=user_id, topic=assunto, title=titulo, status="aberto",
                      created_at=agora, updated_at=agora, waiting_since=agora)
    db.add(t)
    db.flush()
    m = _escrever(db, t, "cliente", mensagem, "aberto", agora)
    _avisar_equipe(db, t, m, para=email_equipe, novo=True, agora=agora)
    return t.id


def escrever(db: Session, ws: int, user_id: int, chamado_id: int, *, mensagem: str, email_equipe: str | None,
             agora: datetime) -> None:
    t = _buscar(db, ws, user_id, chamado_id, travar=True)
    mensagem = _texto(mensagem, "A mensagem", TAMANHO_MENSAGEM)
    total = db.scalar(select(func.count()).select_from(SupportMessage).where(
        SupportMessage.ticket_id == t.id, SupportMessage.workspace_id == ws)) or 0
    if total >= MAX_MENSAGENS:
        raise EntradaInvalida("Esta conversa ficou longa demais. Abra um chamado novo.")
    _frear(MENSAGENS_POR_HORA, user_id)
    m = _escrever(db, t, "cliente", mensagem, "aberto", agora)
    _avisar_equipe(db, t, m, para=email_equipe, novo=False, agora=agora)


def resolver(db: Session, ws: int, user_id: int, chamado_id: int, *, agora: datetime) -> None:
    t = _buscar(db, ws, user_id, chamado_id, travar=True)
    if t.status != "resolvido":
        t.status, t.updated_at, t.waiting_since = "resolvido", agora, None


# --- a equipe (app.cli e app/api/admin.py) --------------------------------------------------------

def _da_equipe(db: Session, chamado_id: int, *, travar: bool = False) -> tuple[SupportTicket, User]:
    consulta = select(SupportTicket).where(SupportTicket.id == chamado_id)
    t = db.scalar(consulta.with_for_update() if travar else consulta)
    if t is None:
        raise NaoEncontrado
    pessoa = db.get(User, t.user_id)
    assert pessoa is not None  # FK
    return t, pessoa


def listar_da_equipe(db: Session, *, todos: bool = False) -> list[tuple[SupportTicket, User]]:
    """Os que esperam a equipe, quem espera há mais tempo primeiro. ``todos``: os 100 mais recentes, em
    qualquer estado."""
    consulta = select(SupportTicket, User).join(User, User.id == SupportTicket.user_id)
    if todos:
        consulta = consulta.order_by(SupportTicket.updated_at.desc()).limit(100)
    else:
        consulta = consulta.where(SupportTicket.status == "aberto").order_by(SupportTicket.waiting_since,
                                                                                   SupportTicket.id)
    return [(t, u) for t, u in db.execute(consulta)]


def ler_da_equipe(db: Session, chamado_id: int) -> tuple[SupportTicket, User, list[SupportMessage]]:
    t, pessoa = _da_equipe(db, chamado_id)
    return t, pessoa, _mensagens(db, t)


def responder(db: Session, chamado_id: int, *, texto: str, por_email: bool, agora: datetime) -> SupportTicket:
    t, pessoa = _da_equipe(db, chamado_id, travar=True)
    texto = _texto(texto, "A resposta", TAMANHO_MENSAGEM)
    m = _escrever(db, t, "equipe", texto, "respondido", agora)
    notificacoes.avisar_pessoa(db, t.workspace_id, pessoa.id, tipo="suporte", chave=f"suporte:{m.id}",
                               titulo="O suporte respondeu seu chamado", texto=f"Chamado {t.id}: {t.title}",
                               link=link_do_chamado(t.id), agora=agora)
    if por_email and pessoa.is_active:
        fila.enfileirar(db, tipo="suporte_resposta", para=pessoa.email, user_id=pessoa.id, agora=agora,
                        chave=f"suporte_resposta:{m.id}", expira_em=agora + EMAIL_VALE,
                        dados={"nome": pessoa.name, "chamado": t.id, "titulo": t.title, "texto": texto})
    return t


def resolver_pela_equipe(db: Session, chamado_id: int, *, agora: datetime) -> SupportTicket:
    t, _ = _da_equipe(db, chamado_id, travar=True)
    if t.status != "resolvido":
        t.status, t.updated_at, t.waiting_since = "resolvido", agora, None
    return t
