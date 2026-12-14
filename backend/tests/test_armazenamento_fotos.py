"""Cota por espaço, teto do arquivo gravado, freio de envios e fotos no R2 (14/12/2026).

Imagens e planilhas SINTÉTICAS. O R2 é um "bucket" em memória (FakeR2) com a mesma interface
do ClienteR2: nenhum teste fala com a internet. A assinatura SigV4 é conferida contra o exemplo
oficial da AWS (documentação "Authenticating Requests: Using Query Parameters").
"""

from __future__ import annotations

import io
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.cli import main as cli
from app.core.config import AppSettings, ConfigError, load_settings
from app.core.limites import JanelaDeslizante
from app.main import create_app
from app.services import cota, demonstracao
from app.services import imagens_material as fotos
from app.services.objetos_r2 import ClienteR2, FalhaR2, Objeto, url_assinada
from tests.importacao.planilhas import csv_bytes
from tests.sessao_teste import cabecalhos, criar_pessoa
from tests.test_importacao_api import enviar as enviar_planilha
from tests.test_importacao_api import md_linhas

CONTA = "0123456789abcdef0123456789abcdef"


def imagem(tamanho: tuple[int, int] = (40, 30)) -> bytes:
    saida = io.BytesIO()
    Image.new("RGB", tamanho, color=(30, 120, 80)).save(saida, format="JPEG")
    return saida.getvalue()


def imagem_ruido(tamanho: tuple[int, int] = (1800, 1350)) -> bytes:
    """Ruído aleatório: o pior caso para a compressão (~2 MB em JPEG, abaixo dos 5 MB do envio)."""
    saida = io.BytesIO()
    Image.frombytes("RGB", tamanho, os.urandom(tamanho[0] * tamanho[1] * 3)).save(saida, format="JPEG", quality=90)
    return saida.getvalue()


def _ws(conn, nome: str, plano: str = "ativo") -> int:
    return conn.execute(text("INSERT INTO workspaces (name, plan_state) VALUES (:n, :p) RETURNING id"),
                        {"n": nome, "p": plano}).scalar_one()


def _material(conn, ws: int, local: str = "ALMOX-01") -> int:
    return conn.execute(text(
        "INSERT INTO materials (workspace_id, code, location, short_description, unit) "
        "VALUES (:ws, '000100', :l, 'Rolamento fictício', 'UN') RETURNING id"), {"ws": ws, "l": local}).scalar_one()


@pytest.fixture
def base(app_engine: Engine) -> dict[str, int]:
    with app_engine.begin() as conn:
        ws, outro = _ws(conn, "Espaço A"), _ws(conn, "Espaço B")
        return {"ws": ws, "mid": _material(conn, ws), "mid2": _material(conn, ws, "ALMOX-02"),
                "outro": outro, "mid_outro": _material(conn, outro)}


def enviar(client: TestClient, ws: int, mid: int, dados: bytes, nome: str = "foto.jpg"):
    return client.post(f"/api/v1/materials/{mid}/images", headers=cabecalhos(ws),
                       files={"file": (nome, dados, "image/jpeg")})


def _linhas(owner_engine: Engine, sql: str) -> list[tuple]:
    with owner_engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql))]


# --- teto do arquivo gravado ------------------------------------------------------------------------

def test_foto_dificil_fica_abaixo_do_teto_e_guarda_o_tamanho_da_miniatura(
        client: TestClient, base: dict, owner_engine: Engine) -> None:
    r = enviar(client, base["ws"], base["mid"], imagem_ruido(), "ruido.jpg")
    assert r.status_code == 201, r.text
    corpo = r.json()
    assert corpo["size_bytes"] <= fotos.TETO_GRAVADO_BYTES
    assert max(corpo["width"], corpo["height"]) < 1800  # teve de reduzir
    [(chave, mini, tamanho, tamanho_mini)] = _linhas(
        owner_engine, "SELECT storage_key, thumb_key, size_bytes, thumb_size_bytes FROM material_images")
    pasta = client.app.state.settings.UPLOAD_DIR  # type: ignore[attr-defined]
    assert tamanho == (pasta / chave).stat().st_size
    assert tamanho_mini == (pasta / mini).stat().st_size > 0


def test_foto_comum_mantem_2000_px_e_qualidade() -> None:
    saida = io.BytesIO()
    Image.new("RGB", (2500, 1000), color=(200, 30, 30)).save(saida, format="PNG")
    processada = fotos.processar(saida.getvalue())
    assert (processada.largura, processada.altura) == (2000, 800)
    assert len(processada.completa) <= fotos.TETO_GRAVADO_BYTES


# --- cota -------------------------------------------------------------------------------------------

@pytest.fixture
def cota_pequena(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Cota do espaço trocada por um valor pequeno (lista mutável: o teste ajusta)."""
    limite = [10_000_000]
    monkeypatch.setattr(cota, "limite_bytes", lambda _settings, _plano: limite[0])
    return limite


def test_foto_que_passa_da_cota_e_409_sem_gravar_nada(
        client: TestClient, base: dict, owner_engine: Engine, cota_pequena: list[int]) -> None:
    assert enviar(client, base["ws"], base["mid"], imagem()).status_code == 201
    cota_pequena[0] = 1  # menor que o uso atual
    r = enviar(client, base["ws"], base["mid"], imagem())
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "cota_cheia"
    assert "limite" in r.json()["detail"]["message"]
    assert len(_linhas(owner_engine, "SELECT id FROM material_images")) == 1
    pasta = client.app.state.settings.UPLOAD_DIR  # type: ignore[attr-defined]
    assert len(list((pasta / str(base["ws"])).rglob("*.webp"))) == 2  # só a 1ª foto e a miniatura


def test_troca_que_diminui_passa_mesmo_com_a_cota_cheia(
        client: TestClient, base: dict, cota_pequena: list[int]) -> None:
    foto = enviar(client, base["ws"], base["mid"], imagem((1200, 900))).json()
    cota_pequena[0] = 1
    r = client.put(f"/api/v1/materials/{base['mid']}/images/{foto['id']}/file", headers=cabecalhos(base["ws"]),
                   files={"file": ("menor.jpg", imagem((20, 20)), "image/jpeg")})
    assert r.status_code == 200, r.text


def test_planilha_que_passa_da_cota_e_409(client: TestClient, base: dict, cota_pequena: list[int]) -> None:
    conteudo = csv_bytes(md_linhas(3))
    cota_pequena[0] = len(conteudo) - 1
    r = enviar_planilha(client, base["ws"], conteudo)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "cota_cheia"
    cota_pequena[0] = len(conteudo)
    assert enviar_planilha(client, base["ws"], conteudo).status_code == 201


def test_uso_soma_fotos_e_planilhas_do_proprio_espaco(
        client: TestClient, base: dict, cota_pequena: list[int], app_engine: Engine) -> None:
    foto = enviar(client, base["ws"], base["mid"], imagem()).json()
    conteudo = csv_bytes(md_linhas(2))
    assert enviar_planilha(client, base["ws"], conteudo).status_code == 201
    assert enviar(client, base["outro"], base["mid_outro"], imagem((300, 300))).status_code == 201
    with Session(app_engine) as db:
        mini = db.scalar(text("SELECT thumb_size_bytes FROM material_images WHERE id = :i"), {"i": foto["id"]})
        assert cota.uso_bytes(db, base["ws"]) == foto["size_bytes"] + mini + len(conteudo)


def test_rota_de_uso_mostra_estado_e_nao_mistura_espacos(
        client: TestClient, base: dict, cota_pequena: list[int]) -> None:
    foto = enviar(client, base["ws"], base["mid"], imagem()).json()
    uso = client.get("/api/v1/armazenamento", headers=cabecalhos(base["ws"], "leitura"))
    assert uso.status_code == 200, uso.text
    corpo = uso.json()
    assert set(corpo) == {"usado_bytes", "limite_bytes", "percentual", "estado", "usado_texto", "limite_texto"}
    assert corpo["usado_bytes"] >= foto["size_bytes"] and corpo["estado"] == "ok"
    assert corpo["limite_texto"] == "10 MB"
    vazio = client.get("/api/v1/armazenamento", headers=cabecalhos(base["outro"])).json()
    assert vazio["usado_bytes"] == 0 and vazio["percentual"] == 0  # o outro espaço não vê o uso deste

    cota_pequena[0] = int(corpo["usado_bytes"] / 0.85)
    assert client.get("/api/v1/armazenamento", headers=cabecalhos(base["ws"])).json()["estado"] == "aviso"
    cota_pequena[0] = corpo["usado_bytes"]
    cheio = client.get("/api/v1/armazenamento", headers=cabecalhos(base["ws"])).json()
    assert (cheio["estado"], cheio["percentual"]) == ("cheio", 100)


def test_rota_de_uso_exige_sessao(client: TestClient) -> None:
    assert client.get("/api/v1/armazenamento").status_code == 401


def test_limites_padrao_10_gb_e_500_mb_na_demonstracao() -> None:
    settings = load_settings()
    assert cota.limite_bytes(settings, "ativo") == 10 * cota.GB
    assert cota.limite_bytes(settings, "somente_leitura") == 10 * cota.GB
    assert cota.limite_bytes(settings, "demonstracao") == 500 * cota.MB
    assert cota.texto_tamanho(8_200_000_000) == "8,2 GB"
    assert cota.texto_tamanho(10 * cota.GB) == "10 GB"


def test_planilha_confirmada_da_demonstracao_nao_conta(app_engine: Engine, owner_engine: Engine) -> None:
    with Session(app_engine) as db:
        uid = criar_pessoa(db).user_id
        db.commit()
    with owner_engine.begin() as conn:
        demo, pago = _ws(conn, "Demo", "demonstracao"), _ws(conn, "Pago")
        for ws in (demo, pago):
            for estado, tamanho in (("confirmado", 1000), ("lido", 30)):
                conn.execute(text(
                    "INSERT INTO import_files (workspace_id, public_id, dataset, erp, original_name, storage_key, "
                    "size_bytes, sha256, estado, enviado_por) VALUES (:ws, gen_random_uuid()::text, 'master_data', "
                    "'sap', 'md.csv', 'importacoes/' || gen_random_uuid()::text, :t, repeat('a', 64), :e, :u)"),
                    {"ws": ws, "t": tamanho, "e": estado, "u": uid})
    with Session(app_engine) as db:
        assert cota.uso_bytes(db, demo) == 30
        assert cota.uso_bytes(db, pago) == 1030


# --- freio de envios --------------------------------------------------------------------------------

def test_envio_alem_do_limite_por_minuto_e_429_com_retry_after(
        client: TestClient, base: dict, monkeypatch: pytest.MonkeyPatch, owner_engine: Engine) -> None:
    monkeypatch.setattr(fotos, "ENVIOS_POR_MINUTO", JanelaDeslizante(2, 60))
    h = cabecalhos(base["ws"])
    for mid in (base["mid"], base["mid2"]):
        assert client.post(f"/api/v1/materials/{mid}/images", headers=h,
                           files={"file": ("f.jpg", imagem(), "image/jpeg")}).status_code == 201
    r = client.post(f"/api/v1/materials/{base['mid']}/images", headers=h,
                    files={"file": ("f.jpg", imagem(), "image/jpeg")})
    assert r.status_code == 429, r.text
    assert r.json()["detail"]["code"] == "muitas_tentativas"
    assert int(r.headers["Retry-After"]) > 0
    assert len(_linhas(owner_engine, "SELECT id FROM material_images")) == 2


def test_limites_de_envio_de_fotos_sao_30_por_minuto_e_300_por_hora() -> None:
    assert (fotos.ENVIOS_POR_MINUTO.maximo, fotos.ENVIOS_POR_MINUTO.segundos) == (30, 60)
    assert (fotos.ENVIOS_POR_HORA.maximo, fotos.ENVIOS_POR_HORA.segundos) == (300, 3600)


# --- assinatura SigV4 e cliente R2 ------------------------------------------------------------------

def test_assinatura_confere_com_o_exemplo_da_aws() -> None:
    url = url_assinada("GET", "examplebucket.s3.amazonaws.com", "/test.txt", chave_id="AKIAIOSFODNN7EXAMPLE",
                       chave_secreta="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
                       quando=datetime(2013, 5, 24, tzinfo=UTC), validade_s=86400, regiao="us-east-1")
    assert url.endswith("X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404")
    assert "X-Amz-Expires=86400" in url and "X-Amz-SignedHeaders=host" in url


def test_link_do_navegador_e_o_mesmo_na_hora_cheia_e_vale_6_horas() -> None:
    cliente = ClienteR2(conta=CONTA, bucket="agro-mro-fotos", chave_id="ID", chave_secreta="SEGREDO")
    chave = "1/2/" + "a" * 32 + ".webp"
    inicio = cliente.link_navegador(chave, agora=datetime(2026, 12, 14, 10, 1, tzinfo=UTC))
    fim = cliente.link_navegador(chave, agora=datetime(2026, 12, 14, 10, 59, tzinfo=UTC))
    seguinte = cliente.link_navegador(chave, agora=datetime(2026, 12, 14, 11, 0, tzinfo=UTC))
    assert inicio == fim != seguinte
    assert inicio.startswith(f"https://{CONTA}.r2.cloudflarestorage.com/agro-mro-fotos/{chave}?")
    assert "X-Amz-Date=20261214T100000Z" in inicio and "X-Amz-Expires=21600" in inicio
    assert "SEGREDO" not in inicio and "SEGREDO" not in repr(cliente)


def test_listar_segue_as_paginas(monkeypatch: pytest.MonkeyPatch) -> None:
    ns = 'xmlns="http://s3.amazonaws.com/doc/2006-03-01/"'
    paginas = [
        f"<ListBucketResult {ns}><IsTruncated>true</IsTruncated><NextContinuationToken>t2</NextContinuationToken>"
        "<Contents><Key>1/2/a.webp</Key><Size>10</Size><LastModified>2026-12-01T10:00:00.000Z</LastModified>"
        "</Contents></ListBucketResult>",
        f"<ListBucketResult {ns}><IsTruncated>false</IsTruncated>"
        "<Contents><Key>1/2/b.webp</Key><Size>20</Size><LastModified>2026-12-02T10:00:00.000Z</LastModified>"
        "</Contents></ListBucketResult>",
    ]
    urls: list[str] = []

    def chamar(self, metodo, url, **_k):  # noqa: ANN001, ANN202
        urls.append(url)
        return 200, paginas[len(urls) - 1].encode()

    monkeypatch.setattr(ClienteR2, "_chamar", chamar)
    cliente = ClienteR2(conta=CONTA, bucket="b", chave_id="ID", chave_secreta="S")
    objetos = list(cliente.listar("1/"))
    assert [(o.chave, o.tamanho) for o in objetos] == [("1/2/a.webp", 10), ("1/2/b.webp", 20)]
    assert objetos[0].modificado == datetime(2026, 12, 1, 10, tzinfo=UTC)
    assert "continuation-token=t2" in urls[1] and "prefix=1%2F" in urls[0]


def test_falha_de_rede_vira_falhar2_sem_url(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    def cair(*_a, **_k):  # noqa: ANN202
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", cair)
    cliente = ClienteR2(conta=CONTA, bucket="b", chave_id="ID", chave_secreta="S")
    with pytest.raises(FalhaR2) as erro:
        cliente.gravar("1/2/x.webp", b"x", tipo="image/webp")
    assert "http" not in str(erro.value) and "Signature" not in str(erro.value)


# --- fotos no R2 (bucket em memória) ----------------------------------------------------------------

class FakeR2(ClienteR2):
    """Mesma interface do ClienteR2, com os objetos num dicionário."""

    def __init__(self) -> None:
        super().__init__(conta=CONTA, bucket="agro-mro-fotos", chave_id="ID", chave_secreta="S")
        object.__setattr__(self, "objetos", {})
        object.__setattr__(self, "falhar", False)

    def gravar(self, chave, dados, *, tipo, cache=None):  # noqa: ANN001, ANN201
        if self.falhar:
            raise FalhaR2("R2 inacessível (TimeoutError)")
        self.objetos[chave] = (dados, datetime.now(UTC) - timedelta(hours=2), tipo, cache)

    def ler(self, chave):  # noqa: ANN001, ANN201
        item = self.objetos.get(chave)
        return item[0] if item else None

    def existe(self, chave):  # noqa: ANN001, ANN201
        return chave in self.objetos

    def apagar(self, chave):  # noqa: ANN001, ANN201
        self.objetos.pop(chave, None)

    def listar(self, prefixo=""):  # noqa: ANN001, ANN201
        for chave, (dados, quando, *_r) in sorted(self.objetos.items()):
            if chave.startswith(prefixo):
                yield Objeto(chave=chave, tamanho=len(dados), modificado=quando)


def _settings_r2(**extra: object) -> AppSettings:
    return load_settings().model_copy(update={
        "FOTOS_ARMAZENAMENTO": "r2", "R2_FOTOS_CONTA": CONTA, "R2_FOTOS_CHAVE_ID": "ID",
        "R2_FOTOS_CHAVE_SECRETA": SecretStr("S"), **extra})


@pytest.fixture
def r2(monkeypatch: pytest.MonkeyPatch) -> FakeR2:
    falso = FakeR2()
    monkeypatch.setattr(fotos, "cliente_r2", lambda _settings: falso)
    return falso


@pytest.fixture
def client_r2(r2: FakeR2) -> TestClient:
    with TestClient(create_app(_settings_r2())) as c:
        yield c


def test_no_modo_r2_a_foto_vai_para_o_bucket_e_a_rota_redireciona(
        client_r2: TestClient, r2: FakeR2, base: dict, owner_engine: Engine) -> None:
    r = enviar(client_r2, base["ws"], base["mid"], imagem())
    assert r.status_code == 201, r.text
    [(chave, mini)] = _linhas(owner_engine, "SELECT storage_key, thumb_key FROM material_images")
    assert set(r2.objetos) == {chave, mini}
    dados, _quando, tipo, cache = r2.objetos[chave]
    assert tipo == "image/webp" and cache == fotos.CACHE_OBJETO
    pasta = client_r2.app.state.settings.UPLOAD_DIR  # type: ignore[attr-defined]
    assert not (pasta / str(base["ws"])).exists()  # nada no disco

    foto = r.json()
    for url, esperada in ((foto["url"], chave), (foto["thumb_url"], mini)):
        assert url.startswith("/api/v1/")  # a API continua dando o próprio endereço
        ida = client_r2.get(url, headers=cabecalhos(base["ws"], "leitura"), follow_redirects=False)
        assert ida.status_code == 302, ida.text
        destino = ida.headers["location"]
        assert destino.startswith(f"https://{CONTA}.r2.cloudflarestorage.com/agro-mro-fotos/{esperada}?")
        assert "X-Amz-Signature=" in destino
        assert "no-store" in ida.headers["cache-control"]


def test_no_modo_r2_outro_espaco_recebe_404_e_nenhum_link(
        client_r2: TestClient, r2: FakeR2, base: dict) -> None:
    foto = enviar(client_r2, base["ws"], base["mid"], imagem()).json()
    ida = client_r2.get(foto["url"], headers=cabecalhos(base["outro"]), follow_redirects=False)
    assert ida.status_code == 404
    assert "location" not in ida.headers and "r2.cloudflarestorage" not in ida.text
    outra = client_r2.get(f"/api/v1/materials/{base['mid_outro']}/images/{foto['id']}?size=full",
                          headers=cabecalhos(base["outro"]), follow_redirects=False)
    assert outra.status_code == 404


def test_no_modo_r2_remover_e_trocar_apagam_do_bucket(client_r2: TestClient, r2: FakeR2, base: dict) -> None:
    h = cabecalhos(base["ws"])
    foto = enviar(client_r2, base["ws"], base["mid"], imagem()).json()
    antigas = set(r2.objetos)
    troca = client_r2.put(f"/api/v1/materials/{base['mid']}/images/{foto['id']}/file", headers=h,
                          files={"file": ("nova.jpg", imagem((50, 50)), "image/jpeg")})
    assert troca.status_code == 200, troca.text
    assert len(r2.objetos) == 2 and not antigas & set(r2.objetos)
    assert client_r2.delete(f"/api/v1/materials/{base['mid']}/images/{foto['id']}", headers=h).status_code == 204
    assert r2.objetos == {}


def test_no_modo_r2_falha_ao_gravar_e_503_sem_registro(
        client_r2: TestClient, r2: FakeR2, base: dict, owner_engine: Engine) -> None:
    r2.falhar = True
    r = enviar(client_r2, base["ws"], base["mid"], imagem())
    assert r.status_code == 503, r.text
    assert r.json()["detail"]["code"] == "armazenamento_indisponivel"
    assert _linhas(owner_engine, "SELECT id FROM material_images") == []
    assert r2.objetos == {}


def test_config_r2_exige_as_credenciais(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FOTOS_ARMAZENAMENTO", "r2")
    monkeypatch.setenv("R2_FOTOS_CONTA", CONTA)
    monkeypatch.setenv("R2_FOTOS_CHAVE_SECRETA", "segredo-de-teste")
    with pytest.raises(ConfigError) as erro:
        load_settings()
    assert "R2_FOTOS_CHAVE_ID" in str(erro.value) and "segredo-de-teste" not in str(erro.value)
    monkeypatch.setenv("R2_FOTOS_CONTA", "nao-e-conta")
    monkeypatch.setenv("R2_FOTOS_CHAVE_ID", "ID")
    with pytest.raises(ConfigError) as erro:
        load_settings()
    assert "R2_FOTOS_CONTA" in str(erro.value)


# --- órfãos ----------------------------------------------------------------------------------------

def test_orfaos_do_disco_nunca_incluem_as_planilhas(tmp_path: Path) -> None:
    planilha = tmp_path / "importacoes" / "1" / "abc.csv"
    foto_orfa = tmp_path / "1" / "2" / ("b" * 32 + ".webp")
    for arquivo in (planilha, foto_orfa):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_bytes(b"x")
        os.utime(arquivo, (1_000, 1_000))
    assert fotos.arquivos_orfaos(tmp_path, set(), idade_minima_s=60, agora=10_000) == [foto_orfa.resolve()]


def test_orfaos_do_r2_respeitam_banco_idade_e_formato_da_chave() -> None:
    falso = FakeR2()
    conhecida, orfa, nova = ("1/2/" + c * 32 + ".webp" for c in "abc")
    for chave in (conhecida, orfa, "lixo/qualquer.txt"):
        falso.gravar(chave, b"x", tipo="image/webp")
    falso.objetos[nova] = (b"x", datetime.now(UTC), "image/webp", None)  # recém-enviada
    assert fotos.objetos_orfaos(falso, {conhecida}, idade_minima_s=3600) == [orfa]


def test_cli_limpa_orfaos_do_disco_sem_tocar_nas_planilhas(
        client: TestClient, base: dict, app_engine: Engine) -> None:
    assert enviar(client, base["ws"], base["mid"], imagem()).status_code == 201
    pasta = client.app.state.settings.UPLOAD_DIR  # type: ignore[attr-defined]
    planilha = pasta / "importacoes" / str(base["ws"]) / "guardada.csv"
    orfa = pasta / str(base["ws"]) / str(base["mid"]) / ("f" * 32 + ".webp")
    for arquivo in (planilha, orfa):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_bytes(b"x")
        os.utime(arquivo, (1_000, 1_000))
    saida = io.StringIO()
    assert cli(["limpar-fotos-orfas", "--apagar"], saida=saida, motor=app_engine) == 0
    assert "1 arquivo(s) de foto órfão(s) apagado(s)" in saida.getvalue()
    assert planilha.exists() and not orfa.exists()
    assert len(list((pasta / str(base["ws"])).rglob("*.webp"))) == 2  # a foto de verdade ficou


def test_cli_migra_fotos_para_o_r2_e_e_idempotente(
        client: TestClient, base: dict, app_engine: Engine, r2: FakeR2, monkeypatch: pytest.MonkeyPatch) -> None:
    assert enviar(client, base["ws"], base["mid"], imagem()).status_code == 201
    monkeypatch.setenv("R2_FOTOS_CONTA", CONTA)
    monkeypatch.setenv("R2_FOTOS_CHAVE_ID", "ID")
    monkeypatch.setenv("R2_FOTOS_CHAVE_SECRETA", "S")
    saida = io.StringIO()
    assert cli(["migrar-fotos-r2"], saida=saida, motor=app_engine) == 0
    assert "2 arquivo(s) copiado(s), 0 já estavam" in saida.getvalue()
    saida = io.StringIO()
    assert cli(["migrar-fotos-r2"], saida=saida, motor=app_engine) == 0
    assert "0 arquivo(s) copiado(s), 2 já estavam" in saida.getvalue()
    # Apagar do disco só depois de ligar o modo r2.
    assert cli(["migrar-fotos-r2", "--apagar-do-disco"], saida=io.StringIO(), motor=app_engine) == 1
    monkeypatch.setenv("FOTOS_ARMAZENAMENTO", "r2")
    saida = io.StringIO()
    assert cli(["migrar-fotos-r2", "--apagar-do-disco"], saida=saida, motor=app_engine) == 0
    assert "2 apagado(s) do disco" in saida.getvalue()
    pasta = client.app.state.settings.UPLOAD_DIR  # type: ignore[attr-defined]
    assert not list((pasta / str(base["ws"])).rglob("*.webp")) and len(r2.objetos) == 2


def test_demonstracao_apagada_leva_as_fotos_do_r2(app_engine: Engine, owner_engine: Engine, r2: FakeR2) -> None:
    with owner_engine.begin() as conn:
        demo = _ws(conn, "Demo", "demonstracao")
        conn.execute(text("UPDATE workspaces SET last_access_at = now() - interval '400 days', "
                          "demo_warnings_sent = 2, demo_warned_at = now() - interval '10 days' WHERE id = :w"),
                     {"w": demo})
    for chave in (f"{demo}/1/{'a' * 32}.webp", f"{demo}/1/{'a' * 32}_thumb.webp", f"{demo + 1}/1/{'b' * 32}.webp"):
        r2.gravar(chave, b"x", tipo="image/webp")
    resultado = demonstracao.limpar_demonstracoes(
        lambda: Session(app_engine), Path(os.environ["UPLOAD_DIR"]), agora=datetime.now(UTC),
        fotos_r2=fotos.ArmazenamentoR2(r2))
    assert resultado.apagados == [demo]
    assert list(r2.objetos) == [f"{demo + 1}/1/{'b' * 32}.webp"]  # só o do outro espaço ficou
