"""Painel da equipe (/api/v1/admin) no PostgreSQL.

O mais importante: cliente comum (inclusive dono do próprio espaço) recebe 404 em TODAS as rotas; da
equipe sem confirmar pelo e-mail recebe 403; nenhuma resposta traz dado de estoque do cliente; toda
abertura e toda ação fica no registro."""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import cli
from app.main import create_app
from app.models import (
    CalculoFila,
    ClosedAccount,
    EmailOutbox,
    Material,
    News,
    StaffAccessToken,
    StaffLog,
    Subscription,
    SubscriptionInvoice,
    SupportTicket,
    User,
    UserSession,
    Workspace,
)
from app.services import demonstracao, equipe, painel, suporte
from app.services.autenticacao import criar_sessao
from tests.conta_teste import Relogio, ligar_conta
from tests.sessao_teste import Acesso, cliente_logado

URL = "/api/v1/admin"
AGORA = datetime(2026, 12, 23, 16, 0, tzinfo=UTC)  # quarta-feira, 12:00 em Cuiabá
HOJE = date(2026, 12, 23)
CUIABA = ZoneInfo("America/Cuiaba")


@pytest.fixture(autouse=True)
def _limites_zerados() -> None:
    equipe.PEDIDOS_POR_HORA.limpar()
    suporte.ABERTURAS_POR_HORA.limpar()
    suporte.MENSAGENS_POR_HORA.limpar()


@pytest.fixture
def relogio() -> Relogio:
    return Relogio(AGORA)


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch, relogio: Relogio) -> FastAPI:
    from app.api.deps import relogio as dependencia

    ligar_conta(monkeypatch, google=False)
    aplicacao = create_app()
    aplicacao.dependency_overrides[dependencia] = relogio
    return aplicacao


def _logado(app: FastAPI, engine: Engine, **kw: object) -> Acesso:
    """Sessão aberta no relógio do teste (o helper abre no relógio de verdade)."""
    acesso = cliente_logado(app, engine, **kw)  # type: ignore[arg-type]
    with Session(engine) as db:
        token, _ = criar_sessao(db, acesso.pessoa.user_id, persistente=True, workspace_id=acesso.workspace_id,
                                agora=AGORA - timedelta(hours=1))
        db.commit()
    acesso.cliente.cookies.clear()
    acesso.cliente.cookies.set("agro_sessao", token, path="/api")
    acesso.token = token
    return acesso


def _equipe(app: FastAPI, engine: Engine, *, confirmada: bool = True) -> Acesso:
    acesso = _logado(app, engine)
    with Session(engine) as db:
        db.execute(update(User).where(User.id == acesso.pessoa.user_id).values(is_staff=True, name="Equipe Teste"))
        if confirmada:
            db.execute(update(UserSession).where(UserSession.user_id == acesso.pessoa.user_id)
                       .values(staff_until=AGORA + timedelta(hours=6)))
        db.commit()
    return acesso


@pytest.fixture
def da_equipe(app: FastAPI, app_engine: Engine) -> Iterator[Acesso]:
    acesso = _equipe(app, app_engine)
    with acesso.cliente:
        yield acesso


def _rotas() -> list[tuple[str, str]]:
    caminhos = create_app().openapi()["paths"]
    return sorted((m.upper(), re.sub(r"\{[^}]+\}", "1", p)) for p, ops in caminhos.items()
                  if p.startswith(URL) for m in ops)


def _registro(engine: Engine) -> list[tuple[str, int | None, int | None]]:
    with Session(engine) as db:
        return [(r.action, r.account_ref, r.item_id) for r in db.scalars(select(StaffLog).order_by(StaffLog.id))]


def _rodar(engine: Engine, *args: str) -> tuple[int, str]:
    saida = io.StringIO()
    return cli.main(list(args), entrada=io.StringIO(), saida=saida, motor=engine), saida.getvalue()


def _token_do_email(engine: Engine) -> str:
    with Session(engine) as db:
        e = db.scalar(select(EmailOutbox).where(EmailOutbox.kind == "painel_acesso").order_by(EmailOutbox.id.desc()))
        assert e is not None and e.payload is not None
        return str(e.payload["token"])


def _assinar(engine: Engine, ws: int, *, status: str = "ativa", pago_em: date | None = date(2026, 12, 1),
             faturas: tuple[tuple[str, date], ...] = (), **mais: object) -> int:
    with Session(engine) as db:
        sub = Subscription(workspace_id=ws, external_reference=f"ws{ws}-{status}-{len(faturas)}-{datetime.now(UTC)}",
                           status=status, value=Decimal("100.00"), document_masked="***.982.247-**",
                           first_paid_at=pago_em, **mais)
        db.add(sub)
        db.flush()
        for i, (estado, vence) in enumerate(faturas):
            db.add(SubscriptionInvoice(workspace_id=ws, subscription_id=sub.id, value=Decimal("100.00"), status=estado,
                                       gateway_payment_id=f"pay_{sub.id}_{i}", due_date=vence))
        db.commit()
        return sub.id


def _abrir_chamado(engine: Engine, acesso: Acesso, *, agora: datetime, titulo: str = "Não consigo importar") -> int:
    with Session(engine) as db:
        n = suporte.abrir(db, acesso.workspace_id, acesso.pessoa.user_id, assunto="importacao", titulo=titulo,
                          mensagem="A planilha não sobe.", email_equipe=None, agora=agora)
        db.commit()
        return n


# --- quem entra -----------------------------------------------------------------------------------

def test_a_guarda_enxerga_as_rotas_do_painel() -> None:
    rotas = _rotas()
    assert len(rotas) >= 20 and ("POST", f"{URL}/clientes/1/desbloquear") in rotas


@pytest.mark.parametrize(("papel", "plano"), [("dono", "ativo"), ("analista", "ativo"), ("leitura", "ativo"),
                                              ("dono", "demonstracao"), ("dono", "bloqueado")])
def test_cliente_comum_recebe_404_em_todas_as_rotas(app: FastAPI, app_engine: Engine, papel: str,
                                                    plano: str) -> None:
    acesso = _logado(app, app_engine, papel=papel, plano=plano)
    falhas = []
    with acesso.cliente as c:
        for metodo, url in _rotas():
            r = c.request(metodo, url, json={} if metodo != "GET" else None)
            if r.status_code != 404 or r.json()["detail"]["code"] != "nao_encontrado":
                falhas.append(f"{metodo} {url} → {r.status_code}")
        assert c.get("/api/v1/plano" if plano == "bloqueado" else "/api/v1/me").status_code == 200
    assert falhas == []
    assert _registro(app_engine) == []


def test_da_equipe_sem_confirmar_recebe_403_em_tudo_menos_no_acesso(app: FastAPI, app_engine: Engine) -> None:
    acesso = _equipe(app, app_engine, confirmada=False)
    falhas = []
    with acesso.cliente as c:
        for metodo, url in _rotas():
            if url.startswith(f"{URL}/acesso"):
                continue
            r = c.request(metodo, url, json={} if metodo != "GET" else None)
            if r.status_code != 403 or r.json()["detail"]["code"] != "confirmar_acesso":
                falhas.append(f"{metodo} {url} → {r.status_code}")
        assert c.get(f"{URL}/acesso").json()["confirmado"] is False
    assert falhas == []


def test_o_app_diz_quem_e_da_equipe_so_para_o_atalho(app: FastAPI, app_engine: Engine) -> None:
    with _logado(app, app_engine).cliente as c:
        assert c.get("/api/v1/me").json()["equipe"] is False
    with _equipe(app, app_engine, confirmada=False).cliente as c:
        assert c.get("/api/v1/me").json()["equipe"] is True


# --- confirmação pelo e-mail ----------------------------------------------------------------------

def test_confirmar_pelo_link_abre_por_12_horas_e_so_nesta_sessao(app: FastAPI, app_engine: Engine,
                                                                 relogio: Relogio) -> None:
    acesso = _equipe(app, app_engine, confirmada=False)
    with acesso.cliente as c:
        r = c.post(f"{URL}/acesso/link")
        assert r.status_code == 202 and r.json()["minutos"] == 15
        assert acesso.pessoa.email not in r.text and "•••" in r.json()["email"]
        token = _token_do_email(app_engine)
        with Session(app_engine) as db:
            assert token not in {t.token_hash for t in db.scalars(select(StaffAccessToken))}

        # Outra sessão da MESMA pessoa: o link não serve, e continua valendo para quem pediu.
        with Session(app_engine) as db:
            outro, _ = criar_sessao(db, acesso.pessoa.user_id, persistente=False, workspace_id=None, agora=AGORA)
            db.commit()
        c.cookies.clear()
        c.cookies.set("agro_sessao", outro, path="/api")
        r = c.post(f"{URL}/acesso/confirmar", json={"token": token})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "outro_navegador"
        c.cookies.clear()
        c.cookies.set("agro_sessao", acesso.token, path="/api")

        r = c.post(f"{URL}/acesso/confirmar", json={"token": token})
        assert r.status_code == 200 and r.json()["vale_ate"] == "2026-12-24T04:00:00Z"
        assert c.get(f"{URL}/chamados").status_code == 200
        r = c.post(f"{URL}/acesso/confirmar", json={"token": token})  # uso único
        assert r.status_code == 400 and r.json()["detail"]["code"] == "link_invalido"

        c.cookies.clear()
        c.cookies.set("agro_sessao", outro, path="/api")
        assert c.get(f"{URL}/chamados").status_code == 403  # a outra sessão continua fechada
        c.cookies.clear()
        c.cookies.set("agro_sessao", acesso.token, path="/api")

        relogio.agora = AGORA + timedelta(hours=12)
        assert c.get(f"{URL}/chamados").status_code == 403
    assert _registro(app_engine)[0] == ("entrou", None, None)


def test_link_vencido_trocado_ou_de_outra_pessoa_nao_abre(app: FastAPI, app_engine: Engine,
                                                          relogio: Relogio) -> None:
    a, b = _equipe(app, app_engine, confirmada=False), _equipe(app, app_engine, confirmada=False)
    with a.cliente as c:
        c.post(f"{URL}/acesso/link")
        velho = _token_do_email(app_engine)
        c.post(f"{URL}/acesso/link")
        novo = _token_do_email(app_engine)
        assert c.post(f"{URL}/acesso/confirmar", json={"token": velho}).status_code == 400
        assert b.cliente.post(f"{URL}/acesso/confirmar", json={"token": novo}).status_code == 400
        relogio.agora = AGORA + timedelta(minutes=15)
        assert c.post(f"{URL}/acesso/confirmar", json={"token": novo}).status_code == 400
        assert c.post(f"{URL}/acesso/confirmar", json={"token": "inventado"}).status_code == 400
        assert c.get(f"{URL}/acesso").json()["confirmado"] is False


def test_limite_de_links_por_hora(app: FastAPI, app_engine: Engine) -> None:
    with _equipe(app, app_engine, confirmada=False).cliente as c:
        for _ in range(5):
            assert c.post(f"{URL}/acesso/link").status_code == 202
        r = c.post(f"{URL}/acesso/link")
        assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


def test_com_o_email_desligado_o_painel_nao_abre(monkeypatch: pytest.MonkeyPatch, app_engine: Engine) -> None:
    monkeypatch.delenv("EMAIL_ATIVO", raising=False)
    from app.api.deps import relogio as dependencia

    aplicacao = create_app()
    aplicacao.dependency_overrides[dependencia] = lambda: AGORA
    with _equipe(aplicacao, app_engine, confirmada=False).cliente as c:
        assert c.get(f"{URL}/acesso").json()["email_ligado"] is False
        r = c.post(f"{URL}/acesso/link")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "email_desligado"


def test_sair_do_painel_fecha_sem_sair_do_app(da_equipe: Acesso, app_engine: Engine) -> None:
    c = da_equipe.cliente
    assert c.delete(f"{URL}/acesso").status_code == 204
    assert c.get(f"{URL}/clientes").status_code == 403
    assert c.get("/api/v1/me").status_code == 200
    assert _registro(app_engine) == [("saiu", None, None)]


def test_marcar_e_desmarcar_por_comando(app: FastAPI, app_engine: Engine) -> None:
    acesso = _logado(app, app_engine)
    with acesso.cliente as c:
        codigo, texto = _rodar(app_engine, "marcar-equipe", "--email", acesso.pessoa.email.upper())
        assert codigo == 0 and "agora é da equipe" in texto
        assert _rodar(app_engine, "marcar-equipe", "--email", acesso.pessoa.email)[0] == 1
        assert acesso.pessoa.email in _rodar(app_engine, "listar-equipe")[1]
        c.post(f"{URL}/acesso/link")
        token = _token_do_email(app_engine)
        assert c.post(f"{URL}/acesso/confirmar", json={"token": token}).status_code == 200
        assert c.get(f"{URL}/clientes").status_code == 200

        assert _rodar(app_engine, "desmarcar-equipe", "--email", acesso.pessoa.email)[0] == 0
        assert c.get(f"{URL}/clientes").status_code == 404
        assert _rodar(app_engine, "desmarcar-equipe", "--email", acesso.pessoa.email)[0] == 1
        # Marcar de novo não reabre o que estava confirmado.
        _rodar(app_engine, "marcar-equipe", "--email", acesso.pessoa.email)
        assert c.get(f"{URL}/clientes").status_code == 403
    assert _rodar(app_engine, "marcar-equipe", "--email", "ninguem@exemplo.test")[0] == 1


def test_nenhuma_rota_liga_a_marca_de_equipe() -> None:
    raiz = Path(__file__).resolve().parents[1] / "app"
    usos = [str(p.relative_to(raiz)) for p in raiz.rglob("*.py")
            if re.search(r"is_staff\s*=\s*True|equipe\.marcar\(", p.read_text(encoding="utf-8"))]
    assert sorted(usos) == ["cli.py", "services/equipe.py"]


def test_quem_e_da_equipe_nao_troca_o_email_pela_tela(app: FastAPI, app_engine: Engine) -> None:
    acesso = _logado(app, app_engine)
    corpo = {"email": "outro@exemplo.test", "senha_atual": acesso.pessoa.senha}
    with acesso.cliente as c:
        assert c.post("/api/v1/conta/email", json=corpo).status_code == 202
        with Session(app_engine) as db:
            e = db.scalar(select(EmailOutbox).where(EmailOutbox.kind == "confirmar_email"))
            assert e is not None and e.payload is not None
            token = e.payload["token"]
        _rodar(app_engine, "marcar-equipe", "--email", acesso.pessoa.email)
        r = c.post("/api/v1/conta/email", json=corpo)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "conta_da_equipe"
        # O pedido feito antes da marca também não vale mais.
        assert c.post("/api/v1/conta/email/confirmar", json={"token": token}).status_code == 400
    with Session(app_engine) as db:
        assert db.scalar(select(User.email).where(User.id == acesso.pessoa.user_id)) == acesso.pessoa.email


# --- chamados -------------------------------------------------------------------------------------

def test_fila_do_mais_antigo_para_o_mais_novo_e_insistir_nao_perde_a_vez(
        app: FastAPI, app_engine: Engine, da_equipe: Acesso) -> None:
    ana, bia = _logado(app, app_engine, plano="ativo"), _logado(app, app_engine, plano="demonstracao")
    primeiro = _abrir_chamado(app_engine, ana, agora=AGORA - timedelta(days=2, hours=3))
    segundo = _abrir_chamado(app_engine, bia, agora=AGORA - timedelta(days=2))
    with Session(app_engine) as db:  # Ana insiste depois da Bia
        suporte.escrever(db, ana.workspace_id, ana.pessoa.user_id, primeiro, mensagem="Alguém?", email_equipe=None,
                         agora=AGORA - timedelta(minutes=5))
        db.commit()
    lista = da_equipe.cliente.get(f"{URL}/chamados").json()
    assert [(i["id"], i["espera"], i["fora_do_prazo"]) for i in lista["itens"]] == [
        (primeiro, "2 dias", True), (segundo, "2 dias", False)]  # o prazo de 1 dia útil é só de quem assina
    assert lista["totais"] == {"aberto": 2, "respondido": 0, "resolvido": 0}


def test_ler_responder_e_resolver_pela_tela(app: FastAPI, app_engine: Engine, da_equipe: Acesso) -> None:
    ana = _logado(app, app_engine, plano="ativo")
    n = _abrir_chamado(app_engine, ana, agora=AGORA - timedelta(hours=3))
    c = da_equipe.cliente
    lido = c.get(f"{URL}/chamados/{n}").json()
    assert lido["espera"] == "3 h" and lido["mensagens"][0]["texto"] == "A planilha não sobe."
    assert lido["email_da_pessoa"] == ana.pessoa.email and lido["conta"]["id"] == ana.workspace_id
    assert {"plano", "ultimo_acesso", "ultima_importacao", "itens_usados"} <= set(lido["conta"])

    r = c.post(f"{URL}/chamados/{n}/respostas", json={"mensagem": "  Reenvie, por favor.  "})
    assert r.status_code == 200 and r.json()["estado"] == "respondido" and r.json()["espera"] is None
    assert [m["autor"] for m in r.json()["mensagens"]] == ["cliente", "equipe"]
    # Sem "with": o app já está no ar pelo cliente da equipe (entrar de novo trocaria o engine).
    assert ana.cliente.get("/api/v1/notificacoes").json()["nao_lidas"] == 1
    conversa = ana.cliente.get(f"/api/v1/suporte/chamados/{n}").json()
    assert conversa["mensagens"][1]["texto"] == "Reenvie, por favor."
    with Session(app_engine) as db:
        assert db.scalar(select(func.count()).select_from(EmailOutbox).where(
            EmailOutbox.kind == "suporte_resposta")) == 1

    assert c.post(f"{URL}/chamados/{n}/respostas", json={"mensagem": "  "}).status_code == 422
    assert c.post(f"{URL}/chamados/{n}/resolvido").json()["estado"] == "resolvido"
    assert c.get(f"{URL}/chamados", params={"estado": "resolvido"}).json()["itens"][0]["id"] == n
    for r in (c.get(f"{URL}/chamados/999"), c.post(f"{URL}/chamados/999/resolvido"),
              c.post(f"{URL}/chamados/999/respostas", json={"mensagem": "x"})):
        assert r.status_code == 404
    assert _registro(app_engine) == [
        ("viu_chamado", ana.workspace_id, n), ("respondeu_chamado", ana.workspace_id, n),
        ("resolveu_chamado", ana.workspace_id, n), ("viu_chamados", None, None)]


def test_reabrir_conta_a_espera_de_novo(app: FastAPI, app_engine: Engine, da_equipe: Acesso) -> None:
    ana = _logado(app, app_engine)
    n = _abrir_chamado(app_engine, ana, agora=AGORA - timedelta(days=20))
    da_equipe.cliente.post(f"{URL}/chamados/{n}/resolvido")
    with Session(app_engine) as db:
        suporte.escrever(db, ana.workspace_id, ana.pessoa.user_id, n, mensagem="Voltou.", email_equipe=None,
                         agora=AGORA - timedelta(minutes=10))
        db.commit()
    assert da_equipe.cliente.get(f"{URL}/chamados").json()["itens"][0]["espera"] == "10 min"


def test_o_banco_nao_aceita_aberto_sem_espera(app: FastAPI, app_engine: Engine) -> None:
    n = _abrir_chamado(app_engine, _logado(app, app_engine), agora=AGORA)
    with Session(app_engine) as db, pytest.raises(IntegrityError):
        db.execute(update(SupportTicket).where(SupportTicket.id == n).values(waiting_since=None))


@pytest.mark.parametrize(("chegou", "prazo"), [
    ("2026-12-23T10:00", "2026-12-24T10:00"),  # quarta → quinta
    ("2026-12-25T10:00", "2026-12-28T10:00"),  # sexta → segunda
    ("2026-12-26T10:00", "2026-12-29T00:00"),  # sábado conta de segunda → terça
])
def test_prazo_de_um_dia_util(chegou: str, prazo: str) -> None:
    desde = datetime.fromisoformat(chegou).replace(tzinfo=CUIABA)
    assert painel.prazo_de_resposta(desde, CUIABA) == datetime.fromisoformat(prazo).replace(tzinfo=CUIABA)


@pytest.mark.parametrize(("delta", "texto"), [
    (timedelta(seconds=-5), "agora"), (timedelta(seconds=59), "agora"), (timedelta(minutes=59), "59 min"),
    (timedelta(hours=23, minutes=59), "23 h"), (timedelta(hours=24), "1 dia"), (timedelta(days=9), "9 dias")])
def test_duracao(delta: timedelta, texto: str) -> None:
    assert painel.duracao(delta) == texto


# --- clientes -------------------------------------------------------------------------------------

def test_clientes_busca_filtro_e_linha(app: FastAPI, app_engine: Engine, da_equipe: Acesso) -> None:
    ana = _logado(app, app_engine, plano="ativo", nome_espaco="Conta da Ana")
    _logado(app, app_engine, plano="demonstracao")
    _assinar(app_engine, ana.workspace_id, faturas=(("paga", date(2026, 12, 1)),))
    with Session(app_engine) as db:
        db.execute(update(User).where(User.id == ana.pessoa.user_id).values(name="Ana 100% Silva"))
        db.execute(update(Workspace).where(Workspace.id == ana.workspace_id).values(last_access_at=AGORA))
        db.add_all([Material(workspace_id=ana.workspace_id, code=f"00{i}", location="A")
                    for i in range(3)])
        db.commit()
    c = da_equipe.cliente
    todos = c.get(f"{URL}/clientes").json()
    assert todos["total"] == 3 and todos["itens"][0]["id"] == ana.workspace_id  # acesso mais recente primeiro
    assert [i["da_equipe"] for i in todos["itens"]].count(True) == 1
    linha = c.get(f"{URL}/clientes", params={"busca": "100%"}).json()["itens"]
    assert len(linha) == 1 and linha[0]["nome"] == "Ana 100% Silva" and linha[0]["email"] == ana.pessoa.email
    assert linha[0]["itens_usados"] == 3 and linha[0]["itens_limite"] == 1000
    assert linha[0]["assinatura"] == "em_dia" and linha[0]["ultima_importacao"] is None
    assert c.get(f"{URL}/clientes", params={"busca": "%"}).json()["total"] == 1  # % é texto, não curinga
    demo = c.get(f"{URL}/clientes", params={"filtro": "demonstracao"}).json()
    assert demo["total"] == 1 and demo["itens"][0]["itens_limite"] == 10
    assert c.get(f"{URL}/clientes", params={"filtro": "qualquer"}).status_code == 422


def test_nenhuma_resposta_traz_dado_de_estoque_do_cliente(app: FastAPI, app_engine: Engine,
                                                          da_equipe: Acesso) -> None:
    ana = _logado(app, app_engine)
    with Session(app_engine) as db:
        db.add(Material(workspace_id=ana.workspace_id, code="SKU-SECRETO-1", location="LOCAL-SECRETO",
                        short_description="DESCRICAO-SECRETA"))
        db.commit()
    n = _abrir_chamado(app_engine, ana, agora=AGORA)
    c = da_equipe.cliente
    for url in ("clientes", f"clientes/{ana.workspace_id}", "chamados", f"chamados/{n}", "cobranca", "saude",
                "numeros", "registro", "contadores", "novidades"):
        r = c.get(f"{URL}/{url}")
        assert r.status_code == 200, url
        assert "SECRET" not in r.text, url


def test_cliente_detalhe_e_404(app: FastAPI, app_engine: Engine, da_equipe: Acesso) -> None:
    ana = _logado(app, app_engine, plano="somente_leitura")
    _assinar(app_engine, ana.workspace_id, faturas=(("paga", date(2026, 11, 1)), ("vencida", date(2026, 12, 1))))
    n = _abrir_chamado(app_engine, ana, agora=AGORA)
    c = da_equipe.cliente
    d = c.get(f"{URL}/clientes/{ana.workspace_id}").json()
    assert d["assinatura"] == "vencida" and d["assinatura_detalhe"]["valor"] == "100.00"
    assert [f["situacao"] for f in d["faturas"]] == ["vencida", "paga"]
    assert [x["id"] for x in d["chamados"]] == [n]
    assert d["acoes"] == {"desbloquear": False, "cancelar_exclusao": False}
    for r in (c.get(f"{URL}/clientes/999"), c.post(f"{URL}/clientes/999/desbloquear"),
              c.post(f"{URL}/clientes/999/cancelar-exclusao")):
        assert r.status_code == 404
    assert _registro(app_engine) == [("viu_cliente", ana.workspace_id, None)]


def test_desbloquear_volta_ao_que_as_faturas_dizem(app: FastAPI, app_engine: Engine, da_equipe: Acesso) -> None:
    ana = _logado(app, app_engine, plano="bloqueado")
    _assinar(app_engine, ana.workspace_id, faturas=(("paga", date(2026, 12, 10)),))
    url = f"{URL}/clientes/{ana.workspace_id}/desbloquear"
    r = da_equipe.cliente.post(url)
    assert r.status_code == 200 and r.json()["plano"] == "ativo" and r.json()["acoes"]["desbloquear"] is False
    r = da_equipe.cliente.post(url)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "nao_bloqueada"
    assert _registro(app_engine) == [("desbloqueou_conta", ana.workspace_id, None)]


def test_cancelar_exclusao_devolve_o_acesso(app: FastAPI, app_engine: Engine, da_equipe: Acesso) -> None:
    ana = _logado(app, app_engine)
    with Session(app_engine) as db:
        db.execute(update(User).where(User.id == ana.pessoa.user_id)
                   .values(is_active=False, deletion_requested_at=AGORA - timedelta(days=3)))
        db.commit()
    c = da_equipe.cliente
    linha = c.get(f"{URL}/clientes", params={"filtro": "exclusao_pedida"}).json()["itens"]
    assert [(i["id"], i["exclusao_em"]) for i in linha] == [(ana.workspace_id, "2027-01-04T16:00:00Z")]
    assert c.get(f"{URL}/contadores").json()["clientes"] == 0  # não pede nada da equipe
    url = f"{URL}/clientes/{ana.workspace_id}/cancelar-exclusao"
    assert c.post(url).json()["exclusao_em"] is None
    r = c.post(url)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "sem_exclusao"
    with Session(app_engine) as db:
        assert db.scalar(select(User.is_active).where(User.id == ana.pessoa.user_id)) is True


# --- cobrança -------------------------------------------------------------------------------------

def test_cobranca_vencidas_e_perto_de_vencer(app: FastAPI, app_engine: Engine, da_equipe: Acesso) -> None:
    def conta() -> int:
        return _logado(app, app_engine).workspace_id

    vencida, velha, pendente, sem_proxima, longe, cancelou, voltou = (conta() for _ in range(7))
    _assinar(app_engine, vencida, faturas=(("vencida", HOJE - timedelta(days=1)), ("pendente", HOJE)))
    _assinar(app_engine, velha, faturas=(("vencida", HOJE - timedelta(days=30)),))
    _assinar(app_engine, pendente, faturas=(("paga", date(2026, 11, 30)), ("pendente", HOJE + timedelta(days=7))))
    _assinar(app_engine, sem_proxima, faturas=(("paga", date(2026, 11, 23)),))  # +1 mês = hoje
    _assinar(app_engine, longe, faturas=(("pendente", HOJE + timedelta(days=8)),))
    _assinar(app_engine, cancelou, status="cancelada", active_until=HOJE + timedelta(days=1), canceled_at=AGORA)
    _assinar(app_engine, voltou, status="cancelada", active_until=HOJE + timedelta(days=1), canceled_at=AGORA)
    _assinar(app_engine, voltou, faturas=(("paga", HOJE),))
    d = da_equipe.cliente.get(f"{URL}/cobranca").json()
    assert [(v["conta_id"], v["dias"]) for v in d["vencidas"]] == [(velha, "30 dias"), (vencida, "1 dia")]
    assert d["total_vencido"] == "200.00" and d["assinaturas_ativas"] == 6
    assert [(p["conta_id"], p["dias"], p["tipo"]) for p in d["perto_de_vencer"]] == [
        (sem_proxima, "hoje", "renovacao"), (cancelou, "1 dia", "fim_do_periodo"), (pendente, "7 dias", "renovacao")]
    assert d["ligada"] is False and d["de_teste"] is False
    assert da_equipe.cliente.get(f"{URL}/contadores").json()["cobranca"] == 2


# --- saúde ----------------------------------------------------------------------------------------

def _saude(engine: Engine, pasta: Path, estado: Path | None, *, ligado: bool = True) -> dict:
    with Session(engine) as db:
        return painel.saude(db, email_ligado=ligado, estado_dir=estado, upload_dir=pasta, agora=AGORA)


def test_saude_sem_arquivo_de_backup_e_sem_informacao(app_engine: Engine, tmp_path: Path) -> None:
    s = _saude(app_engine, tmp_path, None)
    assert s["backup"]["estado"] == "sem_informacao" and s["backup"]["em"] is None
    (tmp_path / "backup").write_text("lixo\n")
    assert _saude(app_engine, tmp_path, tmp_path)["backup"]["estado"] == "sem_informacao"
    assert s["email"]["estado"] == s["calculo"]["estado"] == "ok"
    assert Decimal(s["disco"]["total_gb"]) > 0 and 0 <= Decimal(s["disco"]["fracao_usada"]) <= 1
    assert _saude(app_engine, tmp_path, None, ligado=False)["email"]["estado"] == "sem_informacao"
    assert _saude(app_engine, tmp_path / "nao-existe", None)["disco"]["estado"] == "sem_informacao"


@pytest.mark.parametrize(("horas", "segunda", "estado"), [
    (10, "motivo=diario pasta=2026-12-23 r2_bytes=123", "ok"), (10, "motivo=diario pasta=2026-12-23", "atencao"),
    (27, "motivo=diario pasta=2026-12-22 r2_bytes=123", "atencao")])
def test_saude_do_backup(app_engine: Engine, tmp_path: Path, horas: int, segunda: str, estado: str) -> None:
    em = AGORA - timedelta(hours=horas)
    (tmp_path / "backup").write_text(f"{em:%Y-%m-%dT%H:%M:%SZ}\n{segunda}\n")
    b = _saude(app_engine, tmp_path, tmp_path)["backup"]
    assert b["estado"] == estado and b["em"] == f"{em:%Y-%m-%dT%H:%M:%SZ}"


def test_saude_das_filas(app: FastAPI, app_engine: Engine, tmp_path: Path) -> None:
    ws = _logado(app, app_engine).workspace_id
    with Session(app_engine) as db:
        db.add(EmailOutbox(kind="demo_aviso", idempotency_key="a", to_email="a@exemplo.test", to_hash="0" * 64,
                           payload={}, status="pendente", next_attempt_at=AGORA,
                           created_at=AGORA - timedelta(minutes=16)))
        db.add(EmailOutbox(kind="suporte_resposta", idempotency_key="b", to_hash="0" * 64, status="falhou",
                           next_attempt_at=AGORA, created_at=AGORA, finished_at=AGORA, last_error="smtp_5xx"))
        db.add(CalculoFila(workspace_id=ws, kind="visao_geral", status="falhou", data_version=1, attempts=3,
                           requested_at=AGORA, next_attempt_at=AGORA, finished_at=AGORA, last_error="MemoryError"))
        db.commit()
    s = _saude(app_engine, tmp_path, None)
    assert s["email"]["estado"] == "atencao" and "16 min" in s["email"]["frase"] and s["email"]["na_fila"] == 1
    assert s["email"]["ultimas_falhas"][0]["tipo"] == "Resposta do suporte"
    assert s["calculo"]["estado"] == "atencao" and s["calculo"]["ultimas_falhas"][0]["conta_id"] == ws
    assert s["atencao"] == 2 and s["sem_informacao"] == 1


# --- números --------------------------------------------------------------------------------------

def test_numeros_sem_conta_nova_nao_tem_percentual(da_equipe: Acesso) -> None:
    d = da_equipe.cliente.get(f"{URL}/numeros").json()  # só existe a conta da equipe, que não entra
    assert d["periodo"] == {"contas_novas": 0, "viraram_assinatura": 0, "percentual": None, "cancelamentos": 0}
    assert [m["mes"] for m in d["meses"]] == ["2026-12", "2026-11", "2026-10", "2026-09", "2026-08", "2026-07"]
    assert d["hoje"]["contas"] == 0


def test_numeros_contam_a_conta_apagada_e_nao_a_de_teste(app: FastAPI, app_engine: Engine, da_equipe: Acesso,
                                                         tmp_path: Path) -> None:
    def conta(criada: datetime, plano: str) -> int:
        ws = _logado(app, app_engine, plano=plano).workspace_id
        with Session(app_engine) as db:
            db.execute(update(Workspace).where(Workspace.id == ws).values(created_at=criada))
            db.commit()
        return ws

    dez, nov = datetime(2026, 12, 5, tzinfo=UTC), datetime(2026, 11, 5, tzinfo=UTC)
    conta(dez, "demonstracao")
    # 01/12 às 02:00 UTC ainda é 30/11 em Cuiabá.
    conta(datetime(2026, 12, 1, 2, tzinfo=UTC), "demonstracao")
    paga = conta(nov, "ativo")
    _assinar(app_engine, paga, pago_em=date(2026, 12, 2))
    apagada, teste = conta(nov, "ativo"), conta(nov, "ativo")
    _assinar(app_engine, apagada, pago_em=date(2026, 11, 10), status="cancelada",
             canceled_at=datetime(2026, 12, 10, tzinfo=UTC))
    _assinar(app_engine, teste, pago_em=date(2026, 11, 10))
    antes = da_equipe.cliente.get(f"{URL}/numeros").json()
    with Session(app_engine) as db:
        for ws, registrar in ((apagada, True), (teste, False)):
            espaco = db.get(Workspace, ws)
            assert espaco is not None
            demonstracao.apagar_espaco(db, tmp_path, espaco, agora=AGORA, avisar=False, registrar=registrar)
        db.commit()
        guardada = db.scalars(select(ClosedAccount)).one()
        assert guardada.account_ref == apagada and guardada.first_paid_on == date(2026, 11, 10)
        assert {c.name for c in ClosedAccount.__table__.c} == {
            "id", "account_ref", "opened_at", "first_paid_on", "canceled_at", "closed_at"}
    d = da_equipe.cliente.get(f"{URL}/numeros").json()
    assert antes["periodo"]["contas_novas"] == 5 and d["periodo"]["contas_novas"] == 4
    assert d["periodo"] == {"contas_novas": 4, "viraram_assinatura": 2, "percentual": "50", "cancelamentos": 1}
    assert d["meses"][:2] == [
        {"mes": "2026-12", "contas_novas": 1, "viraram_assinatura": 1, "cancelamentos": 1},
        {"mes": "2026-11", "contas_novas": 3, "viraram_assinatura": 1, "cancelamentos": 0}]
    assert d["hoje"] == {"contas": 3, "demonstracao": 2, "ativo": 1, "somente_leitura": 0, "bloqueado": 0,
                         "assinaturas_ativas": 1, "valor_mensal": "100.00"}


def test_conta_paga_apagada_sem_cancelar_conta_como_cancelamento(app: FastAPI, app_engine: Engine,
                                                                 tmp_path: Path) -> None:
    ws = _logado(app, app_engine).workspace_id
    _assinar(app_engine, ws)
    with Session(app_engine) as db:
        espaco = db.get(Workspace, ws)
        assert espaco is not None
        demonstracao.apagar_espaco(db, tmp_path, espaco, agora=AGORA, avisar=False)
        db.commit()
        assert db.scalars(select(ClosedAccount.canceled_at)).one() == AGORA


# --- novidades e registro -------------------------------------------------------------------------

def test_publicar_e_tirar_novidade(app: FastAPI, app_engine: Engine, da_equipe: Acesso) -> None:
    c = da_equipe.cliente
    r = c.post(f"{URL}/novidades", json={"titulo": " Suporte no ar ", "texto": "Abra um chamado.",
                                         "link": "/app/suporte"})
    assert r.status_code == 201 and r.json()["titulo"] == "Suporte no ar"
    n = r.json()["id"]
    cliente = _logado(app, app_engine).cliente
    assert cliente.get("/api/v1/notificacoes").json()["itens"][0]["titulo"] == "Suporte no ar"
    assert c.delete(f"{URL}/novidades/{n}").status_code == 204
    assert cliente.get("/api/v1/notificacoes").json()["itens"] == []
    assert c.delete(f"{URL}/novidades/{n}").status_code == 404
    for ruim in ({"titulo": "", "texto": "x"}, {"titulo": "x", "texto": "y" * 1001},
                 {"titulo": "x", "texto": "y", "link": "javascript:alert(1)"}):
        assert c.post(f"{URL}/novidades", json=ruim).status_code == 422
    with Session(app_engine) as db:
        assert db.scalar(select(func.count()).select_from(News)) == 1
    assert _registro(app_engine) == [("publicou_novidade", None, n), ("removeu_novidade", None, n)]


def test_registro_nao_repete_leitura_e_sobrevive_a_conta_apagada(
        app: FastAPI, app_engine: Engine, da_equipe: Acesso, relogio: Relogio, tmp_path: Path) -> None:
    ana = _logado(app, app_engine)
    c = da_equipe.cliente
    for minutos in (0, 9, 11):
        relogio.agora = AGORA + timedelta(minutes=minutos)
        c.get(f"{URL}/clientes/{ana.workspace_id}")
    assert _registro(app_engine) == [("viu_cliente", ana.workspace_id, None)] * 2
    lido = c.get(f"{URL}/registro").json()
    assert lido["total"] == 2 and lido["itens"][0]["conta_nome"] == "Pessoa de teste"
    assert lido["itens"][0]["quem"] == "Equipe Teste" and lido["itens"][0]["em"] == "2026-12-23T16:11:00Z"
    with Session(app_engine) as db:
        espaco = db.get(Workspace, ana.workspace_id)
        assert espaco is not None
        demonstracao.apagar_espaco(db, tmp_path, espaco, agora=AGORA, avisar=False)
        db.commit()
    item = c.get(f"{URL}/registro").json()["itens"][0]
    assert item["conta_id"] == ana.workspace_id and item["conta_nome"] is None
    with Session(app_engine) as db:
        assert equipe.apagar_antigos(db, agora=AGORA + timedelta(days=365, minutes=5)) == 1
        db.rollback()


def test_o_registro_nao_guarda_nome_email_nem_texto_do_cliente(app: FastAPI, app_engine: Engine,
                                                               da_equipe: Acesso) -> None:
    ana = _logado(app, app_engine)
    n = _abrir_chamado(app_engine, ana, agora=AGORA, titulo="TITULO-SECRETO")
    da_equipe.cliente.get(f"{URL}/chamados/{n}")
    da_equipe.cliente.post(f"{URL}/chamados/{n}/respostas", json={"mensagem": "TEXTO-SECRETO"})
    with app_engine.connect() as conn:
        tudo = str(conn.execute(text("SELECT * FROM staff_log")).all())
    assert "SECRETO" not in tudo and ana.pessoa.email not in tudo and "Pessoa de teste" not in tudo
