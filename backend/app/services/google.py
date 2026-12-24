"""Entrar com Google (OpenID Connect, fluxo "authorization code" com PKCE), 10/12/2026.

"Entrar com Google" entra em conta que já existe. No primeiro acesso, a conta Google com o MESMO
e-mail (verificado pelo Google) é ligada à conta (users.google_sub) e a pessoa recebe o aviso
"conta Google ligada". Depois disso, vale o "sub" do Google (mesmo que o e-mail do Google mude).

"Criar conta com Google" (cadastro aberto, 0007): a ida sai da tela Criar conta, depois do aceite
dos termos (versão guardada no pedido). Na volta, sem conta com esse Google nem com esse e-mail, cria
a conta (nome do Google, senha aleatória que ninguém conhece) e o espaço de demonstração
(services/cadastro.py). Com conta, só entra (e liga, como acima). O e-mail já vem verificado pelo
Google: não precisa do link de confirmação.

Segurança do fluxo:
- ``state`` aleatório (32 bytes) no cookie ``agro_google`` (HttpOnly, SameSite=Lax, 10 min) E, como
  sha256, na tabela google_login_requests: a volta só vale no mesmo navegador que saiu (impede
  "login CSRF") e uma vez só;
- ``nonce`` aleatório conferido dentro do id_token (impede reaproveitar um id_token antigo);
- PKCE S256 (code_verifier guardado no servidor): o "code" sozinho não serve para nada;
- o id_token vem DIRETO do Google, pelo servidor, em HTTPS (oauth2.googleapis.com/token). Nesse
  caso o Google e a especificação do OpenID Connect (Core §3.1.3.7) dispensam conferir a
  assinatura: a validação do TLS já garante a origem. Conferimos iss, aud, exp, nonce e
  email_verified;
- sem biblioteca nova: urllib (biblioteca padrão) para a troca do código.

Nenhuma função faz commit. Nenhuma registra e-mail, token, code ou id_token.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import AppSettings
from app.correio import fila
from app.models import GoogleLoginRequest, User
from app.services import autenticacao as auth

AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
TROCAR = "https://oauth2.googleapis.com/token"
EMISSORES = frozenset({"https://accounts.google.com", "accounts.google.com"})
VALIDADE = timedelta(minutes=10)
TEMPO_LIMITE_S = 10
FOLGA_RELOGIO = timedelta(minutes=2)
DESTINO_PADRAO = "/app/visao-geral"
_VOLTA = re.compile(r"^/(?:app|admin)/[A-Za-z0-9/_\-.?=&%+]*$")


class GoogleRecusado(Exception):
    """Código curto que a tela Entrar traduz (/entrar?erro=google_<codigo>)."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo)
        self.codigo = codigo


class ClienteGoogle(Protocol):
    def trocar_codigo(self, *, codigo: str, verificador: str, redirect_uri: str,
                      client_id: str, client_secret: str) -> dict[str, Any]: ...


class ClienteGoogleHttp:
    """Troca o code pelo id_token no endpoint de token do Google (HTTPS, servidor → servidor)."""

    def trocar_codigo(self, *, codigo: str, verificador: str, redirect_uri: str,
                      client_id: str, client_secret: str) -> dict[str, Any]:
        corpo = urllib.parse.urlencode({
            "code": codigo, "code_verifier": verificador, "redirect_uri": redirect_uri,
            "client_id": client_id, "client_secret": client_secret, "grant_type": "authorization_code",
        }).encode("ascii")
        pedido = urllib.request.Request(TROCAR, data=corpo, method="POST",
                                        headers={"Content-Type": "application/x-www-form-urlencoded",
                                                 "Accept": "application/json"})
        try:
            with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE_S) as resposta:  # noqa: S310 (URL fixa https)
                return json.loads(resposta.read(64 * 1024))
        except urllib.error.HTTPError as exc:
            # 400 invalid_grant: code vencido/usado. Não guardamos a resposta (pode ter dados).
            raise GoogleRecusado("pedido_invalido" if exc.code == 400 else "google_indisponivel") from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise GoogleRecusado("google_indisponivel") from None


def _b64url(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode("ascii")


def redirect_uri(settings: AppSettings) -> str:
    return f"{settings.APP_URL_PUBLICA}/api/v1/sessao/google/retorno"


def volta_segura(volta: str | None) -> str:
    if not volta or len(volta) > 300 or "//" in volta or "\\" in volta or not _VOLTA.fullmatch(volta):
        return DESTINO_PADRAO
    return volta


def iniciar(db: Session, settings: AppSettings, *, persistente: bool, volta: str | None,
            agora: datetime, criar_conta: bool = False, termos: str | None = None) -> tuple[str, str]:
    """Devolve (state para o cookie, URL do Google para redirecionar). ``criar_conta`` só com o
    cadastro ligado e a versão dos termos publicada (quem chama confere)."""
    assert settings.GOOGLE_CLIENT_ID is not None
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verificador = secrets.token_urlsafe(48)  # 64 caracteres (PKCE aceita de 43 a 128)
    db.add(GoogleLoginRequest(state_hash=auth.hash_token(state), nonce=nonce, code_verifier=verificador,
                              persistent=persistente, return_to=volta_segura(volta), created_at=agora,
                              expires_at=agora + VALIDADE, create_account=criar_conta,
                              terms_version=termos if criar_conta else None))
    db.flush()
    desafio = _b64url(hashlib.sha256(verificador.encode("ascii")).digest())
    consulta = urllib.parse.urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID, "redirect_uri": redirect_uri(settings),
        "response_type": "code", "scope": "openid email profile", "state": state, "nonce": nonce,
        "code_challenge": desafio, "code_challenge_method": "S256", "prompt": "select_account",
        "access_type": "online",
    })
    return state, f"{AUTORIZAR}?{consulta}"


def ler_id_token(id_token: str) -> dict[str, Any]:
    """Só a parte do meio (payload). A origem já foi garantida pelo TLS (veja o topo)."""
    partes = id_token.split(".")
    if len(partes) != 3:
        raise GoogleRecusado("resposta_invalida")
    try:
        meio = partes[1] + "=" * (-len(partes[1]) % 4)
        dados = json.loads(base64.urlsafe_b64decode(meio.encode("ascii")))
    except (ValueError, UnicodeError):
        raise GoogleRecusado("resposta_invalida") from None
    if not isinstance(dados, dict):
        raise GoogleRecusado("resposta_invalida")
    return dados


def conferir_reivindicacoes(dados: dict[str, Any], *, client_id: str, nonce: str, agora: datetime) -> tuple[str, str]:
    """Confere o id_token e devolve (sub, email)."""
    aud = dados.get("aud")
    publico_ok = aud == client_id or (isinstance(aud, list) and client_id in aud and dados.get("azp") == client_id)
    try:
        expira = datetime.fromtimestamp(int(dados.get("exp", 0)), UTC)
    except (TypeError, ValueError, OverflowError):
        raise GoogleRecusado("resposta_invalida") from None
    if (dados.get("iss") not in EMISSORES or not publico_ok or expira + FOLGA_RELOGIO <= agora
            or not secrets.compare_digest(str(dados.get("nonce", "")), nonce)):
        raise GoogleRecusado("resposta_invalida")
    sub, email = dados.get("sub"), dados.get("email")
    if not isinstance(sub, str) or not sub or not isinstance(email, str) or "@" not in email:
        raise GoogleRecusado("resposta_invalida")
    if dados.get("email_verified") not in (True, "true"):
        raise GoogleRecusado("email_nao_verificado")
    return sub, email


@dataclass(frozen=True)
class EntradaGoogle:
    login: auth.Login
    volta: str
    persistente: bool
    vinculou: bool
    criou: bool = False


def _nome_do_google(dados: dict[str, Any], email: str) -> str:
    nome = dados.get("name")
    if isinstance(nome, str) and len(" ".join(nome.split())) >= 2:
        return " ".join(nome.split())[:120]
    return email.split("@", 1)[0][:120] or "Pessoa"


def concluir(db: Session, settings: AppSettings, cliente: ClienteGoogle, *, state_cookie: str | None,
             state: str | None, codigo: str | None, agora: datetime) -> EntradaGoogle:
    """Volta do Google: confere state, troca o code, acha a conta e abre a sessão."""
    assert settings.GOOGLE_CLIENT_ID is not None and settings.GOOGLE_CLIENT_SECRET is not None
    if not state or not state_cookie or not secrets.compare_digest(state, state_cookie):
        raise GoogleRecusado("pedido_invalido")
    pedido = db.scalar(select(GoogleLoginRequest)
                       .where(GoogleLoginRequest.state_hash == auth.hash_token(state))
                       .with_for_update())
    if pedido is None or pedido.used_at is not None or pedido.expires_at <= agora:
        raise GoogleRecusado("pedido_invalido")
    pedido.used_at = agora
    db.flush()
    if not codigo:
        raise GoogleRecusado("cancelado")

    resposta = cliente.trocar_codigo(codigo=codigo, verificador=pedido.code_verifier,
                                     redirect_uri=redirect_uri(settings), client_id=settings.GOOGLE_CLIENT_ID,
                                     client_secret=settings.GOOGLE_CLIENT_SECRET.get_secret_value())
    id_token = resposta.get("id_token") if isinstance(resposta, dict) else None
    if not isinstance(id_token, str):
        raise GoogleRecusado("resposta_invalida")
    dados = ler_id_token(id_token)
    sub, email = conferir_reivindicacoes(dados, client_id=settings.GOOGLE_CLIENT_ID, nonce=pedido.nonce, agora=agora)

    usuario = db.scalar(select(User).where(User.google_sub == sub).with_for_update())
    vinculou = False
    if usuario is None:
        usuario = db.scalar(select(User).where(func.lower(User.email) == auth.normalizar_email(email))
                            .with_for_update())
        if usuario is None:
            return _criar_conta(db, settings, pedido, dados, sub, email, agora=agora)
        if usuario.google_sub is not None:
            raise GoogleRecusado("outra_conta_google")
        usuario.google_sub = sub
        vinculou = True

    espacos = auth.membros_do_usuario(db, usuario.id)
    if not usuario.is_active or not espacos:
        raise GoogleRecusado("sem_acesso")
    if vinculou:
        fila.enfileirar(db, tipo="google_vinculado", para=usuario.email, user_id=usuario.id, agora=agora,
                        dados={"nome": usuario.name, "quando": agora.isoformat()},
                        chave=f"google_vinculado:{usuario.id}:{auth.hash_token(sub)[:16]}")
    usuario.last_login_at = agora
    atual = espacos[0].id if len(espacos) == 1 else None
    token, _ = auth.criar_sessao(db, usuario.id, persistente=pedido.persistent, workspace_id=atual, agora=agora)
    login = auth.Login(token=token, user_id=usuario.id, espacos=espacos, espaco_atual_id=atual)
    return EntradaGoogle(login=login, volta=volta_segura(pedido.return_to), persistente=pedido.persistent,
                         vinculou=vinculou)


def _criar_conta(db: Session, settings: AppSettings, pedido: GoogleLoginRequest, dados: dict[str, Any], sub: str,
                 email: str, *, agora: datetime) -> EntradaGoogle:
    from app.services import cadastro  # import local: cadastro não depende do Google

    if not pedido.create_account or not settings.cadastro_ativo():
        raise GoogleRecusado("sem_conta")
    if pedido.terms_version is None or pedido.terms_version != settings.TERMOS_VERSAO:
        raise GoogleRecusado("termos_desatualizados")
    usuario, espaco = cadastro.criar_conta_demo(db, nome=_nome_do_google(dados, email), email=email,
                                                password_hash=cadastro.senha_inutilizavel(),
                                                termos=pedido.terms_version, agora=agora, google_sub=sub)
    usuario.last_login_at = agora
    token, _ = auth.criar_sessao(db, usuario.id, persistente=pedido.persistent, workspace_id=espaco.id, agora=agora)
    login = auth.Login(token=token, user_id=usuario.id, espacos=auth.membros_do_usuario(db, usuario.id),
                       espaco_atual_id=espaco.id)
    return EntradaGoogle(login=login, volta=DESTINO_PADRAO, persistente=pedido.persistent, vinculou=False,
                         criou=True)
