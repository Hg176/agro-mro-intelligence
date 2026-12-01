"""Fotos do material (/api/v1/materials/{id}/images...) no PostgreSQL.

Imagens geradas aqui mesmo com o Pillow (nada de foto real). UPLOAD_DIR é a pasta temporária da
sessão (conftest). O workspace vem da sessão (cookie de uma sessão real criada no teste).
"""

from __future__ import annotations

import io
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import AppSettings
from app.main import create_app
from app.services.imagens_material import arquivos_orfaos, nome_para_exibir
from tests.sessao_teste import cabecalhos

CAMPOS = {"id", "position", "original_name", "width", "height", "size_bytes", "url", "thumb_url"}


def imagem(formato: str = "JPEG", tamanho: tuple[int, int] = (40, 30), *, modo: str = "RGB",
           exif: Image.Exif | None = None) -> bytes:
    saida = io.BytesIO()
    figura = Image.new(modo, tamanho, color=(30, 120, 80) if modo == "RGB" else 128)
    extra = {"exif": exif} if exif is not None else {}
    figura.save(saida, format=formato, **extra)
    return saida.getvalue()


def _ws(conn, nome: str) -> int:
    return conn.execute(text("INSERT INTO workspaces (name, plan_state) VALUES (:n, 'ativo') RETURNING id"), {"n": nome}).scalar_one()


def _material(conn, ws: int, code: str = "000100", local: str = "ALMOX-01") -> int:
    return conn.execute(text(
        "INSERT INTO materials (workspace_id, code, location, short_description, unit) "
        "VALUES (:ws, :c, :l, 'Rolamento fictício', 'UN') RETURNING id"),
        {"ws": ws, "c": code, "l": local}).scalar_one()


@pytest.fixture
def base(app_engine: Engine) -> dict[str, int]:
    with app_engine.begin() as conn:
        ws, outro = _ws(conn, "Espaço A"), _ws(conn, "Espaço B")
        return {
            "ws": ws, "mid": _material(conn, ws), "mid2": _material(conn, ws, local="ALMOX-02"),
            "outro": outro, "mid_outro": _material(conn, outro),
        }


def _h(ws: int) -> dict[str, str]:
    return cabecalhos(ws)


def enviar(client: TestClient, ws: int, mid: int, dados: bytes, nome: str = "foto.jpg",
           tipo: str = "image/jpeg"):
    return client.post(f"/api/v1/materials/{mid}/images", headers=_h(ws), files={"file": (nome, dados, tipo)})


def _upload_dir(client: TestClient) -> Path:
    return client.app.state.settings.UPLOAD_DIR  # type: ignore[attr-defined]


def _chaves(owner_engine: Engine) -> list[tuple[str, str]]:
    with owner_engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(
            "SELECT storage_key, thumb_key FROM material_images ORDER BY id"))]


def _arquivos(client: TestClient, ws: int, mid: int) -> set[str]:
    pasta = _upload_dir(client) / str(ws) / str(mid)
    return {p.name for p in pasta.iterdir()} if pasta.exists() else set()


# --- envio ---------------------------------------------------------------------------------------

def test_envia_jpeg_png_e_webp_e_lista_em_ordem(client: TestClient, base: dict, owner_engine: Engine) -> None:
    ws, mid = base["ws"], base["mid"]
    for formato, nome, tipo in (("JPEG", "frente.jpg", "image/jpeg"), ("PNG", "lado.png", "image/png"),
                                ("WEBP", "etiqueta.webp", "image/webp")):
        r = enviar(client, ws, mid, imagem(formato), nome, tipo)
        assert r.status_code == 201, r.text
        assert set(r.json()) == CAMPOS
    lista = client.get(f"/api/v1/materials/{mid}/images", headers=_h(ws)).json()
    assert [(f["position"], f["original_name"]) for f in lista] == [
        (1, "frente.jpg"), (2, "lado.png"), (3, "etiqueta.webp")]
    primeira = lista[0]
    assert primeira["url"].startswith(f"/api/v1/materials/{mid}/images/{primeira['id']}?size=full&v=")
    assert primeira["thumb_url"].startswith(f"/api/v1/materials/{mid}/images/{primeira['id']}?size=thumb&v=")

    # Caminho no disco: {workspace}/{material}/{uuid}.webp; nunca aparece na resposta.
    texto = client.get(f"/api/v1/materials/{mid}/images", headers=_h(ws)).text
    assert str(_upload_dir(client)) not in texto
    for chave, mini in _chaves(owner_engine):
        assert chave.startswith(f"{ws}/{mid}/") and chave.endswith(".webp")
        assert mini == chave.removesuffix(".webp") + "_thumb.webp"
        assert chave not in texto and chave.rsplit("/", 1)[1] not in texto
        assert (_upload_dir(client) / chave).is_file() and (_upload_dir(client) / mini).is_file()
    assert not any(n.endswith(".tmp") for n in _arquivos(client, ws, mid))


def test_regrava_em_webp_com_lado_maximo_e_miniatura(client: TestClient, base: dict, owner_engine: Engine) -> None:
    r = enviar(client, base["ws"], base["mid"], imagem("PNG", (2500, 1000)), "grande.png", "image/png")
    assert r.status_code == 201
    assert (r.json()["width"], r.json()["height"]) == (2000, 800)
    chave, mini = _chaves(owner_engine)[0]
    with Image.open(_upload_dir(client) / chave) as completa:
        assert completa.format == "WEBP" and completa.size == (2000, 800)
    with Image.open(_upload_dir(client) / mini) as miniatura:
        assert miniatura.format == "WEBP" and max(miniatura.size) == 480
    assert r.json()["size_bytes"] == (_upload_dir(client) / chave).stat().st_size


def test_exif_e_gps_saem_e_a_rotacao_e_aplicada(client: TestClient, base: dict, owner_engine: Engine) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: girar 90°
    exif[0x010F] = "Fabricante fictício"
    exif.get_ifd(0x8825)[2] = (15.0, 35.0, 0.0)  # GPSLatitude
    original = imagem("JPEG", (40, 20), exif=exif)
    with Image.open(io.BytesIO(original)) as conferida:
        assert conferida.getexif()[0x0112] == 6  # a massa tem EXIF de verdade

    r = enviar(client, base["ws"], base["mid"], original)
    assert r.status_code == 201
    assert (r.json()["width"], r.json()["height"]) == (20, 40)  # girada
    for chave in _chaves(owner_engine)[0]:
        dados = (_upload_dir(client) / chave).read_bytes()
        assert b"Exif" not in dados and b"Fabricante" not in dados
        with Image.open(io.BytesIO(dados)) as gravada:
            assert dict(gravada.getexif()) == {}
            assert not {"exif", "xmp", "icc_profile"} & set(gravada.info)


def test_nome_original_fica_so_no_banco_e_sem_pasta(client: TestClient, base: dict, owner_engine: Engine) -> None:
    r = enviar(client, base["ws"], base["mid"], imagem(), "../../segredo/../foto final.jpg")
    assert r.status_code == 201
    assert r.json()["original_name"] == "foto final.jpg"
    chave, _ = _chaves(owner_engine)[0]
    assert "foto" not in chave and ".." not in chave and "segredo" not in chave


@pytest.mark.parametrize(("recebido", "exibido"), [
    ("C:\\Users\\fulano\\foto.jpg", "foto.jpg"),
    ("foto\x00\x1f final.jpg", "foto final.jpg"),
    ("", "foto"),
    (None, "foto"),
    ("a" * 300 + ".jpg", "a" * 255),
])
def test_nome_para_exibir(recebido: str | None, exibido: str) -> None:
    assert nome_para_exibir(recebido) == exibido


def test_texto_renomeado_para_jpg_e_415(client: TestClient, base: dict) -> None:
    r = enviar(client, base["ws"], base["mid"], b"isto nao e imagem " * 100, "falsa.jpg", "image/jpeg")
    assert r.status_code == 415
    assert r.json()["detail"]["code"] == "image_type_not_supported"
    assert _arquivos(client, base["ws"], base["mid"]) == set()


@pytest.mark.parametrize("formato", ["GIF", "BMP", "TIFF"])
def test_outros_formatos_de_imagem_sao_415(client: TestClient, base: dict, formato: str) -> None:
    r = enviar(client, base["ws"], base["mid"], imagem(formato), "foto.jpg", "image/jpeg")
    assert r.status_code == 415


def test_jpeg_cortado_no_meio_e_415(client: TestClient, base: dict) -> None:
    inteira = imagem("JPEG", (400, 300))
    r = enviar(client, base["ws"], base["mid"], inteira[: len(inteira) // 2])
    assert r.status_code == 415


def test_acima_de_5_mb_e_413(client: TestClient, base: dict) -> None:
    # 6 MB: recusado pelo Content-Length, antes de ler o corpo.
    r = enviar(client, base["ws"], base["mid"], os.urandom(6 * 1024 * 1024))
    assert r.status_code == 413
    assert r.json()["detail"]["code"] == "image_too_large"
    # Um pouco acima de 5 MB (cabe na folga do envelope): recusado pela contagem do arquivo.
    r = enviar(client, base["ws"], base["mid"], os.urandom(5 * 1024 * 1024 + 10))
    assert r.status_code == 413
    assert _arquivos(client, base["ws"], base["mid"]) == set()


def test_acima_de_40_megapixels_e_422(client: TestClient, base: dict) -> None:
    dados = imagem("PNG", (6400, 6300), modo="L")  # 40,3 MP, arquivo pequeno (cor única)
    assert len(dados) < 5 * 1024 * 1024
    r = enviar(client, base["ws"], base["mid"], dados, "enorme.png", "image/png")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "image_too_many_pixels"


def test_quarta_foto_e_409(client: TestClient, base: dict) -> None:
    for _ in range(3):
        assert enviar(client, base["ws"], base["mid"], imagem()).status_code == 201
    r = enviar(client, base["ws"], base["mid"], imagem())
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "image_limit_reached"
    assert r.json()["detail"]["message"]


def test_sem_campo_file_e_422(client: TestClient, base: dict) -> None:
    r = client.post(f"/api/v1/materials/{base['mid']}/images", headers=_h(base["ws"]),
                    files={"foto": ("foto.jpg", imagem(), "image/jpeg")})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "file_missing"
    r = client.post(f"/api/v1/materials/{base['mid']}/images", headers=_h(base["ws"]), json={"file": "x"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "file_missing"


def test_falha_no_banco_apaga_o_temporario(client: TestClient, base: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    def falha(self: Session) -> None:
        raise RuntimeError("banco caiu no commit (simulado)")

    monkeypatch.setattr(Session, "commit", falha)
    with pytest.raises(RuntimeError, match="simulado"):
        enviar(client, base["ws"], base["mid"], imagem())
    monkeypatch.undo()
    assert _arquivos(client, base["ws"], base["mid"]) == set()
    assert client.get(f"/api/v1/materials/{base['mid']}/images", headers=_h(base["ws"])).json() == []


# --- trocar, reordenar, remover, baixar -----------------------------------------------------------

def test_trocar_arquivo_mantem_id_e_posicao(client: TestClient, base: dict, owner_engine: Engine) -> None:
    ws, mid = base["ws"], base["mid"]
    enviar(client, ws, mid, imagem())
    antes = enviar(client, ws, mid, imagem("PNG"), "velha.png", "image/png").json()
    velhas = _chaves(owner_engine)[1]
    r = client.put(f"/api/v1/materials/{mid}/images/{antes['id']}/file", headers=_h(ws),
                   files={"file": ("nova.jpg", imagem("JPEG", (80, 60)), "image/jpeg")})
    assert r.status_code == 200, r.text
    depois = r.json()
    assert (depois["id"], depois["position"], depois["original_name"]) == (antes["id"], 2, "nova.jpg")
    assert depois["url"] != antes["url"]  # ?v= muda: o cache não segura a foto antiga
    assert (depois["width"], depois["height"]) == (80, 60)
    for chave in velhas:
        assert not (_upload_dir(client) / chave).exists()
    assert len(_arquivos(client, ws, mid)) == 4


def test_trocar_com_arquivo_invalido_mantem_a_foto(client: TestClient, base: dict, owner_engine: Engine) -> None:
    foto = enviar(client, base["ws"], base["mid"], imagem()).json()
    chaves = _chaves(owner_engine)
    r = client.put(f"/api/v1/materials/{base['mid']}/images/{foto['id']}/file", headers=_h(base["ws"]),
                   files={"file": ("x.jpg", b"nada", "image/jpeg")})
    assert r.status_code == 415
    assert _chaves(owner_engine) == chaves
    assert all((_upload_dir(client) / c).is_file() for c in chaves[0])


def test_reordenar_a_primeira_vira_capa(client: TestClient, base: dict) -> None:
    ws, mid = base["ws"], base["mid"]
    a, b, c = (enviar(client, ws, mid, imagem(), f"{n}.jpg").json()["id"] for n in "abc")
    r = client.put(f"/api/v1/materials/{mid}/images/order", headers=_h(ws), json={"image_ids": [c, a, b]})
    assert r.status_code == 200
    assert [(f["id"], f["position"]) for f in r.json()] == [(c, 1), (a, 2), (b, 3)]
    lista = client.get(f"/api/v1/materials/{mid}/images", headers=_h(ws)).json()
    assert [f["id"] for f in lista] == [c, a, b]


def test_ordem_que_nao_bate_e_422(client: TestClient, base: dict) -> None:
    ws, mid = base["ws"], base["mid"]
    a, b = (enviar(client, ws, mid, imagem()).json()["id"] for _ in range(2))
    outra = enviar(client, ws, base["mid2"], imagem()).json()["id"]
    for ids in ([a], [a, a], [a, b, outra], [b, outra]):
        r = client.put(f"/api/v1/materials/{mid}/images/order", headers=_h(ws), json={"image_ids": ids})
        assert r.status_code == 422, ids
        assert r.json()["detail"]["code"] == "image_order_mismatch"
    r = client.put(f"/api/v1/materials/{mid}/images/order", headers=_h(ws), json={"image_ids": [a, b], "x": 1})
    assert r.status_code == 422
    assert [f["id"] for f in client.get(f"/api/v1/materials/{mid}/images", headers=_h(ws)).json()] == [a, b]


def test_remover_recompacta_posicoes_e_apaga_arquivos(client: TestClient, base: dict, owner_engine: Engine) -> None:
    ws, mid = base["ws"], base["mid"]
    a, b, c = (enviar(client, ws, mid, imagem()).json()["id"] for _ in range(3))
    chaves_b = _chaves(owner_engine)[1]
    r = client.delete(f"/api/v1/materials/{mid}/images/{b}", headers=_h(ws))
    assert r.status_code == 204 and r.content == b""
    lista = client.get(f"/api/v1/materials/{mid}/images", headers=_h(ws)).json()
    assert [(f["id"], f["position"]) for f in lista] == [(a, 1), (c, 2)]
    assert not any((_upload_dir(client) / k).exists() for k in chaves_b)
    # Remover a capa: a seguinte vira capa.
    client.delete(f"/api/v1/materials/{mid}/images/{a}", headers=_h(ws))
    assert [(f["id"], f["position"]) for f in
            client.get(f"/api/v1/materials/{mid}/images", headers=_h(ws)).json()] == [(c, 1)]
    # E com 3 de novo o limite volta a valer.
    enviar(client, ws, mid, imagem())
    enviar(client, ws, mid, imagem())
    assert enviar(client, ws, mid, imagem()).status_code == 409


def test_baixar_miniatura_e_completa_com_cabecalhos(client: TestClient, base: dict) -> None:
    foto = enviar(client, base["ws"], base["mid"], imagem("JPEG", (1200, 900))).json()
    for url, lado in ((foto["url"], 1200), (foto["thumb_url"], 480)):
        r = client.get(url, headers=_h(base["ws"]))
        assert r.status_code == 200
        assert r.headers["content-type"] == "image/webp"
        assert r.headers["cache-control"] == "private, no-store"  # D11-A06: toda a API
        assert r.headers["vary"] == "Cookie"
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["content-disposition"] == "inline"
        with Image.open(io.BytesIO(r.content)) as baixada:
            assert max(baixada.size) == lado
    r = client.get(f"/api/v1/materials/{base['mid']}/images/{foto['id']}?size=enorme", headers=_h(base["ws"]))
    assert r.status_code == 422


def test_registro_sem_arquivo_responde_404_sem_caminho(client: TestClient, base: dict, owner_engine: Engine) -> None:
    foto = enviar(client, base["ws"], base["mid"], imagem()).json()
    chave, _ = _chaves(owner_engine)[0]
    (_upload_dir(client) / chave).unlink()
    r = client.get(foto["url"], headers=_h(base["ws"]))
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "image_file_missing"
    assert chave not in r.text and str(_upload_dir(client)) not in r.text


# --- isolamento -----------------------------------------------------------------------------------

def test_acesso_cruzado_404_em_todas_as_rotas(client: TestClient, base: dict) -> None:
    ws, mid, outro, mid_outro = base["ws"], base["mid"], base["outro"], base["mid_outro"]
    minha = enviar(client, ws, mid, imagem()).json()["id"]
    alheia = enviar(client, outro, mid_outro, imagem()).json()["id"]
    arquivo = {"file": ("x.jpg", imagem(), "image/jpeg")}

    # Material de outro workspace: 404 igual a inexistente, em toda rota.
    for alvo in (mid_outro, 999_999):
        chamadas = [
            client.get(f"/api/v1/materials/{alvo}/images", headers=_h(ws)),
            client.post(f"/api/v1/materials/{alvo}/images", headers=_h(ws), files=arquivo),
            client.put(f"/api/v1/materials/{alvo}/images/order", headers=_h(ws), json={"image_ids": [alheia]}),
            client.put(f"/api/v1/materials/{alvo}/images/{alheia}/file", headers=_h(ws), files=arquivo),
            client.delete(f"/api/v1/materials/{alvo}/images/{alheia}", headers=_h(ws)),
            client.get(f"/api/v1/materials/{alvo}/images/{alheia}?size=thumb", headers=_h(ws)),
        ]
        for r in chamadas:
            assert r.status_code == 404, (r.request.method, r.request.url, r.text)
            assert r.json()["detail"]["code"] == "material_not_found"

    # Material próprio com image_id de outro workspace (ou de outro material meu): 404.
    do_outro_material = enviar(client, ws, base["mid2"], imagem()).json()["id"]
    for foto in (alheia, do_outro_material, 999_999):
        chamadas = [
            client.put(f"/api/v1/materials/{mid}/images/{foto}/file", headers=_h(ws), files=arquivo),
            client.delete(f"/api/v1/materials/{mid}/images/{foto}", headers=_h(ws)),
            client.get(f"/api/v1/materials/{mid}/images/{foto}", headers=_h(ws)),
        ]
        for r in chamadas:
            assert r.status_code == 404, (r.request.method, r.request.url)
            assert r.json()["detail"]["code"] == "image_not_found"

    # Nada do outro workspace mudou e a minha continua lá.
    assert [f["id"] for f in client.get(f"/api/v1/materials/{mid_outro}/images", headers=_h(outro)).json()] == [alheia]
    assert [f["id"] for f in client.get(f"/api/v1/materials/{mid}/images", headers=_h(ws)).json()] == [minha]


def test_sem_sessao_401_e_em_producao_a_mesma_sessao(client: TestClient, base: dict) -> None:
    r = client.get(f"/api/v1/materials/{base['mid']}/images")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "sessao_expirada"
    settings = AppSettings(APP_ENV="prod", DATABASE_URL=os.environ["DATABASE_URL"])
    with TestClient(create_app(settings)) as prod:
        r = prod.post(f"/api/v1/materials/{base['mid']}/images", headers=_h(base["ws"]),
                      files={"file": ("x.jpg", imagem(), "image/jpeg")})
    assert r.status_code == 201


# --- limpeza de órfãos ----------------------------------------------------------------------------

def test_arquivos_orfaos_respeita_banco_e_idade(tmp_path: Path) -> None:
    (tmp_path / "1" / "2").mkdir(parents=True)
    conhecida = tmp_path / "1" / "2" / "a.webp"
    orfa_velha = tmp_path / "1" / "2" / "b.webp"
    orfa_nova = tmp_path / "1" / "2" / "c.webp.tmp"
    for arquivo in (conhecida, orfa_velha, orfa_nova):
        arquivo.write_bytes(b"x")
    os.utime(orfa_velha, (1_000, 1_000))
    os.utime(conhecida, (1_000, 1_000))
    agora = orfa_nova.stat().st_mtime + 10
    assert arquivos_orfaos(tmp_path, {"1/2/a.webp"}, idade_minima_s=3600, agora=agora) == [orfa_velha.resolve()]
