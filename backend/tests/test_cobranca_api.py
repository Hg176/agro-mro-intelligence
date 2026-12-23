"""Assinatura pelo Asaas (cliente falso): assinar, webhook, regras de estado, cancelar, bloqueio,
acesso cruzado e o que nunca pode acontecer (cobrar em dobro, evento antigo rebaixar, token errado)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.deps import relogio
from app.main import create_app
from app.models import PaymentRecord, PaymentWebhookEvent, Subscription, SubscriptionInvoice, Workspace
from app.services import asaas, cobranca, demonstracao
from tests.sessao_teste import cliente_logado

AGORA = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
TOKEN = "t" * 40
# CPF e CNPJ válidos e fictícios (gerados para teste).
CPF = "529.982.247-25"
CNPJ = "11.222.333/0001-81"


class AsaasFalso:
    def __init__(self) -> None:
        self.chamadas: list[str] = []
        self.falhar_em: str | None = None
        self.recusar_em: str | None = None
        self.n = 0
        self.assinaturas: dict[str, dict[str, Any]] = {}
        self.clientes: dict[str, dict[str, Any]] = {}

    def _passo(self, nome: str) -> None:
        self.chamadas.append(nome)
        if self.falhar_em == nome:
            raise asaas.AsaasIncerto("teste")
        if self.recusar_em == nome:
            raise asaas.AsaasRecusou(400, ["invalid_cpfCnpj"])

    def criar_cliente(self, *, nome: str, documento: str, email: str, referencia: str) -> dict[str, Any]:
        self._passo("criar_cliente")
        self.n += 1
        c = {"id": f"cus_{self.n}", "externalReference": referencia}
        self.clientes[c["id"]] = c
        return c

    def buscar_clientes(self, *, referencia: str) -> list[dict[str, Any]]:
        self._passo("buscar_clientes")
        return [c for c in self.clientes.values() if c["externalReference"] == referencia]

    def criar_assinatura(self, *, cliente: str, valor: str, vencimento: str, descricao: str,
                         referencia: str) -> dict[str, Any]:
        self._passo("criar_assinatura")
        self.n += 1
        a = {"id": f"sub_{self.n}", "externalReference": referencia, "vencimento": vencimento, "valor": valor}
        self.assinaturas[a["id"]] = a
        return a

    def buscar_assinaturas(self, *, referencia: str) -> list[dict[str, Any]]:
        self._passo("buscar_assinaturas")
        return [a for a in self.assinaturas.values() if a["externalReference"] == referencia]

    def cobrancas_da_assinatura(self, assinatura: str) -> list[dict[str, Any]]:
        self._passo("cobrancas")
        a = self.assinaturas[assinatura]
        return [{"id": f"pay_{assinatura}_1", "subscription": assinatura, "value": 100, "dueDate": a["vencimento"],
                 "status": "PENDING", "billingType": "UNDEFINED",
                 "invoiceUrl": f"https://sandbox.asaas.com/i/{assinatura}"}]

    def remover_assinatura(self, assinatura: str) -> dict[str, Any]:
        self._passo("remover")
        return {"deleted": True, "id": assinatura}


@pytest.fixture
def ligado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASAAS_AMBIENTE", "sandbox")
    monkeypatch.setenv("ASAAS_API_KEY", "$aact_hmlg_" + "x" * 30)
    monkeypatch.setenv("ASAAS_WEBHOOK_TOKEN", TOKEN)


def _app(falso: AsaasFalso) -> FastAPI:
    app = create_app()
    app.state.cliente_asaas = falso
    app.dependency_overrides[relogio] = lambda: AGORA
    return app


def _evento(app: FastAPI, evento: str, payment: dict[str, Any] | None = None, *, eid: str | None = None,
            subscription: dict[str, Any] | None = None, token: str = TOKEN) -> Any:
    corpo: dict[str, Any] = {"id": eid or f"evt_{evento}_{(payment or subscription or {}).get('id')}", "event": evento}
    if payment is not None:
        corpo["payment"] = payment
    if subscription is not None:
        corpo["subscription"] = subscription
    with TestClient(app) as c:
        return c.post("/api/v1/pagamentos/asaas", json=corpo, headers={"asaas-access-token": token})


def _pagamento(sub: str, n: int = 1, *, vencimento: str = "2026-12-22", status: str = "PENDING") -> dict[str, Any]:
    return {"id": f"pay_{sub}_{n}", "subscription": sub, "value": 100, "dueDate": vencimento, "status": status,
            "billingType": "PIX", "paymentDate": vencimento, "invoiceUrl": f"https://sandbox.asaas.com/i/{sub}{n}"}


def _estado(engine: Engine, ws: int) -> str:
    with Session(engine) as db:
        return db.scalar(select(Workspace.plan_state).where(Workspace.id == ws))


def _assinar(app: FastAPI, engine: Engine, plano: str = "demonstracao"):  # noqa: ANN202
    acesso = cliente_logado(app, engine, plano=plano)
    with acesso.cliente as c:
        r = c.post("/api/v1/plano/assinatura", json={"documento": CPF})
    assert r.status_code == 200, r.text
    return acesso, r.json()


# --- documento ------------------------------------------------------------------------------------

def test_cpf_e_cnpj_validos_e_mascarados() -> None:
    assert cobranca.validar_documento(CPF) == ("52998224725", "***.982.247-**")
    assert cobranca.validar_documento("11222333000181") == ("11222333000181", "**.222.333/0001-**")
    for ruim in ("529.982.247-24", "111.111.111-11", "1234", "11.222.333/0001-80", "x" * 40):
        with pytest.raises(cobranca.DocumentoInvalido):
            cobranca.validar_documento(ruim)


def test_mais_um_mes_no_fim_do_mes() -> None:
    assert cobranca.mais_um_mes(date(2026, 1, 31)) == date(2026, 2, 28)
    assert cobranca.mais_um_mes(date(2026, 12, 3)) == date(2027, 1, 3)


# --- assinar --------------------------------------------------------------------------------------

def test_cobranca_desligada_sem_chave(app_engine: Engine) -> None:
    acesso = cliente_logado(create_app(), app_engine, plano="demonstracao")
    with acesso.cliente as c:
        assert c.get("/api/v1/plano").json()["assinatura_disponivel"] is False
        r = c.post("/api/v1/plano/assinatura", json={"documento": CPF})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "cobranca_desligada"


def test_assinar_cria_e_devolve_a_fatura_do_asaas(ligado: None, app_engine: Engine) -> None:
    falso = AsaasFalso()
    app = _app(falso)
    acesso, d = _assinar(app, app_engine)
    assert d == {"url_pagamento": "https://sandbox.asaas.com/i/sub_2"}
    assert falso.chamadas == ["criar_cliente", "criar_assinatura", "cobrancas"]
    assert falso.assinaturas["sub_2"]["vencimento"] == "2026-12-22" and falso.assinaturas["sub_2"]["valor"] == "100.00"
    # Ainda não pagou: continua demonstração.
    assert _estado(app_engine, acesso.workspace_id) == "demonstracao"
    with acesso.cliente as c:
        p = c.get("/api/v1/plano").json()
        # Clicar de novo não cria outra assinatura: devolve a mesma fatura.
        de_novo = c.post("/api/v1/plano/assinatura", json={"documento": CNPJ}).json()
    assert de_novo == d and falso.chamadas.count("criar_assinatura") == 1
    assert p["assinatura_disponivel"] is True
    assert p["assinatura"]["estado"] == "aguardando_pagamento"
    assert p["assinatura"]["documento"] == "***.982.247-**"
    assert p["assinatura"]["pagar_url"] == d["url_pagamento"]
    assert p["faturas"][0]["situacao"] == "pendente"


def test_documento_invalido_400_sem_chamar_o_asaas(ligado: None, app_engine: Engine) -> None:
    falso = AsaasFalso()
    acesso = cliente_logado(_app(falso), app_engine, plano="demonstracao")
    with acesso.cliente as c:
        r = c.post("/api/v1/plano/assinatura", json={"documento": "123.456.789-00"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "documento_invalido"
    assert falso.chamadas == []


def test_so_o_dono_assina(ligado: None, app_engine: Engine) -> None:
    acesso = cliente_logado(_app(AsaasFalso()), app_engine, plano="demonstracao", papel="analista")
    with acesso.cliente as c:
        r = c.post("/api/v1/plano/assinatura", json={"documento": CPF})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "so_o_dono"


def test_sem_resposta_nao_tenta_de_novo_e_retoma_sem_duplicar(ligado: None, app_engine: Engine) -> None:
    falso = AsaasFalso()
    falso.falhar_em = "criar_assinatura"
    app = _app(falso)
    acesso = cliente_logado(app, app_engine, plano="demonstracao")
    with acesso.cliente as c:
        r = c.post("/api/v1/plano/assinatura", json={"documento": CPF})
        assert r.status_code == 503 and r.json()["detail"]["code"] == "cobranca_incerta"
        assert falso.chamadas == ["criar_cliente", "criar_assinatura"]  # uma vez só
        # O Asaas tinha criado mesmo assim (resposta perdida): a próxima tentativa acha pela referência.
        with Session(app_engine) as db:
            ref = db.scalar(select(Subscription.external_reference).where(
                Subscription.workspace_id == acesso.workspace_id))
        falso.assinaturas["sub_9"] = {"id": "sub_9", "externalReference": ref, "vencimento": "2026-12-22",
                                      "valor": "100.00"}
        falso.falhar_em = None
        r2 = c.post("/api/v1/plano/assinatura", json={"documento": CPF})
    assert r2.status_code == 200 and r2.json()["url_pagamento"].endswith("sub_9")
    assert falso.chamadas[2:] == ["buscar_assinaturas", "cobrancas"]


def test_recusa_do_asaas_libera_para_tentar_de_novo(ligado: None, app_engine: Engine) -> None:
    falso = AsaasFalso()
    falso.recusar_em = "criar_cliente"
    acesso = cliente_logado(_app(falso), app_engine, plano="demonstracao")
    with acesso.cliente as c:
        r = c.post("/api/v1/plano/assinatura", json={"documento": CPF})
    assert r.status_code == 502 and r.json()["detail"]["code"] == "cobranca_recusada"
    with Session(app_engine) as db:
        assert db.scalar(select(Subscription).where(Subscription.workspace_id == acesso.workspace_id)) is None


# --- webhook --------------------------------------------------------------------------------------

def test_webhook_token_errado_401_e_sem_csrf_quando_certo(ligado: None, app_engine: Engine) -> None:
    app = _app(AsaasFalso())
    assert _evento(app, "PAYMENT_CREATED", {"id": "x"}, token="errado").status_code == 401
    r = _evento(app, "PAYMENT_CREATED", {"id": "pay_desconhecido", "subscription": "sub_nao_nossa"})
    assert r.status_code == 200
    with Session(app_engine) as db:
        assert db.scalar(select(PaymentWebhookEvent.result).where(
            PaymentWebhookEvent.gateway_payment_id == "pay_desconhecido")) == "ignorado_desconhecida"


def test_webhook_desligado_401(app_engine: Engine) -> None:
    app = create_app()
    assert _evento(app, "PAYMENT_CREATED", {"id": "x"}).status_code == 401


def test_pagamento_confirmado_ativa_e_evento_repetido_nao_reaplica(ligado: None, app_engine: Engine) -> None:
    app = _app(AsaasFalso())
    acesso, _ = _assinar(app, app_engine)
    assert _evento(app, "PAYMENT_CONFIRMED", _pagamento("sub_2", status="CONFIRMED"), eid="evt_1").status_code == 200
    assert _estado(app_engine, acesso.workspace_id) == "ativo"
    # Repetido (Asaas entrega "pelo menos uma vez"): 200 e nada muda.
    assert _evento(app, "PAYMENT_CONFIRMED", _pagamento("sub_2", status="CONFIRMED"), eid="evt_1").status_code == 200
    with Session(app_engine) as db:
        assert db.scalar(select(PaymentWebhookEvent.result).where(PaymentWebhookEvent.gateway_event_id == "evt_1")) == "aplicado"
        sub = db.scalar(select(Subscription).where(Subscription.workspace_id == acesso.workspace_id))
        assert sub.status == "ativa" and sub.first_paid_at == date(2026, 12, 22)
    with acesso.cliente as c:
        p = c.get("/api/v1/plano").json()
        assert c.post("/api/v1/plano/assinatura", json={"documento": CPF}).json()["detail"]["code"] == "ja_assinante"
    assert p["estado"] == "ativo" and p["assinatura"]["assinante_desde"] == "2026-12-22"
    assert p["faturas"][0] == {"id": p["faturas"][0]["id"], "vencimento": "2026-12-22", "valor": "100.00",
                               "forma": "PIX", "situacao": "paga", "pago_em": "2026-12-22", "url": None}


def test_duas_vencidas_precisa_pagar_as_duas(ligado: None, app_engine: Engine) -> None:
    app = _app(AsaasFalso())
    acesso, _ = _assinar(app, app_engine)
    ws = acesso.workspace_id
    _evento(app, "PAYMENT_CONFIRMED", _pagamento("sub_2", 1, status="CONFIRMED"))
    _evento(app, "PAYMENT_OVERDUE", _pagamento("sub_2", 2, vencimento="2027-01-22", status="OVERDUE"))
    _evento(app, "PAYMENT_OVERDUE", _pagamento("sub_2", 3, vencimento="2027-02-22", status="OVERDUE"))
    assert _estado(app_engine, ws) == "somente_leitura"
    with acesso.cliente as c:
        # Pagar e liberar leva à vencida mais antiga.
        assert c.get("/api/v1/plano").json()["assinatura"]["pagar_url"].endswith("sub_23"[:0] + "sub_22")
    _evento(app, "PAYMENT_RECEIVED", _pagamento("sub_2", 2, vencimento="2027-01-22", status="RECEIVED"))
    assert _estado(app_engine, ws) == "somente_leitura"
    _evento(app, "PAYMENT_RECEIVED", _pagamento("sub_2", 3, vencimento="2027-02-22", status="RECEIVED"))
    assert _estado(app_engine, ws) == "ativo"


def test_estorno_bloqueia_e_so_o_suporte_desbloqueia(ligado: None, app_engine: Engine) -> None:
    app = _app(AsaasFalso())
    acesso, _ = _assinar(app, app_engine)
    _evento(app, "PAYMENT_CONFIRMED", _pagamento("sub_2", status="CONFIRMED"))
    _evento(app, "PAYMENT_CHARGEBACK_REQUESTED", _pagamento("sub_2", status="CHARGEBACK_REQUESTED"), eid="evt_cb")
    assert _estado(app_engine, acesso.workspace_id) == "bloqueado"
    with acesso.cliente as c:
        assert c.get("/api/v1/materiais").status_code == 403
        assert c.get("/api/v1/materiais").json()["detail"]["code"] == "conta_bloqueada"
        assert c.get("/api/v1/me").status_code == 200
        assert c.get("/api/v1/plano").json()["estado"] == "bloqueado"
    # Pagar de novo não desbloqueia sozinho.
    _evento(app, "PAYMENT_RECEIVED", _pagamento("sub_2", 2, status="RECEIVED"))
    assert _estado(app_engine, acesso.workspace_id) == "bloqueado"
    with Session(app_engine) as db:
        assert cobranca.desbloquear(db, acesso.workspace_id, hoje=date(2026, 12, 23)) == "ativo"
        db.commit()


def test_cancelar_fica_ativo_ate_o_fim_do_periodo_e_depois_leitura(ligado: None, app_engine: Engine) -> None:
    falso = AsaasFalso()
    app = _app(falso)
    acesso, _ = _assinar(app, app_engine)
    ws = acesso.workspace_id
    _evento(app, "PAYMENT_CONFIRMED", _pagamento("sub_2", status="CONFIRMED"))
    _evento(app, "PAYMENT_CREATED", _pagamento("sub_2", 2, vencimento="2027-01-22"))
    with acesso.cliente as c:
        r = c.post("/api/v1/plano/assinatura/cancelar")
    assert r.status_code == 200 and r.json() == {"ativo_ate": "2027-01-22"}
    assert "remover" in falso.chamadas
    assert _estado(app_engine, ws) == "ativo"
    with Session(app_engine) as db:
        assert db.scalar(select(SubscriptionInvoice.status).where(
            SubscriptionInvoice.gateway_payment_id == "pay_sub_2_2")) == "removida"
        assert cobranca.encerrar_periodos_pagos(db, hoje=date(2027, 1, 21)) == 0
        assert cobranca.encerrar_periodos_pagos(db, hoje=date(2027, 1, 22)) == 1
        db.commit()
    assert _estado(app_engine, ws) == "somente_leitura"
    # O SUBSCRIPTION_DELETED que chega depois (já fora do período pago) não muda nada.
    app.dependency_overrides[relogio] = lambda: datetime(2027, 1, 23, 15, 0, tzinfo=UTC)
    _evento(app, "SUBSCRIPTION_DELETED", subscription={"id": "sub_2", "externalReference": "x"})
    assert _estado(app_engine, ws) == "somente_leitura"


def test_evento_de_assinatura_antiga_nao_rebaixa(ligado: None, app_engine: Engine) -> None:
    """O bug do laboratório: evento velho rebaixava o cliente."""
    app = _app(AsaasFalso())
    acesso, _ = _assinar(app, app_engine)
    ws = acesso.workspace_id
    _evento(app, "PAYMENT_CONFIRMED", _pagamento("sub_2", status="CONFIRMED"))
    with acesso.cliente as c:
        c.post("/api/v1/plano/assinatura/cancelar")
    with Session(app_engine) as db:  # nova assinatura, paga
        db.execute(Subscription.__table__.update().where(Subscription.workspace_id == ws)
                   .values(active_until=date(2026, 12, 1)))
        db.commit()
    with acesso.cliente as c:
        url = c.post("/api/v1/plano/assinatura", json={"documento": CPF}).json()["url_pagamento"]
    assert url.endswith("sub_4")
    _evento(app, "PAYMENT_CONFIRMED", _pagamento("sub_4", status="CONFIRMED"))
    assert _estado(app_engine, ws) == "ativo"
    _evento(app, "PAYMENT_OVERDUE", _pagamento("sub_2", 7, vencimento="2027-01-22", status="OVERDUE"))
    assert _estado(app_engine, ws) == "ativo"


def test_mais_anos_no_29_de_fevereiro() -> None:
    assert cobranca.mais_anos(date(2028, 2, 29), 5) == date(2033, 2, 28)
    assert cobranca.mais_anos(date(2026, 12, 23), 5) == date(2031, 12, 23)


def test_espaco_apagado_guarda_os_pagamentos_por_5_anos(ligado: None, app_engine: Engine, tmp_path: Path) -> None:
    """Decisão do Hugo (12/12/2026): pagamentos ficam 5 anos depois da exclusão da conta. Só as faturas
    pagas ou estornadas, sem nome nem e-mail; a tarefa diária apaga depois dos 5 anos."""
    falso = AsaasFalso()
    app = _app(falso)
    acesso, _ = _assinar(app, app_engine)
    ws = acesso.workspace_id
    _evento(app, "PAYMENT_CONFIRMED", _pagamento("sub_2", status="CONFIRMED"))
    _evento(app, "PAYMENT_CREATED", _pagamento("sub_2", 2, vencimento="2027-01-22"))
    with acesso.cliente as c:
        assert c.post("/api/v1/plano/assinatura/cancelar").status_code == 200
    with Session(app_engine) as db:
        espaco = db.scalar(select(Workspace).where(Workspace.id == ws))
        demonstracao.apagar_espaco(db, tmp_path, espaco, agora=AGORA, avisar=False)
        db.commit()
    with Session(app_engine) as db:
        assert db.scalar(select(Workspace.id).where(Workspace.id == ws)) is None
        assert db.scalar(select(Subscription.id).where(Subscription.workspace_id == ws)) is None
        registros = list(db.scalars(select(PaymentRecord).where(PaymentRecord.external_reference.like(f"ws{ws}-%"))))
        assert [(r.gateway_payment_id, r.status, str(r.value), r.paid_on) for r in registros] == [
            ("pay_sub_2_1", "paga", "100.00", date(2026, 12, 22))]
        r = registros[0]
        assert r.document_masked == "***.982.247-**" and r.gateway_subscription_id == "sub_2"
        assert r.gateway_customer_id == "cus_1" and r.keep_until == date(2031, 12, 22)
        assert not {"name", "email", "user_id", "workspace_id"} & set(PaymentRecord.__table__.c.keys())
        assert cobranca.apagar_pagamentos_vencidos(db, hoje=date(2031, 12, 22)) == 0
        assert cobranca.apagar_pagamentos_vencidos(db, hoje=date(2031, 12, 23)) >= 1
        db.commit()
        assert db.scalar(select(PaymentRecord.id).where(PaymentRecord.gateway_payment_id == "pay_sub_2_1")) is None


def test_assinatura_aberta_impede_excluir_conta(ligado: None, app_engine: Engine) -> None:
    app = _app(AsaasFalso())
    acesso, _ = _assinar(app, app_engine)
    with acesso.cliente as c:
        r = c.post("/api/v1/conta/excluir", json={"senha_atual": "senha-de-teste-123", "confirmacao": "EXCLUIR"})
    assert r.status_code in (400, 409)
    if r.status_code == 409:
        assert r.json()["detail"]["code"] == "assinatura_aberta"


def test_acesso_cruzado_outro_espaco_nao_ve_nem_cancela(ligado: None, app_engine: Engine) -> None:
    app = _app(AsaasFalso())
    a, _ = _assinar(app, app_engine)
    b = cliente_logado(app, app_engine, plano="demonstracao")
    with b.cliente as c:
        p = c.get("/api/v1/plano").json()
        r = c.post("/api/v1/plano/assinatura/cancelar")
    assert p["assinatura"] is None and p["faturas"] == []
    assert r.status_code == 409 and r.json()["detail"]["code"] == "sem_assinatura"
    with Session(app_engine) as db:
        assert db.scalar(select(Subscription.status).where(Subscription.workspace_id == a.workspace_id)) \
            == "aguardando_pagamento"


def test_sino_avisa_o_dono_de_fatura_vencida_e_paga_uma_vez(ligado: None, app_engine: Engine) -> None:
    from app.models import Notification

    app = _app(AsaasFalso())
    acesso, _ = _assinar(app, app_engine)
    _evento(app, "PAYMENT_CONFIRMED", _pagamento("sub_2", 1, status="CONFIRMED"), eid="e1")
    _evento(app, "PAYMENT_OVERDUE", _pagamento("sub_2", 2, vencimento="2027-01-22", status="OVERDUE"), eid="e2")
    _evento(app, "PAYMENT_OVERDUE", _pagamento("sub_2", 2, vencimento="2027-01-22", status="OVERDUE"), eid="e3")
    with Session(app_engine) as db:
        avisos = list(db.scalars(select(Notification).where(Notification.workspace_id == acesso.workspace_id)
                                 .order_by(Notification.id)))
    assert [(a.title, a.user_id, a.link) for a in avisos] == [
        ("Pagamento confirmado", acesso.pessoa.user_id, "/app/plano"),
        ("Fatura vencida", acesso.pessoa.user_id, "/app/plano")]
    assert avisos[1].body.startswith("A fatura de R$ 100,00 venceu em 22/01/2027.")
