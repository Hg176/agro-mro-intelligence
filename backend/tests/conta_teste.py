"""Helpers dos testes da conta: app com recuperação de senha e Google ligados, relógio e Google falso."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import relogio
from app.main import create_app

URL_PUBLICA = "https://app.exemplo.test"
CLIENT_ID = "123-teste.apps.googleusercontent.com"
TERMOS = "teste-2026-12"


def ligar_conta(monkeypatch: pytest.MonkeyPatch, *, email: bool = True, google: bool = True,
                cadastro: bool = False) -> None:
    monkeypatch.setenv("APP_URL_PUBLICA", URL_PUBLICA)
    if cadastro:
        monkeypatch.setenv("CADASTRO_ABERTO", "true")
        monkeypatch.setenv("TERMOS_VERSAO", TERMOS)
    if email:
        monkeypatch.setenv("EMAIL_ATIVO", "true")
    if google:
        monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
        monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "segredo-de-teste")


class Relogio:
    def __init__(self, agora: datetime) -> None:
        self.agora = agora

    def __call__(self) -> datetime:
        return self.agora


@contextmanager
def cliente(app: FastAPI, relogio_fixo: Relogio | None = None) -> Iterator[TestClient]:
    if relogio_fixo is not None:
        app.dependency_overrides[relogio] = relogio_fixo
    with TestClient(app) as c:
        yield c


def app_com_conta(monkeypatch: pytest.MonkeyPatch, **kw: bool) -> FastAPI:
    ligar_conta(monkeypatch, **kw)
    return create_app()


def id_token(dados: dict[str, Any]) -> str:
    """id_token sem assinatura válida (o servidor confia no TLS, não na assinatura)."""
    def parte(obj: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    return f"{parte({'alg': 'RS256', 'typ': 'JWT'})}.{parte(dados)}.assinatura"


class GoogleFalso:
    """Faz o papel do endpoint de token do Google. ``dados`` vira o payload do id_token."""

    def __init__(self) -> None:
        self.dados: dict[str, Any] = {}
        self.chamadas: list[dict[str, Any]] = []
        self.erro: Exception | None = None

    def trocar_codigo(self, **kw: Any) -> dict[str, Any]:
        self.chamadas.append(kw)
        if self.erro is not None:
            raise self.erro
        return {"id_token": id_token(self.dados), "access_token": "x", "token_type": "Bearer"}
