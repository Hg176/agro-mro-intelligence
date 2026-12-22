"""Casos de controle (CasosControle de frontend/src/api/tipos.ts).

O que a tela mostra para cada um dos 8 alertas AM (CONTEXTO §10.2; protótipo do Sander,
control_rules.STANDARD_CASES):

- código, gravidade, nome e descrição: fixos nas regras Agro MRO (app.services.leitura_posicoes.
  CASOS dá a gravidade; nada aqui muda o diagnóstico nem o limite de um alerta);
- a ação para a operação e a observação interna: o espaço pode trocar (control_case_preferences).
  Sem linha = ação padrão Agro MRO e sem observação;
- quantas posições estão com o alerta ativo, da mesma leitura da Visão geral (resumo["casos"]).
  Enquanto a leitura é calculada, as contagens ficam null com o motivo. AM-DAD-001 e AM-DAD-002
  ainda não marcam posição nenhuma (contrato pendente no protótipo): contagem null, nunca zero.

Nenhuma fórmula aqui: só texto e as contagens que o cálculo já fez.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import ControlCasePreference
from app.models.casos_controle import TAMANHO_ACAO, TAMANHO_OBSERVACAO
from app.services.importacao import iso_utc
from app.services.leitura_posicoes import CASOS, PENDENTES_DE_CONTRATO
from app.services.visao_geral import SEM_DADOS, SINAIS

GRAVIDADE = {"critical": "critico", "high": "alto", "medium": "moderado", "low": "baixo", "info": "informativo"}

# código AM → (nome, descrição, ação padrão Agro MRO). Textos do protótipo, com acentos.
TEXTOS: dict[str, tuple[str, str, str]] = {
    "AM-EST-001": ("Saldo negativo", "As saídas superam as entradas registradas.",
                   "Revise o saldo inicial e as movimentações deste item."),
    "AM-REP-001": ("Reposição indicada", "O saldo está abaixo do ponto de pedido calculado.",
                   "Avalie iniciar a reposição e confirme o prazo do fornecedor."),
    "AM-EST-002": ("Estoque acima do limite", "O saldo supera o estoque máximo do cenário selecionado.",
                   "Revise compras abertas e o consumo esperado."),
    "AM-DAD-001": ("Histórico insuficiente", "O motor não conseguiu sustentar o cálculo.",
                   "Complete ou corrija o histórico antes de decidir."),
    "AM-DAD-002": ("Preço ausente", "O valor financeiro do item pode estar incompleto.",
                   "Informe o preço médio ou importe uma entrada valorizada."),
    "AM-COB-001": ("Cobertura elevada", "O saldo cobre mais de um ano do consumo observado.",
                   "Avalie excedente, obsolescência ou redistribuição."),
    "AM-GIR-001": ("Item sem giro", "Não foi identificado giro anual positivo.",
                   "Confirme se o item permanece necessário e ativo."),
    "AM-PAR-001": ("Parâmetro definido por você", "Um valor declarado substitui o cálculo do motor.",
                   "Confirme periodicamente se o parâmetro continua válido."),
}
# código AM → (código do sinal na Visão geral, filtro pronto de Materiais). Cobertura elevada não
# está em "Sinais para agir" e ainda não tem filtro em Materiais.
SINAL_DO_CASO = {am: (codigo, filtro) for codigo, am, filtro in SINAIS}

MOTIVO_CALCULANDO = "As contagens estão sendo calculadas. Atualize a página em alguns instantes."
MOTIVO_PENDENTE = "Regra em definição: por enquanto este alerta não marca nenhuma posição."
MOTIVO_SEM_AVALIADOS = "Nenhuma posição tem os dados que este alerta precisa."


class CasoNaoEncontrado(Exception):
    pass


class TextoInvalido(Exception):
    pass


def _limpo(texto: str | None) -> str | None:
    t = (texto or "").strip()
    return t or None


def _contagem(am: str, resumo: dict[str, Any] | None) -> tuple[int | None, str | None]:
    if am in PENDENTES_DE_CONTRATO:
        return None, MOTIVO_PENDENTE
    if resumo is None:
        return None, MOTIVO_CALCULANDO
    if not resumo["posicoes"]:
        return None, SEM_DADOS
    ativos, avaliados = resumo["casos"][am]
    return (ativos, None) if avaliados else (None, MOTIVO_SEM_AVALIADOS)


def _preferencias(db: Session, ws: int) -> dict[str, ControlCasePreference]:
    linhas = db.scalars(select(ControlCasePreference).where(ControlCasePreference.workspace_id == ws))
    return {p.case_code: p for p in linhas}


def ler(db: Session, ws: int, resumo: dict[str, Any] | None) -> dict[str, Any]:
    prefs = _preferencias(db, ws)
    casos = []
    for am, gravidade in CASOS.items():
        nome, descricao, padrao = TEXTOS[am]
        pref = prefs.get(am)
        sinal, filtro = SINAL_DO_CASO.get(am, (None, None))
        posicoes, motivo = _contagem(am, resumo)
        casos.append({
            "codigo": am, "gravidade": GRAVIDADE[gravidade], "nome": nome, "descricao": descricao,
            "acao_padrao": padrao, "acao": pref.action if pref else padrao,
            "observacao": pref.note if pref else None, "origem": "cliente" if pref else "padrao",
            "alterado_em": iso_utc(pref.updated_at) if pref else None,
            "sinal": sinal, "filtro": filtro, "posicoes": posicoes, "motivo": motivo,
        })
    ativos = [c["posicoes"] for c in casos if c["posicoes"] is not None]
    return {
        "casos": casos,
        "posicoes": resumo["posicoes"] if resumo is not None else None,
        "casos_com_posicoes": sum(1 for n in ativos if n > 0) if resumo is not None else None,
        "personalizados": len(prefs),
    }


def _validar(caso: str, acao: str, observacao: str | None) -> tuple[str, str | None]:
    if caso not in CASOS:
        raise CasoNaoEncontrado(caso)
    a, o = _limpo(acao), _limpo(observacao)
    if a is None:
        raise TextoInvalido("Escreva a ação para sua operação ou volte ao padrão Agro MRO.")
    if len(a) > TAMANHO_ACAO:
        raise TextoInvalido(f"A ação pode ter até {TAMANHO_ACAO} caracteres.")
    if o is not None and len(o) > TAMANHO_OBSERVACAO:
        raise TextoInvalido(f"A observação interna pode ter até {TAMANHO_OBSERVACAO} caracteres.")
    return a, o


def salvar(db: Session, ws: int, user_id: int, caso: str, acao: str, observacao: str | None, *,
           agora: datetime) -> None:
    """Grava a ação e a observação do espaço. Igual ao padrão e sem observação = volta ao padrão
    (não guarda cópia do texto padrão como se fosse do cliente)."""
    a, o = _validar(caso, acao, observacao)
    if a == TEXTOS[caso][2] and o is None:
        restaurar(db, ws, caso)
        return
    db.execute(insert(ControlCasePreference)
               .values(workspace_id=ws, case_code=caso, action=a, note=o, alterado_por=user_id,
                       created_at=agora, updated_at=agora)
               .on_conflict_do_update(constraint="uq_control_case_preferences_workspace_id_case_code",
                                      set_={"action": a, "note": o, "alterado_por": user_id, "updated_at": agora}))


def restaurar(db: Session, ws: int, caso: str) -> None:
    if caso not in CASOS:
        raise CasoNaoEncontrado(caso)
    db.execute(delete(ControlCasePreference).where(ControlCasePreference.workspace_id == ws,
                                                   ControlCasePreference.case_code == caso))
