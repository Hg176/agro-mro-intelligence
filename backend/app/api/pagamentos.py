"""POST /api/v1/pagamentos/asaas: webhook do Asaas (sem sessão; ALLOWLIST do teste de login).

- Autenticação: cabeçalho ``asaas-access-token`` igual a ASAAS_WEBHOOK_TOKEN (comparação em tempo
  constante). Errado ou cobrança desligada: 401, sem dizer qual.
- Fora do CSRF (app/api/middlewares.py): quem chama é o servidor do Asaas, não o navegador.
- Idempotente pelo ``id`` do evento (o Asaas entrega "pelo menos uma vez"). Responde 200 só depois
  de gravar (o Asaas só conta 200 como entregue; 15 falhas seguidas pausam a fila).
- Corpo limitado a 256 KB. Nada do corpo vai para o log (tem CPF/CNPJ e e-mail): só o tipo do
  evento e o resultado.
"""

from __future__ import annotations

import hmac
import json
import logging
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import relogio
from app.api.plano import hoje_local
from app.db.base import get_db
from app.services import cobranca

router = APIRouter(tags=["pagamentos"])
log = logging.getLogger("agro_mro.cobranca")
LIMITE_CORPO = 256 * 1024


def _recusar() -> HTTPException:
    return HTTPException(401, {"code": "token_invalido", "message": "Não autorizado."})


async def _corpo(request: Request) -> bytes:
    """Lê o corpo com teto (a rota é síncrona: o banco não roda no laço de eventos)."""
    corpo = b""
    async for parte in request.stream():
        corpo += parte
        if len(corpo) > LIMITE_CORPO:
            raise HTTPException(413, {"code": "corpo_grande", "message": "Evento grande demais."})
    return corpo


@router.post("/pagamentos/asaas")
def webhook_asaas(request: Request, corpo: Annotated[bytes, Depends(_corpo)],
                  db: Annotated[Session, Depends(get_db)], agora: Annotated[datetime, Depends(relogio)]) -> dict:
    s = request.app.state.settings
    esperado = s.ASAAS_WEBHOOK_TOKEN.get_secret_value().strip() if s.ASAAS_WEBHOOK_TOKEN else ""
    recebido = request.headers.get("asaas-access-token", "")
    if not esperado or not s.cobranca_ativa() or not hmac.compare_digest(recebido.encode(), esperado.encode()):
        raise _recusar()
    try:
        dados = json.loads(corpo)
    except ValueError:
        raise HTTPException(400, {"code": "json_invalido", "message": "Corpo inválido."}) from None
    if not isinstance(dados, dict):
        raise HTTPException(400, {"code": "json_invalido", "message": "Corpo inválido."})
    try:
        resultado = cobranca.processar_evento(db, dados, agora=agora, hoje=hoje_local(request, agora))
        db.commit()
    except Exception:
        db.rollback()
        raise  # 500: o Asaas tenta de novo depois (o evento não ficou gravado)
    log.info("cobranca: webhook evento=%s resultado=%s", str(dados.get("event"))[:80], resultado)
    return {"ok": True}
