"""Dependências comuns das rotas.

``workspace_atual``: de qual workspace é a requisição. TEMPORÁRIO até existir login
(decisão do Hugo, 30/11/2026): em APP_ENV dev/test o workspace vem do cabeçalho
``X-Workspace-Id``; em prod a rota responde 503 e não lê nada, porque sem autenticação
não há como saber de quem é o dado. Quando o login entrar, só esta função muda: as rotas
já recebem o workspace por ela e filtram tudo por ele.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Header, HTTPException, Request

CABECALHO = "X-Workspace-Id"


def workspace_atual(
    request: Request,
    x_workspace_id: Annotated[str | None, Header(alias=CABECALHO)] = None,
) -> int:
    if request.app.state.settings.APP_ENV == "prod":
        raise HTTPException(
            503,
            {"code": "authentication_unavailable",
             "message": "Esta rota depende do login, que ainda não existe."},
        )
    if x_workspace_id is None or not x_workspace_id.isdigit() or int(x_workspace_id) <= 0:
        raise HTTPException(
            401,
            {"code": "workspace_missing", "message": f"Informe o workspace no cabeçalho {CABECALHO}."},
        )
    return int(x_workspace_id)
