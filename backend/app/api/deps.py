"""Dependências comuns das rotas: sessão (cookie), espaço atual, permissões e relógio.

O workspace vem SÓ da sessão (D11-A01, decisão do Hugo 01/12/2026). Não existe mais cabeçalho de
workspace em nenhum ambiente, nem atalho de teste aqui.

- ``sessao_atual``: lê o cookie ``agro_sessao``, valida a sessão no banco e renova o last_seen
  (no máximo a cada 5 min). Faltou ou expirou: 401 ``sessao_expirada``. Também guarda o registro de
  acesso (IP, porta, data e hora) por 6 meses (services/registros_acesso.py) e, junto da renovação,
  o dia de uso da tela Uso do painel (services/uso.py; sem IP).
- ``workspace_atual``: exige espaço escolhido na sessão E confere, a cada requisição, que o
  usuário ainda é membro (tirar alguém do espaço vale na hora). Sem espaço (ou não é mais
  membro): 409 ``espaco_nao_escolhido``. Devolve o ``Contexto`` (user, workspace, papel, plano,
  permissões).
- ``exigir(permissao)``: 403 ``sem_permissao`` quando o papel ou o plano não permitem.
- ``equipe_confirmada``: painel da equipe (app/api/admin.py). Quem não é da equipe recebe 404, como se
  a rota não existisse; quem é e não confirmou pelo e-mail nesta sessão, 403 ``confirmar_acesso``.
- ``relogio``: o "agora" das rotas de autenticação (os testes trocam por dependency_overrides).

Cada dependência termina a própria transação (commit da renovação ou rollback): as rotas de
leitura abrem ``SET TRANSACTION READ ONLY``, que só vale antes de qualquer consulta.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.monitoramento import marcar_usuario
from app.core.permissoes import PERMISSOES
from app.db.base import get_db
from app.services import autenticacao as auth
from app.services import demonstracao, registros_acesso, uso

COOKIE_SESSAO = "agro_sessao"


# Conta bloqueada (estorno ou contestação; CONTEXTO §16.1): só a sessão, o plano, a conta, o sino
# (que traz os avisos do plano) e o suporte (é ele que libera) respondem.
ROTAS_DO_BLOQUEADO = ("/api/v1/me", "/api/v1/plano", "/api/v1/conta", "/api/v1/notificacoes",
                      "/api/v1/suporte")


def _livre_no_bloqueio(caminho: str) -> bool:
    """A rota exata ou abaixo dela ("/api/v1/me" não libera um futuro "/api/v1/metas")."""
    return any(caminho == r or caminho.startswith(f"{r}/") for r in ROTAS_DO_BLOQUEADO)


def relogio() -> datetime:
    return auth.agora_utc()


def endereco(request: Request) -> tuple[str, int | None]:
    """(IP, porta de origem) de quem chamou. Atrás do Nginx, os dois vêm do X-Forwarded-For que ele
    escreve; porta 0 é o proxy sem informar."""
    if request.client is None:
        return "desconhecido", None
    return request.client.host, request.client.port or None


def fuso_de(request: Request) -> ZoneInfo:
    return ZoneInfo(request.app.state.settings.APP_DISPLAY_TIMEZONE)


def concluir_login(db: Session, request: Request, token: str, *, agora: datetime) -> None:
    """Sessão recém-aberta (senha, Google ou cadastro): rótulo do aparelho, registro de acesso e dia
    de uso (tela Uso do painel). Quem chama faz o commit."""
    auth.rotular_sessao(db, token, request.headers.get("user-agent"))
    ip, porta = endereco(request)
    registros_acesso.registrar_login(db, token, ip=ip, porta=porta, agora=agora)
    lido = auth.ler_sessao(db, token, agora=agora)
    if lido is not None and not lido[1].is_staff:
        uso.registrar_dia(db, lido[1].id, agora=agora, fuso=fuso_de(request))


@dataclass(frozen=True)
class SessaoAtual:
    sessao_id: int
    user_id: int
    workspace_id: int | None
    nome: str
    email: str
    equipe: bool = False  # users.is_staff: pode abrir o painel /admin
    painel_ate: datetime | None = None  # confirmação por e-mail desta sessão (services/equipe.py)


@dataclass(frozen=True)
class Contexto:
    user_id: int
    workspace_id: int
    papel: str
    plan_state: str
    permissoes: dict[str, bool]
    sessao: SessaoAtual


def sessao_atual(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    agora: Annotated[datetime, Depends(relogio)],
) -> SessaoAtual:
    lido = auth.ler_sessao(db, request.cookies.get(COOKIE_SESSAO), agora=agora)
    if lido is None:
        db.rollback()
        raise HTTPException(
            401, {"code": "sessao_expirada", "message": "Sua sessão terminou. Entre de novo para continuar."}
        )
    sessao, usuario = lido
    request.state.user_id = usuario.id  # linha de acesso (agro_mro.acesso); nada de e-mail ou nome
    marcar_usuario(user_id=usuario.id)  # Sentry: só o número
    renovou = auth.renovar(sessao, agora=agora)
    if renovou and not usuario.is_staff:
        # Dia de uso (tela Uso do painel): vai junto da renovação, no máximo a cada 5 minutos.
        uso.registrar_dia(db, usuario.id, agora=agora, fuso=fuso_de(request))
    ip, porta = endereco(request)
    registrou = registros_acesso.registrar(db, sessao_id=sessao.id, user_id=usuario.id, email=usuario.email, ip=ip,
                                           porta=porta, agora=agora)
    dados = SessaoAtual(sessao.id, usuario.id, sessao.workspace_id, usuario.name, usuario.email,
                        equipe=usuario.is_staff, painel_ate=sessao.staff_until)
    if renovou or registrou:
        db.commit()
    else:
        db.rollback()
    return dados


def workspace_atual(
    request: Request,
    sessao: Annotated[SessaoAtual, Depends(sessao_atual)],
    db: Annotated[Session, Depends(get_db)],
    agora: Annotated[datetime, Depends(relogio)],
) -> Contexto:
    espaco = (auth.espaco_do_membro(db, sessao.user_id, sessao.workspace_id)
              if sessao.workspace_id is not None else None)
    if espaco is not None:
        # Último acesso do espaço (no máximo 1 escrita por hora): zera o prazo da demonstração.
        demonstracao.registrar_acesso(db, espaco.id, agora=agora)
        db.commit()
    else:
        db.rollback()
    if espaco is None:
        raise HTTPException(
            409, {"code": "espaco_nao_escolhido", "message": "Escolha um espaço para continuar."}
        )
    request.state.workspace_id = espaco.id
    marcar_usuario(workspace_id=espaco.id)
    if espaco.plan_state == "bloqueado" and not _livre_no_bloqueio(request.url.path):
        raise HTTPException(
            403, {"code": "conta_bloqueada",
                  "message": "Seu acesso está bloqueado por causa de um estorno no pagamento. Veja em Seu plano."}
        )
    return Contexto(sessao.user_id, espaco.id, espaco.papel, espaco.plan_state, auth.permissoes_do(espaco), sessao)


def exigir(permissao: str) -> Callable[[Contexto], Contexto]:
    if permissao not in PERMISSOES:
        raise ValueError(f"permissão desconhecida: {permissao}")

    def dependencia(contexto: Annotated[Contexto, Depends(workspace_atual)]) -> Contexto:
        if not contexto.permissoes[permissao]:
            raise HTTPException(
                403, {"code": "sem_permissao", "message": "Seu papel ou seu plano não permite esta ação."}
            )
        return contexto

    return dependencia


def da_equipe(sessao: Annotated[SessaoAtual, Depends(sessao_atual)]) -> SessaoAtual:
    """Só a marca de equipe, sem a confirmação: usada para pedir e confirmar o acesso."""
    if not sessao.equipe:
        raise HTTPException(404, {"code": "nao_encontrado", "message": "Página não encontrada."})
    return sessao


def equipe_confirmada(
    sessao: Annotated[SessaoAtual, Depends(da_equipe)],
    agora: Annotated[datetime, Depends(relogio)],
) -> SessaoAtual:
    if sessao.painel_ate is None or sessao.painel_ate <= agora:
        raise HTTPException(
            403, {"code": "confirmar_acesso", "message": "Confirme que é você pelo link enviado ao seu e-mail."}
        )
    return sessao
