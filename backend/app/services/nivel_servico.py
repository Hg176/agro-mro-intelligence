"""Nível de serviço do espaço: matriz de 75 casos (MatrizNivelServico de frontend/src/api/tipos.ts).

Regras (CONTEXTO §7; decisões do Hugo em 12/12/2026, pendentes de confirmação por escrito do
Sander):

- Sem linha em service_level_matrices o espaço usa a matriz padrão V3 (origem "v3", versão 0).
- 1ª meta salva: o espaço passa a ter matriz própria com os 75 valores V3 copiados (origem
  "v3_adotada") e só o caso editado muda (origem "cliente"). Nada vira NC de surpresa e a origem de
  cada valor fica registrada (sem fallback silencioso, D-P4-02).
- Remover um caso deixa o caso NC na matriz própria (escolha explícita do usuário).
- "Adotar a V3" volta os 75 casos para os valores V3 (origem "v3_adotada").
- Meta: 0 ou de 50 a menos de 100 (%), até duas casas (domínio do NS, §7.2).
- Toda escrita sobe workspaces.data_version (a Visão geral, a ficha e os casos do Planejamento
  passam a ler a matriz nova) e grava service_level_changes.

O fator z é a Inversa Normal (statistics.NormalDist, a mesma do motor), mostrado com 2 casas. A
"variação do ES" do editor é a razão entre os fatores z (aproximação de apresentação do design:
ES proporcional a z), não um recálculo do motor.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from statistics import NormalDist
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models import PlanningParameter, ServiceLevelChange, ServiceLevelMatrix, ServiceLevelRule, Workspace
from app.motor.approved_service import standard_matrix

ORDEM_PQR = ("P", "Q", "R", "S", "N")
ORDEM_ABC = ("A", "B", "C", "D", "N")
ORDEM_XYZ = ("X", "Y", "Z")
META_VALIDA = re.compile(r"^\d{1,2}(\.\d{1,2})?$")
ERRO_META = "Informe zero ou uma meta de 50% a menos de 100%, com até duas casas."
Z_MAXIMO_BARRA = Decimal(3)


class CasoNaoEncontrado(Exception):
    pass


class MetaInvalida(Exception):
    pass


class VersaoMudou(Exception):
    pass


# --- números ------------------------------------------------------------------------------------

def _texto(valor: Decimal | None) -> str | None:
    if valor is None:
        return None
    t = format(valor, "f")
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    return "0" if t in ("", "-0") else t


def fator_z(nivel: Decimal | None) -> Decimal | None:
    """Inversa Normal do NS, 2 casas. None quando NS = 0 ou NC."""
    if nivel is None or nivel <= 0:
        return None
    return Decimal(repr(NormalDist().inv_cdf(float(nivel)))).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _barra(z: Decimal | None) -> Decimal | None:
    if z is None or z <= 0:
        return None
    return min(Decimal(1), z / Z_MAXIMO_BARRA).quantize(Decimal("0.0001"), ROUND_HALF_UP)


def faixa(nivel: Decimal | None) -> int:
    if nivel is None or nivel == 0:
        return 0
    if nivel < Decimal("0.8"):
        return 1
    if nivel < Decimal("0.95"):
        return 2
    return 3


def meta_em_fracao(meta: str) -> Decimal:
    """'97.5' → Decimal('0.975'). MetaInvalida fora de 0 ou [50, 100) ou com mais de 2 casas."""
    texto = (meta or "").strip()
    if not META_VALIDA.match(texto):
        raise MetaInvalida(ERRO_META)
    v = Decimal(texto)
    if not (v == 0 or Decimal(50) <= v < Decimal(100)):
        raise MetaInvalida(ERRO_META)
    return (v / 100).normalize() if v else Decimal(0)


# --- leitura ------------------------------------------------------------------------------------

def _v3() -> tuple[str, dict[str, Decimal]]:
    ref = standard_matrix()
    return ref["version"], {r["case"]: Decimal(r["service_level"]) for r in ref["rows"]}


def _matriz(db: Session, ws: int, *, travar: bool = False) -> ServiceLevelMatrix | None:
    q = select(ServiceLevelMatrix).where(ServiceLevelMatrix.workspace_id == ws)
    return db.scalar(q.with_for_update() if travar else q)


def _regras(db: Session, ws: int) -> dict[str, ServiceLevelRule]:
    return {r.case_code: r for r in db.scalars(select(ServiceLevelRule).where(ServiceLevelRule.workspace_id == ws))}


def matriz_para_o_motor(db: Session, ws: int) -> tuple[dict[str, str] | None, str | None]:
    """(private_matrix, matrix_version) para resolve_approved_service. (None, None) = V3 padrão."""
    m = _matriz(db, ws)
    if m is None or m.origem != "propria":
        return None, None
    regras = _regras(db, ws)
    return ({c: format(r.service_level, "f") for c, r in regras.items()},
            f"agro-mro-ns-espaco-{ws}-v{m.versao}")


def _caso(codigo: str, pqr: str, abc: str, xyz: str, ref: Decimal, regra: ServiceLevelRule | None,
          propria: bool) -> dict[str, Any]:
    if propria:
        nivel = regra.service_level if regra is not None else None
        origem = regra.origem if regra is not None else None
        versao = regra.versao if regra is not None else None
    else:
        nivel, origem, versao = ref, "v3", None
    z = fator_z(nivel)
    return {"case": codigo, "pqr": pqr, "abc": abc, "xyz": xyz, "service_level": _texto(nivel),
            "fator_z": _texto(z), "faixa": faixa(nivel), "origem": origem, "referencia_v3": _texto(ref),
            "diferente_da_v3": nivel is not None and nivel != ref, "versao": versao,
            "fracao_barra_z": _texto(_barra(z))}


def _casos(db: Session, ws: int) -> tuple[ServiceLevelMatrix | None, list[dict[str, Any]]]:
    m = _matriz(db, ws)
    propria = m is not None and m.origem == "propria"
    regras = _regras(db, ws) if propria else {}
    _, v3 = _v3()
    casos = [_caso(f"{p}{a}{x}", p, a, x, v3[f"{p}{a}{x}"], regras.get(f"{p}{a}{x}"), propria)
             for p in ORDEM_PQR for a in ORDEM_ABC for x in ORDEM_XYZ]
    return m, casos


def _conclusao(propria: bool, casos: list[dict[str, Any]], declarados: int) -> dict[str, Any]:
    if not propria:
        a = [Decimal(c["service_level"]) for c in casos if c["abc"] == "A" and Decimal(c["service_level"]) > 0]
        z = [Decimal(c["service_level"]) for c in casos if c["xyz"] == "Z"]
        return {"tipo": "referencia_v3", "valores": {"meta_classe_a_minima": _texto(min(a)),
                                                     "meta_classe_a_maxima": _texto(max(a)),
                                                     "meta_maxima_z": _texto(max(z))}}
    nc = sum(c["service_level"] is None for c in casos)
    if nc:
        return {"tipo": "matriz_propria_com_nc", "valores": {"casos_declarados": declarados, "casos_nc": nc}}
    return {"tipo": "matriz_propria_completa", "valores": {"casos_declarados": declarados}}


def posicoes_por_linha(posicoes: list[dict[str, Any]] | None) -> dict[str, int]:
    """Posições por PQR de saídas + ABC (chave "PA"), da mesma leitura da Visão geral. Sem leitura: {}."""
    if posicoes is None:
        return {}
    cont = Counter(f"{r['pqr']}{r['posicao']['abc']}" for r in posicoes if r.get("pqr") and r["posicao"].get("abc"))
    return dict(sorted(cont.items()))


def ler(db: Session, ws: int, posicoes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    m, casos = _casos(db, ws)
    propria = m is not None and m.origem == "propria"
    declarados = sum(c["origem"] in ("cliente", "v3_adotada") for c in casos) if propria else 0
    referencia, _ = _v3()
    return {"conclusao": _conclusao(propria, casos, declarados), "origem": "propria" if propria else "v3",
            "versao": m.versao if m is not None else 0, "referencia": m.referencia if m is not None else referencia,
            "casos_declarados": declarados, "casos": casos, "posicoes_por_linha": posicoes_por_linha(posicoes)}


def impacto(db: Session, ws: int, caso: str, meta: str) -> dict[str, Any]:
    _, casos = _casos(db, ws)
    atual = next((c for c in casos if c["case"] == caso), None)
    if atual is None:
        raise CasoNaoEncontrado(caso)
    z_novo = fator_z(meta_em_fracao(meta))
    z_atual = Decimal(atual["fator_z"]) if atual["fator_z"] is not None else None
    variacao = None
    if z_atual is not None and z_atual > 0 and z_novo is not None:
        variacao = ((z_novo / z_atual - 1) * 100).quantize(Decimal(1), ROUND_HALF_UP)
    return {"caso": caso, "fator_z_atual": _texto(z_atual), "fator_z_novo": _texto(z_novo),
            "variacao_percentual": _texto(variacao), "fracao_barra_atual": _texto(_barra(z_atual)),
            "fracao_barra_nova": _texto(_barra(z_novo))}


def _manuais(db: Session, ws: int) -> int:
    return db.scalar(select(func.count()).select_from(PlanningParameter).where(
        PlanningParameter.workspace_id == ws, PlanningParameter.service_level_source == "customer")) or 0


def previa_adocao(db: Session, ws: int) -> dict[str, Any]:
    m, casos = _casos(db, ws)
    propria = m is not None and m.origem == "propria"
    declarados = sum(c["origem"] in ("cliente", "v3_adotada") for c in casos) if propria else 0
    diferentes = sum(c["service_level"] is None or Decimal(c["service_level"]) != Decimal(c["referencia_v3"])
                     for c in casos) if propria else 0
    return {"casos_a_incluir": len(casos) - declarados, "configuracoes_a_substituir": declarados,
            "valores_diferentes": diferentes, "niveis_manuais_preservados": _manuais(db, ws)}


# --- escrita ------------------------------------------------------------------------------------

def _travar(db: Session, ws: int, versao: int) -> ServiceLevelMatrix | None:
    """Trava o espaço (serializa as escritas da matriz) e confere a versão pedida."""
    db.scalar(select(Workspace.id).where(Workspace.id == ws).with_for_update())
    m = _matriz(db, ws, travar=True)
    if (m.versao if m is not None else 0) != versao:
        raise VersaoMudou()
    return m


def _iniciar_propria(db: Session, ws: int, m: ServiceLevelMatrix | None, user_id: int) -> ServiceLevelMatrix:
    """Matriz própria com os 75 valores V3 copiados (origem v3_adotada)."""
    referencia, v3 = _v3()
    if m is None:
        m = ServiceLevelMatrix(workspace_id=ws, origem="propria", versao=0, referencia=referencia)
        db.add(m)
    m.origem = "propria"
    db.execute(delete(ServiceLevelRule).where(ServiceLevelRule.workspace_id == ws))
    for codigo, nivel in v3.items():
        db.add(ServiceLevelRule(workspace_id=ws, case_code=codigo, pqr=codigo[0], abc=codigo[1], xyz=codigo[2],
                                service_level=nivel, origem="v3_adotada", versao=1, alterado_por=user_id))
    db.flush()
    return m


def _fechar(db: Session, ws: int, m: ServiceLevelMatrix, user_id: int, agora: datetime, *, acao: str,
            caso: str | None, antes: Decimal | None, depois: Decimal | None) -> None:
    m.versao += 1
    db.add(ServiceLevelChange(workspace_id=ws, acao=acao, case_code=caso, antes=antes, depois=depois,
                              versao_matriz=m.versao, feito_por=user_id, em=agora))
    # A leitura das posições depende da matriz: nova versão dos dados (Visão geral recalcula).
    db.execute(update(Workspace).where(Workspace.id == ws).values(data_version=Workspace.data_version + 1))
    db.flush()


def _validar_caso(caso: str) -> None:
    if len(caso) != 3 or caso[0] not in ORDEM_PQR or caso[1] not in ORDEM_ABC or caso[2] not in ORDEM_XYZ:
        raise CasoNaoEncontrado(caso)


def salvar(db: Session, ws: int, user_id: int, caso: str, meta: str, versao: int, *, agora: datetime) -> None:
    _validar_caso(caso)
    nivel = meta_em_fracao(meta)
    m = _travar(db, ws, versao)
    if m is None or m.origem != "propria":
        m = _iniciar_propria(db, ws, m, user_id)
    regra = db.scalar(select(ServiceLevelRule).where(ServiceLevelRule.workspace_id == ws,
                                                     ServiceLevelRule.case_code == caso))
    antes = regra.service_level if regra is not None else None
    if regra is None:
        regra = ServiceLevelRule(workspace_id=ws, case_code=caso, pqr=caso[0], abc=caso[1], xyz=caso[2],
                                 service_level=nivel, origem="cliente", versao=1, alterado_por=user_id)
        db.add(regra)
    else:
        regra.service_level, regra.origem, regra.versao, regra.alterado_por = nivel, "cliente", regra.versao + 1, user_id
    _fechar(db, ws, m, user_id, agora, acao="salvar", caso=caso, antes=antes, depois=nivel)


def remover(db: Session, ws: int, user_id: int, caso: str, versao: int, *, agora: datetime) -> None:
    _validar_caso(caso)
    m = _travar(db, ws, versao)
    if m is None or m.origem != "propria":
        m = _iniciar_propria(db, ws, m, user_id)
    regra = db.scalar(select(ServiceLevelRule).where(ServiceLevelRule.workspace_id == ws,
                                                     ServiceLevelRule.case_code == caso))
    antes = regra.service_level if regra is not None else None
    if regra is not None:
        db.delete(regra)
    _fechar(db, ws, m, user_id, agora, acao="remover", caso=caso, antes=antes, depois=None)


def adotar_v3(db: Session, ws: int, user_id: int, versao: int, *, agora: datetime) -> None:
    m = _travar(db, ws, versao)
    m = _iniciar_propria(db, ws, m, user_id)
    _fechar(db, ws, m, user_id, agora, acao="adotar_v3", caso=None, antes=None, depois=None)
