"""Academia (/api/v1/academia): catálogo, acesso por plano, link assinado e progresso."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import ConfigError, load_settings
from app.main import create_app
from app.models import Subscription
from app.services import academia as servico
from tests.sessao_teste import cabecalhos, cliente_logado, criar_espaco

URL = "/api/v1/academia"
CHAVE = "chave-sintetica-NAO-pode-vazar"
VIDEOS = [f"0000000{i}-0000-4000-8000-000000000000" for i in range(4)]


def _aula(slug: str, video: str | None) -> dict:
    return {"slug": slug, "titulo": slug.title(), "resumo": "Resumo.",
            "duracao_s": 480 if video else None, "video_id": video}


# a, b e c têm vídeo; d não tem.
CATALOGO = {"trilhas": [
    {"nome": "Essencial", "aulas": [_aula("a", VIDEOS[0]), _aula("b", VIDEOS[1])]},
    {"nome": "Avançada", "aulas": [_aula("c", VIDEOS[2]), _aula("d", None)]},
]}


@pytest.fixture
def com_videos(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("BUNNY_STREAM_BIBLIOTECA", "4321")
    monkeypatch.setenv("BUNNY_STREAM_CHAVE_TOKEN", CHAVE)
    cat = servico.Catalogo.model_validate(CATALOGO)
    monkeypatch.setattr(servico, "catalogo", lambda: cat)
    with TestClient(create_app()) as c:
        yield c


def _espaco(engine: Engine, plano: str = "ativo") -> int:
    with Session(engine) as db:
        ws = criar_espaco(db, plano=plano)
        db.commit()
        return ws


def _situacoes(corpo: dict) -> dict[str, str]:
    return {a["slug"]: a["situacao"] for t in corpo["trilhas"] for a in t["aulas"]}


def test_catalogo_do_repositorio_e_valido() -> None:
    aulas = servico.catalogo().aulas()
    assert [a.slug for a in aulas][0] == "primeiros-passos"


def test_catalogo_recusa_erro_de_digitacao() -> None:
    for mudar in ({"video_id": "https://bunny/x"}, {"slug": "Com Espaço"}, {"video": "x"}):
        with pytest.raises(ValueError):
            servico.Catalogo.model_validate({"trilhas": [{"nome": "T", "aulas": [_aula("a", None) | mudar]}]})
    with pytest.raises(ValueError, match="slug repetido"):
        servico.Catalogo.model_validate({"trilhas": [{"nome": "T", "aulas": [_aula("a", None), _aula("a", None)]}]})


def test_sem_bunny_configurado_tudo_em_breve(client: TestClient, app_engine: Engine,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    cat = servico.Catalogo.model_validate(CATALOGO)
    monkeypatch.setattr(servico, "catalogo", lambda: cat)
    h = cabecalhos(_espaco(app_engine))
    g = client.get(URL, headers=h).json()
    assert set(_situacoes(g).values()) == {"em_breve"}
    assert (g["total"], g["disponiveis"], g["concluidas"], g["percentual"], g["proxima"]) == (4, 0, 0, None, None)
    assert client.get(f"{URL}/a/video", headers=h).status_code == 409
    assert client.put(f"{URL}/a/conclusao", headers=h).status_code == 409


def test_config_vai_junta_e_nao_mostra_a_chave(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUNNY_STREAM_CHAVE_TOKEN", CHAVE)
    with pytest.raises(ConfigError, match="vão juntos") as info:
        load_settings()
    assert CHAVE not in str(info.value)
    monkeypatch.setenv("BUNNY_STREAM_BIBLIOTECA", "minha-biblioteca")
    with pytest.raises(ConfigError, match="só o número"):
        load_settings()


def test_plano_ativo_assiste_a_tudo_com_video(com_videos: TestClient, app_engine: Engine) -> None:
    h = cabecalhos(_espaco(app_engine), "leitura")
    g = com_videos.get(URL, headers=h).json()
    assert _situacoes(g) == {"a": "disponivel", "b": "disponivel", "c": "disponivel", "d": "em_breve"}
    assert [a["numero"] for t in g["trilhas"] for a in t["aulas"]] == [1, 2, 3, 4]
    assert (g["acesso"], g["disponiveis"], g["proxima"]) == ("liberado", 3, "a")
    # O id do vídeo e a chave nunca saem no catálogo.
    texto = com_videos.get(URL, headers=h).text
    assert CHAVE not in texto and not any(v in texto for v in VIDEOS)


def _assinatura(engine: Engine, ws: int, status: str) -> None:
    quando = datetime(2026, 11, 1, tzinfo=UTC)
    with Session(engine) as db:
        db.add(Subscription(workspace_id=ws, external_reference=f"ws{ws}-teste", status=status,
                            document_masked="***.000.000-**", value=Decimal("100.00"), first_paid_at=quando.date(),
                            canceled_at=quando if status == "cancelada" else None))
        db.commit()


@pytest.mark.parametrize(("plano", "assinatura", "acesso"), [
    ("demonstracao", None, "assinar"),
    ("somente_leitura", None, "regularizar"),
    ("somente_leitura", "ativa", "regularizar"),
    ("somente_leitura", "cancelada", "assinar_de_novo"),
])
def test_sem_assinatura_em_dia_a_academia_fica_bloqueada(com_videos: TestClient, app_engine: Engine, plano: str,
                                                         assinatura: str | None, acesso: str) -> None:
    ws = _espaco(app_engine, plano)
    if assinatura:
        _assinatura(app_engine, ws, assinatura)
    h = cabecalhos(ws)
    g = com_videos.get(URL, headers=h).json()
    assert g["acesso"] == acesso
    assert set(_situacoes(g).values()) == {"bloqueada"}  # também a aula ainda sem vídeo
    assert (g["disponiveis"], g["percentual"], g["proxima"]) == (0, None, None)
    for metodo, caminho in (("GET", "a/video"), ("PUT", "a/conclusao"), ("DELETE", "a/conclusao"), ("GET", "d/video")):
        r = com_videos.request(metodo, f"{URL}/{caminho}", headers=h)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "academia_bloqueada"
        assert "mediadelivery" not in r.text


def test_atrasou_bloqueia_pagou_volta_com_o_progresso(com_videos: TestClient, app_engine: Engine) -> None:
    ws = _espaco(app_engine)
    h = cabecalhos(ws)
    com_videos.put(f"{URL}/a/conclusao", headers=h)
    for plano, status in (("somente_leitura", 403), ("ativo", 200)):
        with app_engine.begin() as conn:
            conn.execute(text("UPDATE workspaces SET plan_state = :p WHERE id = :w"), {"p": plano, "w": ws})
        assert com_videos.get(f"{URL}/a/video", headers=h).status_code == status
    assert com_videos.get(URL, headers=h).json()["concluidas"] == 1


def test_link_assinado(com_videos: TestClient, app_engine: Engine) -> None:
    antes = datetime.now(UTC)
    r = com_videos.get(f"{URL}/b/video", headers=cabecalhos(_espaco(app_engine)))
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "private, no-store"
    partes = urlsplit(r.json()["url"])
    assert f"{partes.scheme}://{partes.netloc}{partes.path}" == f"https://player.mediadelivery.net/embed/4321/{VIDEOS[1]}"
    q = {k: v[0] for k, v in parse_qs(partes.query).items()}
    expira = int(q["expires"])  # segundos UNIX, 2 horas à frente
    assert timedelta(hours=1, minutes=59) < datetime.fromtimestamp(expira, UTC) - antes < timedelta(hours=2, minutes=1)
    assert q["token"] == hashlib.sha256(f"{CHAVE}{VIDEOS[1]}{expira}".encode()).hexdigest()
    assert CHAVE not in r.text


def test_concluir_e_desfazer(com_videos: TestClient, app_engine: Engine) -> None:
    h = cabecalhos(_espaco(app_engine))
    g = com_videos.put(f"{URL}/a/conclusao", headers=h).json()
    assert (g["concluidas"], g["percentual"], g["proxima"]) == (1, 33, "b")
    quando = g["trilhas"][0]["aulas"][0]["concluida_em"]
    assert quando.endswith("Z")
    de_novo = com_videos.put(f"{URL}/a/conclusao", headers=h).json()
    assert de_novo["trilhas"][0]["aulas"][0]["concluida_em"] == quando
    for slug in ("b", "c"):
        g = com_videos.put(f"{URL}/{slug}/conclusao", headers=h).json()
    assert (g["concluidas"], g["percentual"], g["proxima"]) == (3, 100, None)
    g = com_videos.delete(f"{URL}/a/conclusao", headers=h).json()
    assert (g["concluidas"], g["proxima"]) == (2, "a")
    for metodo, caminho in (("GET", "x/video"), ("PUT", "x/conclusao"), ("DELETE", "x/conclusao")):
        assert com_videos.request(metodo, f"{URL}/{caminho}", headers=h).status_code == 404


def test_acesso_cruzado_e_login(com_videos: TestClient, app_engine: Engine) -> None:
    a, b = _espaco(app_engine), _espaco(app_engine)
    com_videos.put(f"{URL}/a/conclusao", headers=cabecalhos(a))
    assert com_videos.get(URL, headers=cabecalhos(b)).json()["concluidas"] == 0
    com_videos.delete(f"{URL}/a/conclusao", headers=cabecalhos(b))
    assert com_videos.get(URL, headers=cabecalhos(a)).json()["concluidas"] == 1
    # Outra pessoa no mesmo espaço tem o próprio progresso.
    assert com_videos.get(URL, headers=cabecalhos(a, "analista")).json()["concluidas"] == 0
    assert com_videos.get(URL).status_code == 401
    bloqueado = _espaco(app_engine, "bloqueado")
    assert com_videos.get(URL, headers=cabecalhos(bloqueado)).status_code == 403


def test_progresso_some_com_a_conta(com_videos: TestClient, app_engine: Engine) -> None:
    acesso = cliente_logado(com_videos.app, app_engine)
    assert acesso.cliente.put(f"{URL}/a/conclusao").status_code == 200
    with app_engine.begin() as conn:
        conn.execute(text("DELETE FROM workspace_members WHERE user_id = :u"), {"u": acesso.pessoa.user_id})
        conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": acesso.pessoa.user_id})
        assert conn.execute(text("SELECT count(*) FROM lesson_completions")).scalar_one() == 0
