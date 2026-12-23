"""Academia: catálogo das aulas, quem pode assistir, link do vídeo e progresso.

- Catálogo: app/data/academia.json (trilhas e aulas, na ordem da tela). Aula sem ``video_id``
  aparece como "em breve". Para publicar uma aula: docs/operacao/academia.md.
- Vídeos: Bunny Stream. O arquivo nunca passa pela VPS. O navegador recebe o endereço do player
  já assinado: SHA256(chave + video_id + expira), com ``expira`` em segundos UNIX
  (bunny.net/docs/stream/token-authentication). A chave fica só na API.
- Sem BUNNY_STREAM_* configurado, TODA aula é "em breve", mesmo com ``video_id``: a tela nunca
  oferece um vídeo que não abre.
- Acesso: só com a assinatura em dia (Hugo, 23/12/2026). Nos outros planos a Academia inteira fica
  bloqueada, com vídeo ou sem, e ``acesso`` diz à tela qual aviso mostrar.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import AppSettings
from app.models import LessonCompletion
from app.services import cobranca
from app.services.importacao import iso_utc

ARQUIVO = Path(__file__).resolve().parents[1] / "data" / "academia.json"
PLAYER = "https://player.mediadelivery.net/embed"
# O player confere o token ao abrir. 2 horas cobrem a aula com folga; link copiado morre logo.
VALIDADE = timedelta(hours=2)
PLANOS_COM_ACADEMIA = frozenset({"ativo"})


class AulaNaoEncontrada(Exception):
    pass


class AcademiaBloqueada(Exception):
    pass


class AulaSemVideo(Exception):
    pass


class Aula(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    slug: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)
    titulo: str = Field(min_length=1, max_length=180)
    resumo: str = Field(min_length=1, max_length=400)
    duracao_s: int | None = Field(ge=1, le=4 * 3600)
    # Id do vídeo no Bunny Stream (GUID). null = aula ainda sem vídeo.
    video_id: str | None = Field(pattern=r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")


class Trilha(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    nome: str = Field(min_length=1, max_length=80)
    aulas: tuple[Aula, ...] = Field(min_length=1)


class Catalogo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    trilhas: tuple[Trilha, ...]

    @model_validator(mode="after")
    def sem_repeticao(self) -> Catalogo:
        slugs = [a.slug for a in self.aulas()]
        videos = [a.video_id for a in self.aulas() if a.video_id]
        if len(set(slugs)) != len(slugs):
            raise ValueError("slug repetido em academia.json")
        if len(set(videos)) != len(videos):
            raise ValueError("video_id repetido em academia.json")
        return self

    def aulas(self) -> list[Aula]:
        return [a for t in self.trilhas for a in t.aulas]


@lru_cache(maxsize=1)
def catalogo() -> Catalogo:
    return Catalogo.model_validate(json.loads(ARQUIVO.read_text(encoding="utf-8")))


def _aula(slug: str) -> Aula:
    for aula in catalogo().aulas():
        if aula.slug == slug:
            return aula
    raise AulaNaoEncontrada(slug)


def _exigir_assinatura(plano: str) -> None:
    if plano not in PLANOS_COM_ACADEMIA:
        raise AcademiaBloqueada(plano)


def _acesso(db: Session, ws: int, plano: str) -> str:
    """liberado, ou o que a pessoa precisa fazer: assinar (demonstração), regularizar (pagamento em
    aberto) ou assinar_de_novo (cancelou e o período pago acabou; mesma regra da tela Seu plano)."""
    if plano in PLANOS_COM_ACADEMIA:
        return "liberado"
    if plano == "demonstracao":
        return "assinar"
    assinatura = cobranca.assinatura_atual(db, ws)
    return "assinar_de_novo" if assinatura is not None and assinatura.status == "cancelada" else "regularizar"


def _publicada(aula: Aula, settings: AppSettings) -> bool:
    return aula.video_id is not None and settings.academia_ativa()


def _para_assistir(settings: AppSettings, plano: str, slug: str) -> Aula:
    """A aula, se a pessoa pode assistir agora. A assinatura vem antes do vídeo."""
    aula = _aula(slug)
    _exigir_assinatura(plano)
    if not _publicada(aula, settings):
        raise AulaSemVideo(slug)
    return aula


def ler(db: Session, settings: AppSettings, ws: int, user_id: int, plano: str) -> dict[str, Any]:
    feitas = dict(db.execute(select(LessonCompletion.lesson_slug, LessonCompletion.completed_at).where(
        LessonCompletion.workspace_id == ws, LessonCompletion.user_id == user_id)).tuples().all())
    acesso = _acesso(db, ws, plano)
    trilhas, disponiveis, numero = [], [], 0
    for trilha in catalogo().trilhas:
        aulas = []
        for aula in trilha.aulas:
            numero += 1
            situacao = ("bloqueada" if acesso != "liberado"
                        else "disponivel" if _publicada(aula, settings) else "em_breve")
            item = {
                "slug": aula.slug, "numero": numero, "titulo": aula.titulo, "resumo": aula.resumo,
                "duracao_s": aula.duracao_s, "situacao": situacao,
                "concluida_em": iso_utc(feitas[aula.slug]) if aula.slug in feitas else None,
            }
            aulas.append(item)
            if situacao == "disponivel":
                disponiveis.append(item)
        trilhas.append({"nome": trilha.nome, "aulas": aulas})
    concluidas = sum(1 for a in disponiveis if a["concluida_em"])
    return {
        "acesso": acesso,
        "trilhas": trilhas,
        "total": numero,
        # Só o que a pessoa pode assistir hoje entra na conta do progresso.
        "disponiveis": len(disponiveis),
        "concluidas": concluidas,
        "percentual": concluidas * 100 // len(disponiveis) if disponiveis else None,
        "proxima": next((a["slug"] for a in disponiveis if not a["concluida_em"]), None),
    }


def link_do_video(settings: AppSettings, plano: str, slug: str, *, agora: datetime) -> dict[str, str]:
    aula = _para_assistir(settings, plano, slug)
    expira = agora + VALIDADE
    segundos = int(expira.timestamp())
    chave = settings.BUNNY_STREAM_CHAVE_TOKEN.get_secret_value().strip()  # type: ignore[union-attr]
    token = hashlib.sha256(f"{chave}{aula.video_id}{segundos}".encode()).hexdigest()
    parametros = urlencode({"token": token, "expires": segundos, "autoplay": "false", "lang": "pt",
                            "rememberPosition": "true"})
    biblioteca = (settings.BUNNY_STREAM_BIBLIOTECA or "").strip()
    return {"url": f"{PLAYER}/{biblioteca}/{aula.video_id}?{parametros}",
            "expira_em": iso_utc(expira)}


def concluir(db: Session, settings: AppSettings, ws: int, user_id: int, plano: str, slug: str, *,
             agora: datetime) -> None:
    """Marca como concluída (de novo = mantém a primeira data)."""
    _para_assistir(settings, plano, slug)
    db.execute(insert(LessonCompletion)
               .values(workspace_id=ws, user_id=user_id, lesson_slug=slug, completed_at=agora)
               .on_conflict_do_nothing(constraint="uq_lesson_completions_workspace_id_user_id_lesson_slug"))


def desfazer(db: Session, ws: int, user_id: int, plano: str, slug: str) -> None:
    _aula(slug)
    _exigir_assinatura(plano)
    db.execute(delete(LessonCompletion).where(LessonCompletion.workspace_id == ws,
                                              LessonCompletion.user_id == user_id,
                                              LessonCompletion.lesson_slug == slug))
