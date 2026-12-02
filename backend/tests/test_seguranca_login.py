"""Cookie da sessão, bloqueio de tentativas, CSRF, acesso cruzado e papel × plano nas fotos.

PostgreSQL agro_mro_test. Pessoas e espaços criados no teste (tests/sessao_teste.py): e-mails
@exemplo.test e senhas geradas (secrets). Imagens geradas com o Pillow.
"""

from __future__ import annotations

import io
import os
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import AppSettings
from app.main import create_app
from app.models import Material, MaterialMasterData, WorkspaceMember
from tests.sessao_teste import (
    CABECALHO_CSRF,
    COOKIE,
    Pessoa,
    cabecalhos,
    cliente_logado,
    criar_espaco,
    criar_pessoa,
    vincular,
)

FRASE_BLOQUEIO = "Muitas tentativas. Espere 15 minutos e tente de novo."


def _png() -> bytes:
    saida = io.BytesIO()
    Image.new("RGB", (40, 30), (30, 120, 80)).save(saida, format="PNG")
    return saida.getvalue()


@pytest.fixture
def pessoa(app_engine: Engine) -> Pessoa:
    with Session(app_engine) as db:
        p = criar_pessoa(db)
        vincular(db, criar_espaco(db), p.user_id)
        db.commit()
    return p


def _entrar(client: TestClient, email: str, senha: str, manter: bool = False, **extra):
    return client.post("/api/v1/sessao", json={"email": email, "senha": senha, "manter_conectado": manter},
                       headers={**CABECALHO_CSRF, **extra})


# --- cookie --------------------------------------------------------------------------------

def _atributos(set_cookie: str) -> dict[str, str]:
    partes = [p.strip() for p in set_cookie.split(";")]
    out = {}
    for parte in partes[1:]:
        chave, _, valor = parte.partition("=")
        out[chave.lower()] = valor
    return out


def test_cookie_httponly_lax_path_api_sem_secure_em_teste_e_sem_max_age(client: TestClient, pessoa: Pessoa) -> None:
    r = _entrar(client, pessoa.email, pessoa.senha)
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    a = _atributos(cookie)
    assert "httponly" in a and a["samesite"].lower() == "lax" and a["path"] == "/api"
    assert "secure" not in a and "max-age" not in a and "expires" not in a  # cookie de sessão do navegador


def test_manter_conectado_leva_max_age_de_30_dias(client: TestClient, pessoa: Pessoa) -> None:
    a = _atributos(_entrar(client, pessoa.email, pessoa.senha, manter=True).headers["set-cookie"])
    assert a["max-age"] == "2592000"  # 30 dias: o teto da sessão persistente


def test_cookie_secure_em_producao(pessoa: Pessoa) -> None:
    settings = AppSettings(APP_ENV="prod", DATABASE_URL=os.environ["DATABASE_URL"])
    with TestClient(create_app(settings)) as prod:
        a = _atributos(_entrar(prod, pessoa.email, pessoa.senha).headers["set-cookie"])
    assert "secure" in a and "httponly" in a


def test_novo_token_a_cada_login(client: TestClient, pessoa: Pessoa) -> None:
    _entrar(client, pessoa.email, pessoa.senha)
    primeiro = client.cookies.get(COOKIE)
    _entrar(client, pessoa.email, pessoa.senha)
    assert client.cookies.get(COOKIE) != primeiro


# --- bloqueio ---------------------------------------------------------------------------------

def test_cinco_falhas_bloqueiam_mesmo_com_a_senha_certa_na_sexta(client: TestClient, pessoa: Pessoa) -> None:
    for _ in range(5):
        assert _entrar(client, pessoa.email, "errada-" + pessoa.senha).status_code == 401
    r = _entrar(client, pessoa.email, pessoa.senha)
    assert r.status_code == 429
    assert r.json() == {"detail": {"code": "muitas_tentativas", "message": FRASE_BLOQUEIO}}
    assert 0 < int(r.headers["retry-after"]) <= 15 * 60 + 1
    assert "set-cookie" not in r.headers


def test_email_inexistente_bloqueia_igual(client: TestClient) -> None:
    for _ in range(5):
        assert _entrar(client, "ninguem@exemplo.test", "qualquer-coisa").status_code == 401
    assert _entrar(client, "NINGUEM@exemplo.test", "qualquer-coisa").status_code == 429


def test_resposta_identica_para_email_inexistente_e_senha_errada(client: TestClient, pessoa: Pessoa) -> None:
    errada = _entrar(client, pessoa.email, "errada-" + pessoa.senha)
    inexistente = _entrar(client, "ninguem@exemplo.test", "errada-" + pessoa.senha)
    assert errada.status_code == inexistente.status_code == 401
    assert errada.content == inexistente.content
    tirar = {"date", "x-request-id"}  # o request id muda a cada requisição (não diz nada da conta)
    assert ({k: v for k, v in errada.headers.items() if k not in tirar}
            == {k: v for k, v in inexistente.headers.items() if k not in tirar})


# --- CSRF ---------------------------------------------------------------------------------------

def test_escrita_sem_x_requested_with_403(client: TestClient, pessoa: Pessoa) -> None:
    r = client.post("/api/v1/sessao", json={"email": pessoa.email, "senha": pessoa.senha})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "csrf"
    r = client.post("/api/v1/sessao", json={"email": pessoa.email, "senha": pessoa.senha},
                    headers={"X-Requested-With": "XMLHttpRequest"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "csrf"


def test_origin_fora_da_lista_403_e_dentro_passa(client: TestClient, pessoa: Pessoa) -> None:
    r = _entrar(client, pessoa.email, pessoa.senha, Origin="https://site-malicioso.exemplo.test")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "origem_recusada"
    assert _entrar(client, pessoa.email, pessoa.senha, Origin=os.environ["APP_ORIGENS"].split(",")[0]).status_code == 200


def test_get_nao_exige_o_cabecalho(client: TestClient, pessoa: Pessoa) -> None:
    _entrar(client, pessoa.email, pessoa.senha)
    assert client.get("/api/v1/me").status_code == 200  # sem X-Requested-With


# --- acesso cruzado ---------------------------------------------------------------------------

def _posicao(db: Session, ws: int) -> int:
    m = Material(workspace_id=ws, code="000100", location="ALMOX-01", short_description="Item fictício", unit="UN")
    db.add(m)
    db.flush()
    db.add(MaterialMasterData(workspace_id=ws, material_id=m.id, final_stock=Decimal(5),
                              initial_stock_date=date(2026, 9, 1), final_stock_date=date(2026, 9, 30)))
    db.flush()
    return m.id


@pytest.fixture
def dois_espacos(client: TestClient, app_engine: Engine) -> dict[str, int]:
    with Session(app_engine) as db:
        a, b = criar_espaco(db, "Espaço A"), criar_espaco(db, "Espaço B")
        ma, mb = _posicao(db, a), _posicao(db, b)
        db.commit()
    foto_b = client.post(f"/api/v1/materials/{mb}/images", headers=cabecalhos(b),
                         files={"file": ("b.png", _png(), "image/png")}).json()["id"]
    foto_a = client.post(f"/api/v1/materials/{ma}/images", headers=cabecalhos(a),
                         files={"file": ("a.png", _png(), "image/png")}).json()["id"]
    return {"a": a, "b": b, "ma": ma, "mb": mb, "foto_a": foto_a, "foto_b": foto_b}


def _chamadas(mid: int, foto: int) -> list[tuple[str, str, dict]]:
    arquivo = {"files": {"file": ("x.png", _png(), "image/png")}}
    base = f"/api/v1/materials/{mid}"
    return [
        ("POST", f"{base}/analysis", {"json": {}}),
        ("GET", f"{base}/sheet", {}),
        ("GET", f"{base}/images", {}),
        ("POST", f"{base}/images", arquivo),
        ("PUT", f"{base}/images/order", {"json": {"image_ids": [foto]}}),
        ("PUT", f"{base}/images/{foto}/file", arquivo),
        ("DELETE", f"{base}/images/{foto}", {}),
        ("GET", f"{base}/images/{foto}?size=thumb", {}),
    ]


def test_usuario_de_a_pedindo_recurso_de_b_recebe_o_mesmo_404_de_inexistente(
    client: TestClient, dois_espacos: dict[str, int]
) -> None:
    e = dois_espacos
    h = cabecalhos(e["a"])
    for (metodo, url, extra), (_, url_inexistente, extra2) in zip(
        _chamadas(e["mb"], e["foto_b"]), _chamadas(999_999, 999_999), strict=True
    ):
        cruzado = client.request(metodo, url, headers=h, **extra)
        inexistente = client.request(metodo, url_inexistente, headers=h, **extra2)
        assert cruzado.status_code == inexistente.status_code == 404, (metodo, url, cruzado.text)
        assert cruzado.json() == inexistente.json()
        assert "Item fictício" not in cruzado.text
    # Material próprio com foto de B (e foto inexistente): mesmo 404 de foto.
    for foto in (e["foto_b"], 999_999):
        for metodo, url, extra in _chamadas(e["ma"], foto)[5:]:
            r = client.request(metodo, url, headers=h, **extra)
            assert r.status_code == 404 and r.json()["detail"]["code"] == "image_not_found", (metodo, url)
    # Nada de B mudou.
    lista_b = client.get(f"/api/v1/materials/{e['mb']}/images", headers=cabecalhos(e["b"])).json()
    assert [f["id"] for f in lista_b] == [e["foto_b"]]


def test_trocar_para_b_sem_ser_membro_404(client: TestClient, dois_espacos: dict[str, int]) -> None:
    r = client.put("/api/v1/sessao/espaco", json={"workspace_id": dois_espacos["b"]},
                   headers=cabecalhos(dois_espacos["a"]))
    assert r.status_code == 404 and r.json()["detail"]["code"] == "nao_encontrado"


def test_removido_de_a_com_a_sessao_aberta_nao_ve_mais_dado_de_a(
    client: TestClient, dois_espacos: dict[str, int], app_engine: Engine
) -> None:
    e = dois_espacos
    h = cabecalhos(e["a"], "analista")
    assert client.get(f"/api/v1/materials/{e['ma']}/sheet", headers=h).status_code == 200
    with Session(app_engine) as db:
        db.execute(delete(WorkspaceMember).where(WorkspaceMember.workspace_id == e["a"],
                                                 WorkspaceMember.role == "analista"))
        db.commit()
    for metodo, url, extra in _chamadas(e["ma"], e["foto_a"]):
        r = client.request(metodo, url, headers=h, **extra)
        assert r.status_code in (401, 409), (metodo, url, r.status_code)
        assert "Item fictício" not in r.text


# --- papel × plano nas fotos ------------------------------------------------------------------

@pytest.mark.parametrize(("papel", "plano", "esperado"), [
    ("leitura", "ativo", 403),
    ("analista", "somente_leitura", 403),
    ("dono", "somente_leitura", 403),
    ("analista", "ativo", 201),
    ("analista", "demonstracao", 201),
])
def test_enviar_foto_por_papel_e_plano(app_engine: Engine, papel: str, plano: str, esperado: int) -> None:
    acesso = cliente_logado(create_app(), app_engine, papel=papel, plano=plano)
    with Session(app_engine) as db:
        mid = _posicao(db, acesso.workspace_id)
        db.commit()
    with acesso.cliente as c:
        r = c.post(f"/api/v1/materials/{mid}/images", files={"file": ("x.png", _png(), "image/png")})
        assert r.status_code == esperado, r.text
        if esperado == 403:
            assert r.json()["detail"]["code"] == "sem_permissao"
        # Ler continua liberado para qualquer membro, em qualquer plano.
        assert c.get(f"/api/v1/materials/{mid}/images").status_code == 200


@pytest.mark.parametrize(("metodo", "sufixo", "extra"), [
    ("PUT", "/images/order", {"json": {"image_ids": [1]}}),
    ("PUT", "/images/1/file", {"files": {"file": ("x.png", b"x", "image/png")}}),
    ("DELETE", "/images/1", {}),
])
def test_leitura_nao_troca_reordena_nem_remove(app_engine: Engine, metodo: str, sufixo: str, extra: dict) -> None:
    acesso = cliente_logado(create_app(), app_engine, papel="leitura")
    with Session(app_engine) as db:
        mid = _posicao(db, acesso.workspace_id)
        db.commit()
    with acesso.cliente as c:
        r = c.request(metodo, f"/api/v1/materials/{mid}{sufixo}", **extra)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "sem_permissao"


def test_analise_e_ficha_so_exigem_ser_membro(app_engine: Engine) -> None:
    acesso = cliente_logado(create_app(), app_engine, papel="leitura", plano="somente_leitura")
    with Session(app_engine) as db:
        mid = _posicao(db, acesso.workspace_id)
        db.commit()
    with acesso.cliente as c:
        assert c.get(f"/api/v1/materials/{mid}/sheet").status_code == 200
        # Sem movimentos a análise responde, mas não por falta de permissão.
        assert c.post(f"/api/v1/materials/{mid}/analysis", json={}).status_code != 403
