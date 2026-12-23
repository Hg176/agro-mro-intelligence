"""Sino de notificações (/api/v1/notificacoes e app.services.notificacoes) no PostgreSQL.

Casos de controle depois do cálculo, preferências por alerta, novidades para todos, lembrete de
vencimento, limpeza e acesso cruzado (aviso de outra pessoa ou de outro espaço = 404)."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app import cli
from app.api.deps import relogio
from app.db.base import make_sessionmaker
from app.main import create_app
from app.models import (
    AlertState,
    MaterialMasterData,
    News,
    Notification,
    Subscription,
    SubscriptionInvoice,
    Workspace,
)
from app.services import notificacoes, visao_geral
from tests.sessao_teste import cliente_logado, criar_espaco, criar_pessoa, vincular
from tests.test_visao_geral import semear

URL = "/api/v1/notificacoes"
AGORA = datetime(2026, 12, 23, 13, 0, tzinfo=UTC)
HOJE = date(2026, 12, 23)


def _app() -> FastAPI:
    app = create_app()
    app.dependency_overrides[relogio] = lambda: AGORA
    return app


def _pos(mid: int, code: str, *sinais: str) -> dict:
    return {"posicao": {"material_id": mid, "code": code, "location": "ALM1"}, "sinais": list(sinais)}


def _avisos(engine: Engine, ws: int, user_id: int | None = None) -> list[Notification]:
    with Session(engine) as db:
        q = select(Notification).where(Notification.workspace_id == ws)
        if user_id is not None:
            q = q.where(Notification.user_id == user_id)
        return list(db.scalars(q.order_by(Notification.id)))


def _membros(engine: Engine, ws: int, n: int = 2, *, inativo: bool = False) -> list[int]:
    with Session(engine) as db:
        ids = []
        for i in range(n):
            p = criar_pessoa(db, ativo=not (inativo and i == n - 1))
            vincular(db, ws, p.user_id, "dono" if i == 0 else "analista")
            ids.append(p.user_id)
        db.commit()
    return ids


def _registrar(engine: Engine, ws: int, versao: int, posicoes: list[dict]) -> int:
    with Session(engine) as db:
        n = notificacoes.registrar_calculo(db, ws, versao, posicoes, agora=AGORA)
        db.commit()
    return n


# --- casos de controle ----------------------------------------------------------------------------

def test_primeiro_calculo_so_guarda_o_ponto_de_partida(app_engine: Engine) -> None:
    with Session(app_engine) as db:
        ws = criar_espaco(db)
        db.commit()
    _membros(app_engine, ws)
    assert _registrar(app_engine, ws, 1, [_pos(1, "0001", "AM-EST-001")]) == 0
    assert _avisos(app_engine, ws) == []
    with Session(app_engine) as db:
        estados = {e.case_code: e.material_ids for e in db.scalars(select(AlertState).where(AlertState.workspace_id == ws))}
    assert estados["AM-EST-001"] == [1] and estados["AM-REP-001"] == []
    # Regra pendente (não marca posição): fica de fora do sino.
    assert "AM-DAD-001" not in estados and "AM-DAD-002" not in estados


def test_avisa_so_as_posicoes_que_entraram_uma_vez_por_versao(app_engine: Engine) -> None:
    with Session(app_engine) as db:
        ws = criar_espaco(db)
        db.commit()
    dono, analista, inativo = _membros(app_engine, ws, 3, inativo=True)
    _registrar(app_engine, ws, 1, [_pos(1, "0001", "AM-EST-001"), _pos(2, "0002")])
    posicoes = [_pos(1, "0001", "AM-EST-001"), _pos(2, "0002", "AM-EST-001", "AM-DAD-001"),
                _pos(3, "0003", "AM-EST-001", "AM-REP-001")]
    assert _registrar(app_engine, ws, 2, posicoes) == 4  # 2 alertas × 2 pessoas ativas
    assert _avisos(app_engine, ws, inativo) == []
    avisos = {a.key: a for a in _avisos(app_engine, ws, dono)}
    assert set(avisos) == {"caso:AM-EST-001:v2", "caso:AM-REP-001:v2"}
    neg = avisos["caso:AM-EST-001:v2"]
    assert neg.title == "Saldo negativo: 2 posições novas"
    assert neg.body == ("2 posições entraram neste alerta na última atualização dos dados. Agora são 3. "
                        "Entre elas: 0002 (ALM1), 0003 (ALM1).")
    assert neg.link == "/app/materiais?filtro=saldo_negativo" and neg.kind == "casos" and neg.read_at is None
    rep = avisos["caso:AM-REP-001:v2"]
    assert rep.title == "Reposição indicada: 1 posição nova"
    assert rep.body.endswith("Agora é 1. Posição: 0003 (ALM1).")
    # Mesma versão recalculada (ex.: formato novo do cache): nada de novo.
    assert _registrar(app_engine, ws, 2, posicoes) == 0
    # Posição que saiu e voltou conta de novo; quem só saiu não avisa.
    assert _registrar(app_engine, ws, 3, [_pos(3, "0003", "AM-EST-001")]) == 0
    assert _registrar(app_engine, ws, 4, [_pos(1, "0001", "AM-EST-001"), _pos(3, "0003", "AM-EST-001")]) == 2
    assert len(_avisos(app_engine, ws, analista)) == 3


def test_alerta_desligado_nao_avisa_essa_pessoa(app_engine: Engine) -> None:
    app = _app()
    acesso = cliente_logado(app, app_engine)
    ws = acesso.workspace_id
    (outro,) = _membros(app_engine, ws, 1)
    with acesso.cliente as c:
        r = c.put(f"{URL}/preferencias", json={"casos": {"AM-EST-001": False}})
        assert r.status_code == 200, r.text
        assert {p["codigo"]: p["ligado"] for p in r.json()["casos"]}["AM-EST-001"] is False
    _registrar(app_engine, ws, 1, [])
    _registrar(app_engine, ws, 2, [_pos(1, "0001", "AM-EST-001", "AM-REP-001")])
    assert [a.key for a in _avisos(app_engine, ws, acesso.pessoa.user_id)] == ["caso:AM-REP-001:v2"]
    assert len(_avisos(app_engine, ws, outro)) == 2
    with acesso.cliente as c:
        r = c.put(f"{URL}/preferencias", json={"casos": {"AM-EST-001": True}})
        assert all(p["ligado"] for p in r.json()["casos"])


def test_preferencias_formato_e_alerta_desconhecido(app_engine: Engine) -> None:
    acesso = cliente_logado(_app(), app_engine, papel="leitura", plano="somente_leitura")
    with acesso.cliente as c:
        g = c.get(f"{URL}/preferencias").json()
        assert [p["codigo"] for p in g["casos"]] == ["AM-EST-001", "AM-REP-001", "AM-EST-002", "AM-COB-001",
                                                     "AM-GIR-001", "AM-PAR-001"]
        assert g["casos"][0] == {"codigo": "AM-EST-001", "nome": "Saldo negativo", "ligado": True}
        assert c.put(f"{URL}/preferencias", json={"casos": {"AM-DAD-001": False}}).status_code == 404
        assert c.put(f"{URL}/preferencias", json={"casos": {"AM-EST-001": "talvez"}}).status_code == 422
        assert c.put(f"{URL}/preferencias", json={"outra": {}}).status_code == 422


def test_calculo_real_da_visao_geral_avisa_o_saldo_que_ficou_negativo(app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    (dono,) = _membros(app_engine, ws, 1)
    novo_db = make_sessionmaker(app_engine)
    visao_geral.obter(novo_db, ws)
    assert _avisos(app_engine, ws) == []  # ponto de partida
    with Session(app_engine) as db:
        db.execute(update(MaterialMasterData).where(MaterialMasterData.material_id == ids["000001"])
                   .values(final_stock=Decimal(-2)))
        db.execute(update(Workspace).where(Workspace.id == ws).values(data_version=Workspace.data_version + 1))
        db.commit()
    visao_geral.obter(novo_db, ws)
    avisos = _avisos(app_engine, ws, dono)
    assert [a.title for a in avisos] == ["Saldo negativo: 1 posição nova"]
    assert "000001 (1001)" in avisos[0].body and avisos[0].body.endswith("Posição: 000001 (1001).")


def test_falha_nos_avisos_nao_derruba_o_calculo(app_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    ws, _ = semear(app_engine)

    def quebra(*_a, **_k):  # noqa: ANN002, ANN003, ANN202
        raise RuntimeError("falha de teste")

    monkeypatch.setattr(notificacoes, "registrar_calculo", quebra)
    conteudo = visao_geral.obter(make_sessionmaker(app_engine), ws)
    assert conteudo["resumo"]["posicoes"] == 5


# --- API do sino ----------------------------------------------------------------------------------

def test_lista_marcar_lida_e_todas(app_engine: Engine) -> None:
    app = _app()
    acesso = cliente_logado(app, app_engine)
    ws, eu = acesso.workspace_id, acesso.pessoa.user_id
    with Session(app_engine) as db:
        for i in range(3):
            notificacoes._gravar(db, ws, [eu], tipo="plano", chave=f"t{i}", titulo=f"Aviso {i}", texto="Texto",
                                 link="/app/plano", agora=AGORA - timedelta(hours=3 - i))
        notificacoes.publicar_novidade(db, titulo="Nova tela", texto="Agora tem sino.", link=None,
                                       agora=AGORA - timedelta(minutes=30))
        db.commit()
    with acesso.cliente as c:
        g = c.get(URL).json()
        assert g["nao_lidas"] == 4
        assert [i["titulo"] for i in g["itens"]] == ["Nova tela", "Aviso 2", "Aviso 1", "Aviso 0"]
        primeiro = g["itens"][1]
        assert set(primeiro) == {"id", "tipo", "titulo", "texto", "link", "criada_em", "lida"}
        assert primeiro["tipo"] == "plano" and primeiro["id"].startswith("a") and primeiro["lida"] is False
        assert g["itens"][0]["tipo"] == "novidade" and g["itens"][0]["id"].startswith("n")
        r = c.post(f"{URL}/{primeiro['id']}/lida")
        assert r.status_code == 200 and r.json()["nao_lidas"] == 3
        assert c.post(f"{URL}/{primeiro['id']}/lida").json()["nao_lidas"] == 3  # de novo: nada muda
        r = c.post(f"{URL}/{g['itens'][0]['id']}/lida")
        assert r.json()["nao_lidas"] == 2 and r.json()["itens"][0]["lida"] is True
        r = c.post(f"{URL}/lidas")
        assert r.json()["nao_lidas"] == 0 and all(i["lida"] for i in r.json()["itens"])
        for ruim in ("x1", "a", "aabc", "n999999", "a99999999999"):
            assert c.post(f"{URL}/{ruim}/lida").status_code == 404, ruim


def test_acesso_cruzado_outra_pessoa_e_outro_espaco_404(app_engine: Engine) -> None:
    app = _app()
    eu = cliente_logado(app, app_engine)
    vizinho = cliente_logado(app, app_engine, workspace_id=eu.workspace_id, papel="analista")
    outro_espaco = cliente_logado(app, app_engine)
    with Session(app_engine) as db:
        vincular(db, outro_espaco.workspace_id, eu.pessoa.user_id, "analista")
        meu = notificacoes._gravar(db, eu.workspace_id, [eu.pessoa.user_id], tipo="plano", chave="k", titulo="Meu",
                                   texto="t", link=None, agora=AGORA)
        assert meu == 1
        # Eu mesmo, mas no outro espaço: não aparece no espaço da sessão.
        notificacoes._gravar(db, outro_espaco.workspace_id, [eu.pessoa.user_id], tipo="plano", chave="k",
                             titulo="Do outro espaço", texto="t", link=None, agora=AGORA)
        db.commit()
    aviso = next(a for a in _avisos(app_engine, eu.workspace_id))
    for acesso in (vizinho, outro_espaco):
        with acesso.cliente as c:
            assert c.get(URL).json()["itens"] == []
            assert c.post(f"{URL}/a{aviso.id}/lida").status_code == 404
            c.post(f"{URL}/lidas")
    assert _avisos(app_engine, eu.workspace_id)[0].read_at is None
    with eu.cliente as c:
        assert [i["titulo"] for i in c.get(URL).json()["itens"]] == ["Meu"]


def test_sino_responde_no_plano_bloqueado_e_exige_login(app_engine: Engine, client) -> None:  # noqa: ANN001
    acesso = cliente_logado(_app(), app_engine, plano="bloqueado")
    with acesso.cliente as c:
        assert c.get(URL).status_code == 200
        assert c.post(f"{URL}/lidas").status_code == 200
    assert client.get(URL).status_code == 401


# --- novidades ------------------------------------------------------------------------------------

def test_novidade_chega_a_todos_os_espacos_e_some_ao_remover(app_engine: Engine) -> None:
    app = _app()
    a, b = cliente_logado(app, app_engine), cliente_logado(app, app_engine, plano="demonstracao")
    saida = io.StringIO()
    assert cli.main(["publicar-novidade", "--titulo", "Sino no ar", "--texto", "Veja os avisos.", "--link",
                     "/app/casos-controle"], saida=saida, motor=app_engine) == 0
    assert "publicada" in saida.getvalue()
    with Session(app_engine) as db:
        nid = db.scalar(select(News.id))
        db.execute(update(News).where(News.id == nid).values(published_at=AGORA - timedelta(hours=1)))
        # Novidade velha (mais de 180 dias) e agendada no futuro não aparecem.
        db.add(News(title="Velha", body="x", published_at=AGORA - timedelta(days=181)))
        db.add(News(title="Futura", body="x", published_at=AGORA + timedelta(days=1)))
        db.commit()
    for acesso in (a, b):
        with acesso.cliente as c:
            itens = c.get(URL).json()["itens"]
            assert [(i["titulo"], i["link"], i["tipo"]) for i in itens] == [
                ("Sino no ar", "/app/casos-controle", "novidade")]
    with a.cliente as c:
        c.post(f"{URL}/n{nid}/lida")
    with b.cliente as c:
        assert c.get(URL).json()["nao_lidas"] == 1  # ler é de cada pessoa
    saida = io.StringIO()
    assert cli.main(["listar-novidades"], saida=saida, motor=app_engine) == 0
    assert "Sino no ar" in saida.getvalue()
    assert cli.main(["remover-novidade", "--id", str(nid)], saida=io.StringIO(), motor=app_engine) == 0
    assert cli.main(["remover-novidade", "--id", str(nid)], saida=io.StringIO(), motor=app_engine) == 1
    with b.cliente as c:
        assert c.get(URL).json() == {"itens": [], "nao_lidas": 0}
        assert c.post(f"{URL}/n{nid}/lida").status_code == 404


@pytest.mark.parametrize("link", ["javascript:alert(1)", "http://site.test", "//site.test", "/entrar",
                                  "https://a b.test"])
def test_novidade_recusa_link_inseguro(app_engine: Engine, link: str) -> None:
    assert cli.main(["publicar-novidade", "--titulo", "T", "--texto", "x", "--link", link],
                    saida=io.StringIO(), motor=app_engine) == 1
    with Session(app_engine) as db:
        assert db.scalar(select(News.id)) is None


def test_novidade_recusa_texto_vazio_ou_longo(app_engine: Engine) -> None:
    assert cli.main(["publicar-novidade", "--titulo", "  ", "--texto", "x"], saida=io.StringIO(),
                    motor=app_engine) == 1
    assert cli.main(["publicar-novidade", "--titulo", "T", "--texto", "x" * 1001], saida=io.StringIO(),
                    motor=app_engine) == 1
    assert notificacoes.link_valido("https://agromro.com.br/novidades") == "https://agromro.com.br/novidades"


# --- vencimento -----------------------------------------------------------------------------------

def _assinatura(engine: Engine, *, pagas_ate: date | None = None, pendente: date | None = None,
                vencida: bool = False, forma: str = "PIX") -> tuple[int, int]:
    with Session(engine) as db:
        ws = criar_espaco(db)
        dono = criar_pessoa(db)
        vincular(db, ws, dono.user_id, "dono")
        analista = criar_pessoa(db)
        vincular(db, ws, analista.user_id, "analista")
        sub = Subscription(workspace_id=ws, external_reference=f"ws{ws}-a1", status="ativa", value=Decimal(100),
                           document_masked="***.982.247-**", first_paid_at=date(2026, 11, 28),
                           gateway_subscription_id=f"sub_{ws}")
        db.add(sub)
        db.flush()
        n = 0
        for due, status in ((pagas_ate, "paga"), (pendente, "pendente"), (date(2026, 12, 1) if vencida else None,
                                                                            "vencida")):
            if due is None:
                continue
            n += 1
            db.add(SubscriptionInvoice(workspace_id=ws, subscription_id=sub.id, gateway_payment_id=f"pay_{ws}_{n}",
                                       value=Decimal("100.00"), due_date=due, status=status, billing_type=forma))
        db.commit()
    return ws, dono.user_id


def _rotina(engine: Engine, hoje: date) -> int:
    with Session(engine) as db:
        r = notificacoes.rotina_diaria(db, hoje=hoje, agora=AGORA)
        db.commit()
    return r.vencimentos


def test_lembrete_5_dias_e_1_dia_antes_so_para_o_dono(app_engine: Engine) -> None:
    ws, dono = _assinatura(app_engine, pagas_ate=date(2026, 11, 28), pendente=date(2026, 12, 28))
    assert _rotina(app_engine, date(2026, 12, 22)) == 0  # 6 dias antes
    assert _rotina(app_engine, HOJE) == 1  # 5 dias
    assert _rotina(app_engine, HOJE) == 0  # rodou de novo no mesmo dia
    assert _rotina(app_engine, date(2026, 12, 25)) == 0  # 3 dias: o de 5 já saiu
    assert _rotina(app_engine, date(2026, 12, 27)) == 1  # 1 dia
    avisos = _avisos(app_engine, ws)
    assert [a.user_id for a in avisos] == [dono, dono]
    assert [a.title for a in avisos] == ["Sua assinatura vence em 5 dias", "Sua assinatura vence amanhã"]
    assert avisos[0].body == ("A próxima fatura de R$ 100,00 vence em 28/12/2026. Pague em Seu plano para "
                              "continuar editando sem interrupção.")
    assert avisos[0].link == "/app/plano" and avisos[0].kind == "plano"


def test_lembrete_sem_fatura_criada_usa_o_fim_do_periodo_pago_e_cartao(app_engine: Engine) -> None:
    ws, _ = _assinatura(app_engine, pagas_ate=date(2026, 11, 28), forma="CREDIT_CARD")
    assert _rotina(app_engine, HOJE) == 1  # pago até 28/12
    assert _avisos(app_engine, ws)[0].body.startswith("A próxima fatura de R$ 100,00 vence em 28/12/2026")
    ws2, _ = _assinatura(app_engine, pagas_ate=date(2026, 11, 28), pendente=date(2026, 12, 24), forma="CREDIT_CARD")
    assert _rotina(app_engine, HOJE) == 1
    assert _avisos(app_engine, ws2)[0].body.startswith("A renovação de R$ 100,00 será cobrada no cartão cadastrado "
                                                       "em 24/12/2026.")


def test_sem_lembrete_com_fatura_vencida_ou_assinatura_cancelada(app_engine: Engine) -> None:
    ws, _ = _assinatura(app_engine, pagas_ate=date(2026, 11, 28), pendente=date(2026, 12, 28), vencida=True)
    ws2, _ = _assinatura(app_engine, pagas_ate=date(2026, 11, 28), pendente=date(2026, 12, 28))
    with Session(app_engine) as db:
        db.execute(update(Subscription).where(Subscription.workspace_id == ws2).values(status="cancelada"))
        db.commit()
    assert _rotina(app_engine, HOJE) == 0


def test_limpeza_dos_avisos_antigos_e_comando_diario(app_engine: Engine) -> None:
    acesso = cliente_logado(_app(), app_engine)
    ws, eu = acesso.workspace_id, acesso.pessoa.user_id
    with Session(app_engine) as db:
        for chave, criada, lida in (("nova", AGORA, None), ("lida-ha-pouco", AGORA - timedelta(days=100), AGORA),
                                    ("lida-velha", AGORA - timedelta(days=100), AGORA - timedelta(days=91)),
                                    ("muito-velha", AGORA - timedelta(days=181), None)):
            notificacoes._gravar(db, ws, [eu], tipo="plano", chave=chave, titulo=chave, texto="t", link=None,
                                 agora=criada)
            db.execute(update(Notification).where(Notification.key == chave).values(read_at=lida))
        assert notificacoes.apagar_antigas(db, agora=AGORA) == 2
        db.commit()
    assert sorted(a.key for a in _avisos(app_engine, ws)) == ["lida-ha-pouco", "nova"]
    saida = io.StringIO()
    assert cli.main(["limpar-demos"], saida=saida, motor=app_engine) == 0
    assert "Sino: 0 aviso(s) de vencimento" in saida.getvalue()


def test_espaco_apagado_leva_os_avisos_junto(app_engine: Engine, tmp_path) -> None:  # noqa: ANN001
    from app.services import demonstracao

    acesso = cliente_logado(_app(), app_engine, plano="demonstracao")
    ws = acesso.workspace_id
    _registrar(app_engine, ws, 1, [])
    _registrar(app_engine, ws, 2, [_pos(1, "1", "AM-EST-001")])
    with Session(app_engine) as db:
        espaco = db.get(Workspace, ws)
        demonstracao.apagar_espaco(db, tmp_path, espaco, agora=AGORA, avisar=False)
        db.commit()
        assert db.scalar(select(Notification.id).where(Notification.workspace_id == ws)) is None
        assert db.scalar(select(AlertState.id).where(AlertState.workspace_id == ws)) is None
