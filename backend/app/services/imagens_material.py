"""Fotos do material (até 3 por posição): validar, regravar, guardar e servir.

Regras (decisões do Hugo para a ficha do material, 30/11/2026):

- O tipo REAL manda: o Pillow abre o arquivo e só aceita JPEG, PNG ou WebP. Extensão e
  Content-Type do navegador são ignorados.
- Limites: 5 MB por arquivo (a rota corta a leitura no limite) e 40 megapixels.
- Toda foto é regravada: rotação do EXIF aplicada, metadados descartados (EXIF, GPS, XMP, ICC),
  WebP com o lado maior até 2000 px e miniatura WebP de até 480 px.
- Disco: ``{workspace_id}/{material_id}/{uuid4}.webp`` e ``..._thumb.webp`` dentro de
  UPLOAD_DIR. O nome original fica só no banco e o caminho nunca sai na API.
- Ordem segura: arquivo em nome temporário → commit no banco → renomear para o definitivo.
  Banco falhou: apaga o temporário. Excluir: banco primeiro, arquivo depois (arquivo órfão é
  aceitável e sai com scripts/limpar_imagens_orfas.py; registro sem arquivo não).
- Tudo filtrado por workspace: material ou foto de outro workspace = "não encontrado".
- O material é travado (SELECT ... FOR UPDATE) nas escritas: dois envios ao mesmo tempo não
  passam de 3 fotos nem repetem posição.
- Escrita incerta não tem retry automático: erro sobe para a rota e a tela pede novo envio.
"""

from __future__ import annotations

import hashlib
import io
import os
import time
import unicodedata
import uuid
import warnings
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Material, MaterialImage

LIMITE_FOTOS = 3
MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
LADO_MAXIMO = 2000
LADO_MINIATURA = 480
FORMATOS_ACEITOS = ("JPEG", "PNG", "WEBP")
MIME_GRAVADO = "image/webp"
SUFIXO_TEMPORARIO = ".tmp"


class ErroImagem(Exception):
    """Erro com código estável para a API e mensagem humana para a tela."""

    status = 422
    code = "image_invalid"
    message = "Não foi possível usar esta imagem."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class MaterialNaoEncontrado(ErroImagem):
    status, code, message = 404, "material_not_found", "Material não encontrado."


class ImagemNaoEncontrada(ErroImagem):
    status, code, message = 404, "image_not_found", "Foto não encontrada."


class ImagemGrande(ErroImagem):
    status, code = 413, "image_too_large"
    message = "A imagem tem mais de 5 MB. Reduza o tamanho e envie de novo."


class TipoNaoSuportado(ErroImagem):
    status, code = 415, "image_type_not_supported"
    message = "Esse arquivo não é uma imagem JPG, PNG ou WebP. Escolha outra imagem."


class PixelsDemais(ErroImagem):
    status, code = 422, "image_too_many_pixels"
    message = "A imagem tem mais de 40 megapixels. Reduza a resolução e envie de novo."


class LimiteDeFotos(ErroImagem):
    status, code = 409, "image_limit_reached"
    message = "Este material já tem 3 fotos. Remova ou troque uma delas."


class OrdemInvalida(ErroImagem):
    status, code = 422, "image_order_mismatch"
    message = "A nova ordem precisa conter exatamente as fotos deste material, sem repetir."


class ArquivoAusente(ErroImagem):
    status, code = 422, "file_missing"
    message = "Envie a imagem no campo \"file\" de um formulário multipart."


class ArquivoIndisponivel(ErroImagem):
    status, code = 404, "image_file_missing"
    message = "O arquivo desta foto não está disponível."


# --- processamento (sem banco) ---------------------------------------------------


@dataclass(frozen=True)
class Processada:
    completa: bytes
    miniatura: bytes
    largura: int
    altura: int


def processar(dados: bytes) -> Processada:
    """Reabre com o Pillow, confere tipo e tamanho, regrava em WebP sem metadados."""
    if len(dados) > MAX_BYTES:
        raise ImagemGrande()
    try:
        with warnings.catch_warnings():
            # Bomba de descompressão: o Pillow avisa acima de ~89 MP e recusa acima do dobro.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            imagem = Image.open(io.BytesIO(dados), formats=FORMATOS_ACEITOS)
            largura, altura = imagem.size
            if largura * altura > MAX_PIXELS:
                raise PixelsDemais()
            imagem.load()
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise PixelsDemais() from None
    except ErroImagem:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError):
        # Não abre como JPEG/PNG/WebP ou está corrompida no meio.
        raise TipoNaoSuportado() from None

    # Rotação do EXIF aplicada aos pixels; depois disso nenhum metadado segue adiante.
    imagem = ImageOps.exif_transpose(imagem)
    transparente = imagem.mode in ("RGBA", "LA", "PA") or "transparency" in imagem.info
    limpa = imagem.convert("RGBA" if transparente else "RGB")
    limpa.info.clear()

    completa = limpa.copy()
    completa.thumbnail((LADO_MAXIMO, LADO_MAXIMO), Image.Resampling.LANCZOS)
    miniatura = limpa.copy()
    miniatura.thumbnail((LADO_MINIATURA, LADO_MINIATURA), Image.Resampling.LANCZOS)
    return Processada(
        completa=_webp(completa, qualidade=85),
        miniatura=_webp(miniatura, qualidade=80),
        largura=completa.width,
        altura=completa.height,
    )


def _webp(imagem: Image.Image, *, qualidade: int) -> bytes:
    saida = io.BytesIO()
    # Sem exif/icc_profile/xmp: o WebP sai só com os pixels.
    imagem.save(saida, format="WEBP", quality=qualidade, method=4)
    return saida.getvalue()


def nome_para_exibir(nome: str | None) -> str:
    """Só o nome do arquivo (sem pasta), sem caracteres de controle, até 255."""
    base = (nome or "").replace("\\", "/").rsplit("/", 1)[-1]
    limpo = "".join(c for c in base if unicodedata.category(c)[0] != "C").strip()
    return (limpo or "foto")[:255]


# --- disco -----------------------------------------------------------------------


class Armazenamento:
    """Arquivos em UPLOAD_DIR. Só aceita chaves geradas aqui (sem '..', sem caminho absoluto)."""

    def __init__(self, raiz: Path) -> None:
        self.raiz = raiz.resolve()

    def caminho(self, chave: str) -> Path:
        destino = (self.raiz / chave).resolve()
        if self.raiz not in destino.parents:
            raise ValueError("chave fora de UPLOAD_DIR")
        return destino

    @staticmethod
    def novas_chaves(workspace_id: int, material_id: int) -> tuple[str, str]:
        nome = uuid.uuid4().hex
        pasta = f"{workspace_id}/{material_id}"
        return f"{pasta}/{nome}.webp", f"{pasta}/{nome}_thumb.webp"

    def gravar_temporario(self, chave: str, dados: bytes) -> Path:
        destino = self.caminho(chave + SUFIXO_TEMPORARIO)
        destino.parent.mkdir(parents=True, exist_ok=True)
        with open(destino, "xb") as arquivo:
            arquivo.write(dados)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        return destino

    def efetivar(self, chave: str) -> None:
        os.replace(self.caminho(chave + SUFIXO_TEMPORARIO), self.caminho(chave))

    def apagar(self, *chaves: str, temporario: bool = False) -> None:
        for chave in chaves:
            try:
                self.caminho(chave + (SUFIXO_TEMPORARIO if temporario else "")).unlink(missing_ok=True)
            except OSError:
                pass  # sobra vira órfão; o script de limpeza cuida

    def ler(self, chave: str) -> bytes:
        try:
            return self.caminho(chave).read_bytes()
        except FileNotFoundError:
            raise ArquivoIndisponivel() from None


# --- banco -----------------------------------------------------------------------


def _material(db: Session, workspace_id: int, material_id: int, *, travar: bool = False) -> Material:
    consulta = select(Material).where(Material.workspace_id == workspace_id, Material.id == material_id)
    if travar:
        consulta = consulta.with_for_update()
    material = db.scalars(consulta).one_or_none()
    if material is None:
        raise MaterialNaoEncontrado()
    return material


def _fotos(db: Session, workspace_id: int, material_id: int) -> list[MaterialImage]:
    return list(db.scalars(
        select(MaterialImage)
        .where(MaterialImage.workspace_id == workspace_id, MaterialImage.material_id == material_id)
        .order_by(MaterialImage.position)
    ))


def _foto(db: Session, workspace_id: int, material_id: int, image_id: int) -> MaterialImage:
    foto = db.scalars(select(MaterialImage).where(
        MaterialImage.workspace_id == workspace_id,
        MaterialImage.material_id == material_id,
        MaterialImage.id == image_id,
    )).one_or_none()
    if foto is None:
        raise ImagemNaoEncontrada()
    return foto


def para_api(foto: MaterialImage) -> dict:
    """O que a API mostra. Sem storage_key/thumb_key: o caminho nunca sai do servidor.

    ``?v=`` muda quando o arquivo muda (sha256): a troca de foto não fica presa no cache.
    """
    base = f"/api/v1/materials/{foto.material_id}/images/{foto.id}"
    versao = foto.sha256[:12]
    return {
        "id": foto.id,
        "position": foto.position,
        "original_name": foto.original_name,
        "width": foto.width,
        "height": foto.height,
        "size_bytes": foto.size_bytes,
        "url": f"{base}?size=full&v={versao}",
        "thumb_url": f"{base}?size=thumb&v={versao}",
    }


def conferir_material(db: Session, workspace_id: int, material_id: int) -> None:
    """404 antes de ler o upload (sem trava; a escrita trava de novo)."""
    _material(db, workspace_id, material_id)
    db.rollback()


def listar(db: Session, workspace_id: int, material_id: int) -> list[dict]:
    _material(db, workspace_id, material_id)
    return [para_api(f) for f in _fotos(db, workspace_id, material_id)]


def _gravar(
    db: Session, disco: Armazenamento, workspace_id: int, material_id: int, processada: Processada,
    aplicar,  # noqa: ANN001 (função que recebe (chave, chave_mini, sha, tamanho) e mexe na sessão)
) -> MaterialImage:
    chave, chave_mini = Armazenamento.novas_chaves(workspace_id, material_id)
    disco.gravar_temporario(chave, processada.completa)
    try:
        disco.gravar_temporario(chave_mini, processada.miniatura)
        foto = aplicar(chave, chave_mini, hashlib.sha256(processada.completa).hexdigest(),
                       len(processada.completa))
        db.commit()
    except BaseException:
        db.rollback()
        disco.apagar(chave, chave_mini, temporario=True)
        raise
    try:
        disco.efetivar(chave)
        disco.efetivar(chave_mini)
    except OSError:
        # Commit feito e arquivo não ficou no lugar: desfaz o registro para não sobrar foto
        # quebrada. Não tenta de novo: a tela mostra o erro e o usuário reenvia.
        _desfazer_registro(db, foto)
        disco.apagar(chave, chave_mini)
        disco.apagar(chave, chave_mini, temporario=True)
        raise
    return foto


def _desfazer_registro(db: Session, foto: MaterialImage) -> None:
    try:
        db.delete(foto)
        db.flush()
        _recompactar(db, foto.workspace_id, foto.material_id)
        db.commit()
    except Exception:
        db.rollback()


def adicionar(
    db: Session, disco: Armazenamento, workspace_id: int, material_id: int, nome: str | None, dados: bytes
) -> dict:
    processada = processar(dados)  # antes da trava: o trabalho pesado não segura o material
    _material(db, workspace_id, material_id, travar=True)
    atuais = _fotos(db, workspace_id, material_id)
    if len(atuais) >= LIMITE_FOTOS:
        db.rollback()
        raise LimiteDeFotos()

    def aplicar(chave: str, chave_mini: str, sha: str, tamanho: int) -> MaterialImage:
        foto = MaterialImage(
            workspace_id=workspace_id, material_id=material_id, position=len(atuais) + 1,
            storage_key=chave, thumb_key=chave_mini, original_name=nome_para_exibir(nome),
            mime_type=MIME_GRAVADO, size_bytes=tamanho, width=processada.largura,
            height=processada.altura, sha256=sha,
        )
        db.add(foto)
        db.flush()
        return foto

    return para_api(_gravar(db, disco, workspace_id, material_id, processada, aplicar))


def trocar_arquivo(
    db: Session, disco: Armazenamento, workspace_id: int, material_id: int, image_id: int,
    nome: str | None, dados: bytes,
) -> dict:
    processada = processar(dados)
    _material(db, workspace_id, material_id, travar=True)
    foto = _foto(db, workspace_id, material_id, image_id)
    antigas = (foto.storage_key, foto.thumb_key)

    def aplicar(chave: str, chave_mini: str, sha: str, tamanho: int) -> MaterialImage:
        foto.storage_key, foto.thumb_key = chave, chave_mini
        foto.original_name = nome_para_exibir(nome)
        foto.size_bytes, foto.sha256 = tamanho, sha
        foto.width, foto.height = processada.largura, processada.altura
        db.flush()
        return foto

    resultado = para_api(_gravar(db, disco, workspace_id, material_id, processada, aplicar))
    disco.apagar(*antigas)  # o registro já aponta para os novos; sobra vira órfão
    return resultado


def reordenar(db: Session, workspace_id: int, material_id: int, image_ids: list[int]) -> list[dict]:
    _material(db, workspace_id, material_id, travar=True)
    atuais = _fotos(db, workspace_id, material_id)
    if sorted(image_ids) != sorted(f.id for f in atuais) or len(set(image_ids)) != len(image_ids):
        db.rollback()
        raise OrdemInvalida()
    por_id = {f.id: f for f in atuais}
    for posicao, image_id in enumerate(image_ids, start=1):
        por_id[image_id].position = posicao  # UNIQUE adiado: só é cobrado no commit
    db.commit()
    return [para_api(por_id[i]) for i in image_ids]


def _recompactar(db: Session, workspace_id: int, material_id: int) -> None:
    for posicao, foto in enumerate(_fotos(db, workspace_id, material_id), start=1):
        foto.position = posicao


def remover(db: Session, disco: Armazenamento, workspace_id: int, material_id: int, image_id: int) -> None:
    _material(db, workspace_id, material_id, travar=True)
    foto = _foto(db, workspace_id, material_id, image_id)
    chaves = (foto.storage_key, foto.thumb_key)
    db.delete(foto)
    db.flush()
    _recompactar(db, workspace_id, material_id)
    db.commit()
    disco.apagar(*chaves)  # banco primeiro; se o arquivo ficar, é órfão (limpeza)


def arquivo(db: Session, disco: Armazenamento, workspace_id: int, material_id: int, image_id: int,
            tamanho: str) -> bytes:
    _material(db, workspace_id, material_id)
    foto = _foto(db, workspace_id, material_id, image_id)
    return disco.ler(foto.thumb_key if tamanho == "thumb" else foto.storage_key)


# --- limpeza de órfãos (scripts/limpar_imagens_orfas.py) ---------------------------


def arquivos_orfaos(raiz: Path, chaves_no_banco: Iterable[str], *, idade_minima_s: float = 3600,
                    agora: float | None = None) -> list[Path]:
    """Arquivos em UPLOAD_DIR sem registro no banco e mais velhos que ``idade_minima_s``.

    A idade mínima protege envios em andamento (temporário ainda sem commit).
    """
    agora = time.time() if agora is None else agora
    conhecidas = set(chaves_no_banco)
    raiz = raiz.resolve()
    orfaos = []
    for caminho in sorted(raiz.rglob("*")):
        if not caminho.is_file():
            continue
        chave = caminho.relative_to(raiz).as_posix()
        if chave in conhecidas or chave.startswith(".escrita-"):
            continue
        if agora - caminho.stat().st_mtime >= idade_minima_s:
            orfaos.append(caminho)
    return orfaos
