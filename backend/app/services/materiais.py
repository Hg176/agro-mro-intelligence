"""Materiais (catálogo com métricas) e busca global, sobre a mesma leitura da Visão geral.

D06-A04. Formatos: PaginaMateriais e ResultadoBusca de frontend/src/api/tipos.ts.

- Base: o conteúdo em cache da Visão geral (app.services.visao_geral, campo "posicoes"). Mesma
  leitura da população inteira (RB-LEI-01/03): o filtro "Abaixo do PP" de Materiais bate com o
  número da Visão geral, porque os dois contam o mesmo sinal da mesma leitura.
- RB-LEI-04: enquanto a leitura é calculada, o catálogo continua consultável (código, local,
  descrição e unidade do banco), com as métricas indisponíveis e o motivo. Saldo ausente nunca
  vira zero.
- Filtros prontos: abaixo_pp = AM-REP-001, saldo_negativo = AM-EST-001, parados = AM-GIR-001
  (o mesmo sinal "sem giro" da Visão geral), classe_a = ABC de consumo A, sem_calculo = situação
  sem cálculo. Sinal da Visão geral: o código AM dela; os sinais com regra pendente
  (historico_insuficiente, preco_ausente) não marcam posição nenhuma.
- Nenhuma fórmula aqui: só filtro, contagem, ordem e página.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable, Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Material, MaterialImage
from app.services.imagens_material import para_api
from app.services.visao_geral import SINAIS

LIMITE = 100
LIMITE_BUSCA = 6
FILTROS = ("abaixo_pp", "saldo_negativo", "parados", "classe_a", "sem_calculo")
SINAL_DO_FILTRO = {"abaixo_pp": "AM-REP-001", "saldo_negativo": "AM-EST-001", "parados": "AM-GIR-001"}
SINAL_AM = {codigo: am for codigo, am, _ in SINAIS}
PENDENTES = {"AM-DAD-001", "AM-DAD-002"}
ATALHOS = ("abaixo_pp", "saldo_negativo", "parados")
ABC = ("A", "B", "C", "D", "N")
PQR = ("P", "Q", "R", "S", "N")
MOTIVO_CALCULANDO = "As métricas estão sendo calculadas. Atualize a página em alguns instantes."


def normalizar(texto: str | None) -> str:
    """Minúsculas, sem acento e sem espaço: "0000 1234" acha "00001234"."""
    sem_acento = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn" and not c.isspace()).lower()


def _sem_acento(texto: str | None) -> str:
    sem = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in sem if unicodedata.category(c) != "Mn").lower()


# --- registros (base dos filtros) ---------------------------------------------------------------

def registros_sem_metricas(db: Session, workspace_id: int) -> list[dict[str, Any]]:
    """Catálogo do banco, sem métricas (a leitura ainda não está pronta)."""
    materiais = db.scalars(select(Material).where(Material.workspace_id == workspace_id)
                           .order_by(Material.code, Material.location, Material.id))
    return [{"posicao": {"material_id": m.id, "code": m.code, "location": m.location, "location_name": m.location,
                         "short_description": m.short_description, "unit": m.unit, "group_1": None,
                         "group_2": None, "criticality": None, "stock_quantity": None, "reorder_point": None,
                         "fracao_barra_saldo_pp": None, "situacao": "sem_calculo",
                         "motivo_situacao": "Métricas em cálculo", "abc": None, "abc_estoque": None, "capa": None},
             "pqr": None, "sinais": [], "avaliados": []} for m in materiais]


def _bate_texto(r: dict[str, Any], q: str) -> bool:
    p = r["posicao"]
    return q in normalizar(f"{p['code']}{p['location_name']}{p['short_description'] or ''}")


def _filtro(r: dict[str, Any], filtro: str) -> bool:
    p = r["posicao"]
    if filtro in SINAL_DO_FILTRO:
        return SINAL_DO_FILTRO[filtro] in r["sinais"]
    if filtro == "classe_a":
        return p["abc"] == "A"
    return p["situacao"] == "sem_calculo"


def _contagem(registros: list[dict[str, Any]], filtro: str, com_metricas: bool) -> int | None:
    if not com_metricas:
        return None
    am = SINAL_DO_FILTRO.get(filtro)
    if am and not any(am in r["avaliados"] for r in registros):
        return None  # nenhum avaliado: não dá para dizer que são zero
    return sum(_filtro(r, filtro) for r in registros)


def filtrar(registros: Iterable[dict[str, Any]], *, q: str, filtro: str | None, abc: str | None,
            pqr: str | None, sinal: str | None) -> list[dict[str, Any]]:
    nq = normalizar(q)
    am = SINAL_AM.get(sinal) if sinal else None
    return [r for r in registros
            if (not nq or _bate_texto(r, nq))
            and (filtro is None or _filtro(r, filtro))
            and (abc is None or r["posicao"]["abc"] == abc)
            and (pqr is None or r["pqr"] == pqr)
            and (am is None or (am not in PENDENTES and am in r["sinais"]))]


def _capas(db: Session, workspace_id: int, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    fotos = db.scalars(select(MaterialImage).where(MaterialImage.workspace_id == workspace_id,
                                                   MaterialImage.material_id.in_(ids), MaterialImage.position == 1))
    return {f.material_id: {"image_id": f.id, "thumb_url": para_api(f)["thumb_url"]} for f in fotos}


# --- respostas ----------------------------------------------------------------------------------

def pagina(novo_db: Callable[[], Session], workspace_id: int, conteudo: dict[str, Any] | None, *, q: str,
           filtro: str | None, abc: str | None, pqr: str | None, sinal: str | None,
           numero_pagina: int) -> dict[str, Any]:
    """PaginaMateriais. conteudo None = leitura em cálculo (catálogo sem métricas)."""
    com_metricas = conteudo is not None
    with novo_db() as db:
        registros = conteudo["posicoes"] if com_metricas else registros_sem_metricas(db, workspace_id)
        if com_metricas:
            achados = filtrar(registros, q=q, filtro=filtro, abc=abc, pqr=pqr, sinal=sinal)
        else:  # sem métricas, só a busca por texto vale (os filtros dependem delas)
            achados = filtrar(registros, q=q, filtro=None, abc=None, pqr=None, sinal=None)
        total = len(achados)
        paginas = math.ceil(total / LIMITE)
        inicio = (numero_pagina - 1) * LIMITE
        itens = [dict(r["posicao"]) for r in achados[inicio:inicio + LIMITE]]
        capas = _capas(db, workspace_id, [i["material_id"] for i in itens])
        db.rollback()
    for item in itens:
        item["capa"] = capas.get(item["material_id"])

    if not registros:
        conclusao = {"tipo": "catalogo_vazio", "valores": {}}
    else:
        conclusao = {"tipo": "catalogo_com_posicoes", "valores": {
            "posicoes": len(registros),
            "locais": len({r["posicao"]["location"] for r in registros}),
            "pedem_reposicao": _contagem(registros, "abaixo_pp", com_metricas),
            "sem_giro_180_dias": None,  # regra de item parado 180 dias ainda não definida
        }}
    return {
        "conclusao": conclusao,
        "filtros": [{"id": f, "contagem": _contagem(registros, f, com_metricas)} for f in FILTROS],
        "itens": itens,
        "total": total,
        "total_catalogo": len(registros),
        "pagina": numero_pagina,
        "paginas": paginas,
        "limite": LIMITE,
        "metricas": ({"estado": "disponivel", "motivo": None} if com_metricas
                     else {"estado": "indisponivel", "motivo": MOTIVO_CALCULANDO}),
    }


def linhas_excel(conteudo: dict[str, Any], *, q: str, filtro: str | None, abc: str | None, pqr: str | None,
                 sinal: str | None) -> list[dict[str, Any]]:
    """Linhas do Excel do conjunto filtrado inteiro (todas as páginas), na ordem da tela."""
    ids = {r["posicao"]["material_id"] for r in
           filtrar(conteudo["posicoes"], q=q, filtro=filtro, abc=abc, pqr=pqr, sinal=sinal)}
    return [linha for linha in conteudo["linhas"] if linha["material_id"] in ids]


def _pontos(r: dict[str, Any], termo: str) -> int:
    """Pontuação do BuscaGlobal.dc.html (a mesma do mock): código no começo > código no meio >
    descrição no começo > palavra da descrição > meio da descrição > código em blocos > local."""
    p = r["posicao"]
    nq = _sem_acento(termo)
    digitos = "".join(c for c in termo if c.isdigit())
    so_numero = len(digitos) >= 2 and all(c.isdigit() or c in " .-" for c in termo)
    nd = _sem_acento(p["short_description"])
    if so_numero and digitos in p["code"]:
        return 100 if p["code"].startswith(digitos) else 80
    if nd.startswith(nq):
        return 70
    if f" {nq}" in f" {nd}":
        return 60
    if nq in nd:
        return 40
    if nq in _sem_acento(" ".join(p["code"][i:i + 4] for i in range(0, len(p["code"]), 4))):
        return 30
    if nq in _sem_acento(p["location_name"]):
        return 20
    return 0


def buscar(registros: list[dict[str, Any]], q: str, com_metricas: bool) -> dict[str, Any]:
    """ResultadoBusca: até 6 posições pela pontuação (empate mantém a ordem do catálogo)."""
    termo = q.strip()
    if not termo:
        return {"posicoes": [], "total": 0,
                "atalhos": [{"filtro": f, "posicoes": _contagem(registros, f, com_metricas)} for f in ATALHOS]}
    achados = [(pontos, r) for r in registros if (pontos := _pontos(r, termo)) > 0]
    achados.sort(key=lambda x: -x[0])
    posicoes = []
    for _, r in achados[:LIMITE_BUSCA]:
        p = r["posicao"]
        posicoes.append({"material_id": p["material_id"], "code": p["code"],
                         "short_description": p["short_description"] or p["code"],
                         "location_name": p["location_name"], "situacao": p["situacao"],
                         "classe": p["abc"] or "NC"})
    return {"posicoes": posicoes, "total": len(achados), "atalhos": None}
