"""Fotos do material (até 3 por posição): validar, regravar, guardar e servir.

Regras (decisões do Hugo para a ficha do material, 30/11/2026):

- O tipo REAL manda: o Pillow abre o arquivo e só aceita JPEG, PNG ou WebP. Extensão e
  Content-Type do navegador são ignorados.
- Limites: 5 MB por arquivo (a rota corta a leitura no limite) e 40 megapixels.
- Toda foto é regravada: rotação do EXIF aplicada, metadados descartados (EXIF, GPS, XMP, ICC),
  WebP com o lado maior até 2000 px e miniatura WebP de até 480 px. Teto do arquivo GRAVADO
  (Hugo, 14/12/2026): se o WebP passar de 800 KiB, regrava com menos qualidade e, se preciso,
  menor (até 1024 px). Assim a foto mais "difícil" ocupa menos de 1 MB.
- Cota por espaço (app/services/cota.py): fotos e planilhas guardadas somam no mesmo limite
  (10 GB nos planos pagos). Envio que passaria do limite: 409 cota_cheia.
- Freio por usuário: 30 envios (novo ou troca) por minuto e 300 por hora (429 com Retry-After).
- Onde fica o arquivo (FOTOS_ARMAZENAMENTO): "disco" (padrão) = UPLOAD_DIR na VPS; "r2" = bucket
  privado no Cloudflare R2, e a rota do arquivo responde 302 para um link assinado (6 h).
  Chave igual nos dois: ``{workspace_id}/{material_id}/{uuid4}.webp`` e ``..._thumb.webp``.
  O nome original fica só no banco e a chave nunca sai na API.
- Ordem segura no disco: arquivo em nome temporário → commit no banco → renomear para o
  definitivo. No R2 (não há renomear): grava na chave definitiva → commit; banco falhou, apaga o
  objeto. Excluir: banco primeiro, arquivo depois (arquivo órfão é aceitável e sai com
  ``python -m app.cli limpar-fotos-orfas``; registro sem arquivo não).
- Tudo filtrado por workspace: material ou foto de outro workspace = "não encontrado".
- O material é travado (SELECT ... FOR UPDATE) nas escritas: dois envios ao mesmo tempo não
  passam de 3 fotos nem repetem posição.
- Escrita incerta não tem retry automático: erro sobe para a rota e a tela pede novo envio.
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import time
import unicodedata
import uuid
import warnings
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.limites import JanelaDeslizante
from app.models import Material, MaterialImage
from app.services import cota
from app.services.objetos_r2 import ClienteR2, FalhaR2

LOG = logging.getLogger("agro_mro.fotos")

LIMITE_FOTOS = 3
MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
LADO_MAXIMO = 2000
LADO_MINIATURA = 480
# Teto do arquivo gravado e as tentativas, em ordem, até caber (lado maior, qualidade).
TETO_GRAVADO_BYTES = 800 * 1024
TENTATIVAS_GRAVACAO = ((LADO_MAXIMO, 85), (LADO_MAXIMO, 75), (1600, 70), (1280, 65), (1024, 60))
FORMATOS_ACEITOS = ("JPEG", "PNG", "WEBP")
MIME_GRAVADO = "image/webp"
SUFIXO_TEMPORARIO = ".tmp"
# A chave tem uuid novo a cada envio: o objeto nunca muda, o navegador pode guardar à vontade.
CACHE_OBJETO = "private, max-age=31536000, immutable"

# Freio por usuário (um processo só: ver app/core/limites.py). O Nginx tem outro, por IP.
ENVIOS_POR_MINUTO = JanelaDeslizante(30, 60)
ENVIOS_POR_HORA = JanelaDeslizante(300, 3600)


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


class ArmazenamentoIndisponivel(ErroImagem):
    status, code = 503, "armazenamento_indisponivel"
    message = "Não foi possível guardar a foto agora. Nada foi alterado. Tente de novo em alguns minutos."


class CotaCheia(ErroImagem):
    status, code = 409, "cota_cheia"


class MuitosEnvios(ErroImagem):
    status, code = 429, "muitas_tentativas"

    def __init__(self, segundos: int) -> None:
        minutos = max(1, round(segundos / 60))
        quando = "1 minuto" if minutos == 1 else f"{minutos} minutos"
        super().__init__(f"Muitas fotos enviadas em pouco tempo. Espere {quando} e tente de novo.")
        self.retry_after = segundos


def conferir_envio(user_id: int) -> None:
    """Freio por usuário antes de ler o upload (novo envio ou troca de arquivo)."""
    for janela in (ENVIOS_POR_MINUTO, ENVIOS_POR_HORA):
        espera = janela.tentar(user_id)
        if espera is not None:
            LOG.info("envio de foto recusado", extra={"user_id": user_id, "estado": "limite_envios"})
            raise MuitosEnvios(espera)


def zerar_limites() -> None:
    """Para os testes."""
    for janela in (ENVIOS_POR_MINUTO, ENVIOS_POR_HORA):
        janela.limpar()


# --- processamento (sem banco) ---------------------------------------------------


@dataclass(frozen=True)
class Processada:
    completa: bytes
    miniatura: bytes
    largura: int
    altura: int

    @property
    def total_bytes(self) -> int:
        return len(self.completa) + len(self.miniatura)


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

    completa, dados_completa = _gravar_com_teto(limpa)
    miniatura = limpa.copy()
    miniatura.thumbnail((LADO_MINIATURA, LADO_MINIATURA), Image.Resampling.LANCZOS)
    return Processada(
        completa=dados_completa,
        miniatura=_webp(miniatura, qualidade=80),
        largura=completa.width,
        altura=completa.height,
    )


def _gravar_com_teto(limpa: Image.Image) -> tuple[Image.Image, bytes]:
    """Primeira tentativa que fica até TETO_GRAVADO_BYTES (a última vale de qualquer jeito)."""
    for lado, qualidade in TENTATIVAS_GRAVACAO:
        reduzida = limpa.copy()
        reduzida.thumbnail((lado, lado), Image.Resampling.LANCZOS)
        dados = _webp(reduzida, qualidade=qualidade)
        if len(dados) <= TETO_GRAVADO_BYTES:
            break
    return reduzida, dados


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
    """Arquivos em UPLOAD_DIR. Só aceita chaves geradas aqui (sem '..', sem caminho absoluto).

    Fotos (modo "disco") e planilhas da importação (sempre) usam esta classe.
    """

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

    def link(self, chave: str) -> str | None:
        """No disco não há link: a rota devolve o conteúdo."""
        return None


_CHAVE_FOTO = re.compile(r"[0-9]+/[0-9]+/[0-9a-f]{32}(_thumb)?\.webp")


class ArmazenamentoR2:
    """Fotos num bucket privado do R2. Mesma interface do disco (o serviço não muda).

    Não há temporário nem renomear: ``gravar_temporario`` já grava na chave definitiva e
    ``apagar(..., temporario=True)`` apaga essa chave. Falha de rede ou recusa do R2 vira
    ArmazenamentoIndisponivel (503), sem nova tentativa automática.
    """

    def __init__(self, cliente: ClienteR2) -> None:
        self.cliente = cliente

    @staticmethod
    def _conferir(chave: str) -> str:
        if not _CHAVE_FOTO.fullmatch(chave):
            raise ValueError("chave de foto inválida")
        return chave

    def gravar_temporario(self, chave: str, dados: bytes) -> None:
        try:
            self.cliente.gravar(self._conferir(chave), dados, tipo=MIME_GRAVADO, cache=CACHE_OBJETO)
        except FalhaR2 as exc:
            LOG.warning("R2: gravação da foto falhou", extra={"erro_tipo": str(exc)})
            raise ArmazenamentoIndisponivel() from None

    def efetivar(self, chave: str) -> None:
        return None

    def apagar(self, *chaves: str, temporario: bool = False) -> None:
        for chave in chaves:
            try:
                self.cliente.apagar(self._conferir(chave))
            except (FalhaR2, ValueError):
                pass  # sobra vira órfão; a limpeza cuida

    def ler(self, chave: str) -> bytes:
        try:
            dados = self.cliente.ler(self._conferir(chave))
        except FalhaR2:
            raise ArmazenamentoIndisponivel() from None
        if dados is None:
            raise ArquivoIndisponivel()
        return dados

    def link(self, chave: str) -> str:
        return self.cliente.link_navegador(self._conferir(chave))

    def apagar_espaco(self, workspace_id: int) -> int:
        """Apaga todas as fotos do espaço (prefixo "{id}/"). Devolve quantas."""
        apagadas = 0
        for objeto in list(self.cliente.listar(f"{int(workspace_id)}/")):
            self.cliente.apagar(objeto.chave)
            apagadas += 1
        return apagadas


ArmazenamentoFotos = Armazenamento | ArmazenamentoR2


def cliente_r2(settings) -> ClienteR2:  # noqa: ANN001 (AppSettings; evita import circular)
    return ClienteR2(
        conta=settings.R2_FOTOS_CONTA, bucket=settings.R2_FOTOS_BUCKET, chave_id=settings.R2_FOTOS_CHAVE_ID,
        chave_secreta=settings.R2_FOTOS_CHAVE_SECRETA.get_secret_value(),
    )


def armazenamento_fotos(settings) -> ArmazenamentoFotos:  # noqa: ANN001
    """Onde as fotos ficam, conforme FOTOS_ARMAZENAMENTO."""
    if settings.FOTOS_ARMAZENAMENTO == "r2":
        return ArmazenamentoR2(cliente_r2(settings))
    return Armazenamento(settings.UPLOAD_DIR)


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
    db: Session, disco: ArmazenamentoFotos, workspace_id: int, material_id: int, processada: Processada,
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


def _conferir_cota(db: Session, workspace_id: int, limite_bytes: int | None, acrescimo: int) -> None:
    if limite_bytes is None:
        return
    try:
        cota.conferir(db, workspace_id, limite_bytes, acrescimo)
    except cota.CotaCheia as exc:
        db.rollback()
        raise CotaCheia(exc.mensagem) from None


def adicionar(
    db: Session, disco: ArmazenamentoFotos, workspace_id: int, material_id: int, nome: str | None, dados: bytes,
    *, limite_bytes: int | None = None,
) -> dict:
    """``limite_bytes``: cota do espaço (None = sem conferir; os testes antigos e a CLI)."""
    processada = processar(dados)  # antes da trava: o trabalho pesado não segura o material
    _material(db, workspace_id, material_id, travar=True)
    atuais = _fotos(db, workspace_id, material_id)
    if len(atuais) >= LIMITE_FOTOS:
        db.rollback()
        raise LimiteDeFotos()
    _conferir_cota(db, workspace_id, limite_bytes, processada.total_bytes)

    def aplicar(chave: str, chave_mini: str, sha: str, tamanho: int) -> MaterialImage:
        foto = MaterialImage(
            workspace_id=workspace_id, material_id=material_id, position=len(atuais) + 1,
            storage_key=chave, thumb_key=chave_mini, original_name=nome_para_exibir(nome),
            mime_type=MIME_GRAVADO, size_bytes=tamanho, thumb_size_bytes=len(processada.miniatura),
            width=processada.largura, height=processada.altura, sha256=sha,
        )
        db.add(foto)
        db.flush()
        return foto

    return para_api(_gravar(db, disco, workspace_id, material_id, processada, aplicar))


def trocar_arquivo(
    db: Session, disco: ArmazenamentoFotos, workspace_id: int, material_id: int, image_id: int,
    nome: str | None, dados: bytes, *, limite_bytes: int | None = None,
) -> dict:
    processada = processar(dados)
    _material(db, workspace_id, material_id, travar=True)
    foto = _foto(db, workspace_id, material_id, image_id)
    antigas = (foto.storage_key, foto.thumb_key)
    _conferir_cota(db, workspace_id, limite_bytes,
                   processada.total_bytes - foto.size_bytes - foto.thumb_size_bytes)

    def aplicar(chave: str, chave_mini: str, sha: str, tamanho: int) -> MaterialImage:
        foto.storage_key, foto.thumb_key = chave, chave_mini
        foto.original_name = nome_para_exibir(nome)
        foto.size_bytes, foto.sha256 = tamanho, sha
        foto.thumb_size_bytes = len(processada.miniatura)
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


def remover(db: Session, disco: ArmazenamentoFotos, workspace_id: int, material_id: int, image_id: int) -> None:
    _material(db, workspace_id, material_id, travar=True)
    foto = _foto(db, workspace_id, material_id, image_id)
    chaves = (foto.storage_key, foto.thumb_key)
    db.delete(foto)
    db.flush()
    _recompactar(db, workspace_id, material_id)
    db.commit()
    disco.apagar(*chaves)  # banco primeiro; se o arquivo ficar, é órfão (limpeza)


def _chave_do_arquivo(db: Session, workspace_id: int, material_id: int, image_id: int, tamanho: str) -> str:
    _material(db, workspace_id, material_id)
    foto = _foto(db, workspace_id, material_id, image_id)
    return foto.thumb_key if tamanho == "thumb" else foto.storage_key


def arquivo(db: Session, disco: ArmazenamentoFotos, workspace_id: int, material_id: int, image_id: int,
            tamanho: str) -> bytes:
    return disco.ler(_chave_do_arquivo(db, workspace_id, material_id, image_id, tamanho))


def link_ou_conteudo(db: Session, disco: ArmazenamentoFotos, workspace_id: int, material_id: int, image_id: int,
                     tamanho: str) -> tuple[str | None, bytes | None]:
    """R2: (link assinado, None). Disco: (None, conteúdo). Sempre depois de conferir o espaço."""
    chave = _chave_do_arquivo(db, workspace_id, material_id, image_id, tamanho)
    link = disco.link(chave)
    if link is not None:
        return link, None
    return None, disco.ler(chave)


# --- limpeza de órfãos (python -m app.cli limpar-fotos-orfas) ------------------------
#
# Só olha as pastas de FOTOS: "{workspace_id}/..." (número). As planilhas da importação
# ("importacoes/...") e qualquer outra pasta de UPLOAD_DIR ficam de fora: não são fotos e não
# têm registro em material_images.

_PASTA_DE_FOTOS = re.compile(r"[0-9]+")


def arquivos_orfaos(raiz: Path, chaves_no_banco: Iterable[str], *, idade_minima_s: float = 3600,
                    agora: float | None = None) -> list[Path]:
    """Arquivos de foto em UPLOAD_DIR sem registro no banco e mais velhos que ``idade_minima_s``.

    A idade mínima protege envios em andamento (temporário ainda sem commit).
    """
    agora = time.time() if agora is None else agora
    conhecidas = set(chaves_no_banco)
    raiz = raiz.resolve()
    orfaos = []
    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir() or pasta.is_symlink() or not _PASTA_DE_FOTOS.fullmatch(pasta.name):
            continue
        for caminho in sorted(pasta.rglob("*")):
            if not caminho.is_file() or caminho.is_symlink():
                continue
            chave = caminho.relative_to(raiz).as_posix()
            if chave in conhecidas:
                continue
            if agora - caminho.stat().st_mtime >= idade_minima_s:
                orfaos.append(caminho)
    return orfaos


def objetos_orfaos(cliente: ClienteR2, chaves_no_banco: Iterable[str], *, idade_minima_s: float = 3600,
                   agora: datetime | None = None) -> list[str]:
    """Chaves de foto no bucket do R2 sem registro no banco e mais velhas que ``idade_minima_s``."""
    agora = agora or datetime.now(UTC)
    conhecidas = set(chaves_no_banco)
    return [o.chave for o in cliente.listar()
            if _CHAVE_FOTO.fullmatch(o.chave) and o.chave not in conhecidas
            and (agora - o.modificado).total_seconds() >= idade_minima_s]
