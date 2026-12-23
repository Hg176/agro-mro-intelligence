"""Visão geral: leitura da população inteira do espaço + cache por versão dos dados.

Formato: tipo VisaoGeral de frontend/src/api/tipos.ts. Regras (D06-A01/A02, prompt da tarefa I):

- RB-LEI-01: classifica e lê a POPULAÇÃO INTEIRA (app.services.leitura_posicoes) antes de qualquer
  recorte. RB-LEI-03: a mesma leitura da ficha.
- Valor do estoque: soma de stock_value (saldo final oficial × preço do MD, R05) das posições com
  valor disponível. Mais de uma data final entre elas: indisponível ("sem total único").
- Abaixo do PP / saldo negativo / acima do máximo / sem giro / parâmetro do cliente: predicados de
  approved_dashboard.signals do protótipo. Não avaliado não conta como normal.
- Item parado 180 dias, histórico insuficiente e preço ausente: indisponíveis (regra pendente).
- Números saem como texto decimal exato (sem arredondar: a tela formata); percentuais como
  amount/percent do protótipo.

Pré-cálculo em segundo plano (opção a, decisão do Hugo 04/12/2026): a confirmação de uma carga
agenda ``pre_calcular`` depois de responder. O GET usa ``ler_ou_agendar``: leitura da versão atual
no cache → devolve; senão responde "calculando" e, se ninguém estiver calculando (o advisory lock
do espaço está livre), agenda o cálculo (assim um processo que caiu no meio não deixa a tela
presa). Espaço sem posição é calculado na hora (é instantâneo).

Fila (CALCULO_NA_FILA=true, produção desde 16/12/2026; app/services/fila_calculo.py): a API não
calcula. A carga chama ``enfileirar_versao_atual`` e o GET usa ``ler_ou_enfileirar``; o serviço
"calculo" (app/calculo/worker.py) chama ``obter`` um espaço por vez. Sem a fila (PC e testes), o
comportamento é o de cima.

Cache (visao_geral_leituras): chave (workspace_id, data_version). A leitura da população roda numa
transação REPEATABLE READ READ ONLY, que também lê o data_version: o que vai para o cache é
exatamente o que aquela versão tinha. Cálculo sob pg_advisory_xact_lock do espaço (dois pedidos
ao mesmo tempo não calculam duas vezes); grava a leitura nova e apaga as de versões anteriores.
"""

from __future__ import annotations

import logging
import statistics
import threading
from collections import Counter, OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Material, MaterialImage, PipelineOrder, PosicaoClasses, VisaoGeralLeitura, Workspace
from app.motor.approved_inventory import VERSION as VERSAO_MOTOR
from app.services import fila_calculo, saude_dados
from app.services.analise_material import MOTIVO_TEXTO, _dec, _disponivel, carregar_populacao, numero
from app.services.imagens_material import para_api
from app.services.importacao import agora, iso_utc
from app.services.leitura_posicoes import CASOS, LeituraPosicao, ler_posicao

LOG = logging.getLogger("agro_mro.visao_geral")
TRAVA_VISAO_GERAL = 7102
VERSAO_CALCULO = f"Motor V3 ({VERSAO_MOTOR})"
REGRAS = "Padrão Agro MRO"
ABC = ("A", "B", "C", "D")
PQR = ("P", "Q", "R", "S")
LIMITE_PRIORIDADES = 6
SINAIS = (  # código da tela, código AM, filtro de Materiais
    ("saldo_negativo", "AM-EST-001", "saldo_negativo"),
    ("reposicao_indicada", "AM-REP-001", "abaixo_pp"),
    ("acima_maximo", "AM-EST-002", None),
    ("sem_giro", "AM-GIR-001", "parados"),
    ("historico_insuficiente", "AM-DAD-001", "sem_calculo"),
    ("preco_ausente", "AM-DAD-002", None),
    ("parametro_cliente", "AM-PAR-001", None),
)
SITUACAO = {"AM-EST-001": "ruptura", "AM-REP-001": "abaixo_pp", "AM-EST-002": "acima_maximo",
            "within_limits": "saudavel", "not_evaluated": "sem_calculo"}
MOTIVOS = {
    **MOTIVO_TEXTO,
    "analysis_unavailable": "faltam as datas do período nos dados mestres",
    "history_shorter_than_lead_time": "o histórico é menor que o prazo de reposição",
    "official_stock_missing": "falta o saldo final nos dados mestres",
    "selected_method_unavailable": "nenhum método calculou o limite",
    "required_field_unavailable": "faltam dados para comparar com os limites",
}
SEM_DADOS = "Nenhum dado importado ainda"
# Formato do conteúdo guardado no cache. Conteúdo de outro formato é recalculado (a 2 trouxe
# "posicoes", a base de Materiais e da busca; a 3 trouxe "resumo" e as classes por posição na
# tabela posicao_classes, que a ficha e a análise leem; a 4 trouxe "saude", da tela Saúde dos dados;
# a 5 trouxe resumo["casos"], as contagens por alerta da tela Casos de controle; a 6 recalcula com
# as regras do produto de 22/12/2026, app/services/regras_produto.py).
FORMATO = 6
# Partes do conteúdo (cada tela lê só as que usa: o conteúdo inteiro passa de 10 MB num espaço
# de 15 mil posições, e ler tudo a cada tela custava segundos na VPS).
PARTES = ("visao", "linhas", "posicoes", "resumo", "saude", "calculado_em")
# Campos da posição guardados no resumo para as sugestões do Planejamento.
CAMPOS_SUGESTAO = ("material_id", "code", "location", "location_name", "short_description", "stock_quantity",
                   "reorder_point")
# Chaves das classes que NÃO vão para posicao_classes: a lista de todos os membros da coorte
# (15 mil ids em cada posição) e o contexto da análise repetido. Nenhuma das duas sai na ficha
# nem na análise (só o cohort_version entra na impressão digital das dependências).
CLASSES_FORA = ("cohort_members", "analysis_context")


# --- números ------------------------------------------------------------------------------------

def amount(valor: Decimal | None) -> str | None:
    """approved_dashboard.amount do protótipo: texto decimal sem zeros à direita."""
    return None if valor is None else numero(valor)


def percent(numerador: Decimal | int, denominador: Decimal | int) -> str | None:
    """approved_dashboard.percent do protótipo (sem arredondar; a tela formata)."""
    return amount(Decimal(numerador) * 100 / Decimal(denominador)) if denominador else None


def fracao(numerador: Decimal | int, denominador: Decimal | int) -> str | None:
    return amount(Decimal(numerador) / Decimal(denominador)) if denominador else None


def _valor(lp: LeituraPosicao, nome: str) -> Decimal | None:
    campo = lp.fields[nome]
    return _dec(campo["value"]) if _disponivel(campo) else None


def _kpi(valores: dict, motivo: str | None) -> dict:
    return {"estado": "indisponivel" if motivo else "disponivel", "motivo": motivo, "valores": valores}


# --- posição ------------------------------------------------------------------------------------

def motivo_texto(codigo: str | None, lp: LeituraPosicao) -> str:
    if lp.master is None:
        return "Sem dados mestres"
    texto = MOTIVOS.get(codigo or "", "faltam dados para calcular a política")
    return texto[0].upper() + texto[1:]


def situacao(lp: LeituraPosicao) -> tuple[str, str | None]:
    codigo = lp.situacao["code"]
    if codigo == "not_evaluated":
        return "sem_calculo", motivo_texto(lp.situacao.get("reason"), lp)
    return SITUACAO[codigo], None


def posicao(lp: LeituraPosicao, capa: dict | None) -> dict[str, Any]:
    """Posicao de tipos.ts. Campos sem fonte no backend (nome do local, grupos, criticidade) = null."""
    m = lp.material
    saldo, pp = _valor(lp, "stock_quantity"), _valor(lp, "reorder_point")
    barra = None
    if saldo is not None and pp is not None and pp > 0:
        barra = amount(min(max(saldo / pp, Decimal(0)), Decimal(1)))
    sit, motivo = situacao(lp)
    return {"material_id": m.id, "code": m.code, "location": m.location, "location_name": m.location,
            "short_description": m.short_description, "unit": m.unit, "group_1": None, "group_2": None,
            "criticality": None, "stock_quantity": amount(saldo), "reorder_point": amount(pp),
            "fracao_barra_saldo_pp": barra, "situacao": sit, "motivo_situacao": motivo,
            "abc": lp.classes.get("abc_consumption"), "abc_estoque": None, "capa": capa}


def registro(lp: LeituraPosicao) -> dict[str, Any]:
    """Posição de Materiais e da busca: a Posicao (sem capa, que muda sem mudar os dados) mais o
    PQR e os sinais, para os filtros. Os sinais são os mesmos da Visão geral (mesma leitura)."""
    return {"posicao": posicao(lp, None), "pqr": lp.classes.get("output_grade"),
            "sinais": [s["code"] for s in lp.sinais if s["active"] is True],
            "avaliados": [s["code"] for s in lp.sinais if s["state"] == "evaluated"]}


def linha_excel(lp: LeituraPosicao) -> dict[str, Any]:
    sit, motivo = situacao(lp)
    eff = lp.sheet["classification_view"]["effective"] if lp.sheet else {}
    return {"material_id": lp.material.id, "code": lp.material.code, "location": lp.material.location,
            "short_description": lp.material.short_description, "unit": lp.material.unit,
            "stock_quantity": amount(_valor(lp, "stock_quantity")), "reorder_point": amount(_valor(lp, "reorder_point")),
            "maximum_stock": amount(_valor(lp, "maximum_stock")), "situacao": sit, "motivo_situacao": motivo,
            "abc": lp.classes.get("abc_consumption"), "pqr": lp.classes.get("output_grade"),
            "xyz": eff.get("xyz"), "comprabilidade": eff.get("purchasability"),
            "stock_value": amount(_valor(lp, "stock_value"))}


# --- montagem -----------------------------------------------------------------------------------

def _periodo_unico(leituras: list[LeituraPosicao]) -> dict | None:
    periodos = {(lp.context.period["start"], lp.context.period["end"]) if lp.context.period else None
                for lp in leituras}
    if len(periodos) != 1 or None in periodos:
        return None
    inicio, fim = periodos.pop()
    return {"inicio": inicio, "fim": fim}


def _faixas(contagens: list[int]) -> dict[int, int]:
    """Faixa 0 para zero; 1 a 4 pelos quartis das células não vazias (só apresentação)."""
    cheias = sorted(c for c in contagens if c > 0)
    if not cheias:
        return {}
    if len(set(cheias)) == 1:
        return {cheias[0]: 4}
    q1, q2, q3 = statistics.quantiles(cheias, n=4, method="inclusive")
    return {c: 1 if c <= q1 else 2 if c <= q2 else 3 if c <= q3 else 4 for c in cheias}


def _matriz(leituras: list[LeituraPosicao]) -> dict:
    cont = Counter((lp.classes.get("output_grade"), lp.classes.get("abc_consumption")) for lp in leituras)
    valores = [cont[(p, a)] for p in PQR for a in ABC]
    faixas = _faixas(valores)
    celulas = [{"linha": p, "coluna": a, "posicoes": cont[(p, a)], "faixa": faixas.get(cont[(p, a)], 0),
                "destaque": p == "P" and a == "A"} for p in PQR for a in ABC]
    fora = sum(1 for lp in leituras
               if lp.classes.get("output_grade") == "N" or lp.classes.get("abc_consumption") == "N")
    return {"celulas": celulas, "fora_da_grade": fora}


def _composicao_posicoes(valores: list[Any], classes: tuple[Any, ...]) -> dict:
    validos = [v for v in valores if v in classes]
    total = len(validos)
    cont = Counter(validos)
    return {"medida": "posicoes", "destaque": None, "classes": [
        {"classe": str(c), "percentual": percent(cont[c], total), "fracao_barra": fracao(cont[c], total),
         "itens": cont[c], "percentual_itens": percent(cont[c], total)} for c in classes]}


def _composicao_abc(leituras: list[LeituraPosicao]) -> dict:
    classes = ("A", "B", "C", "D", "N")
    com_classe = [lp for lp in leituras if lp.classes.get("abc_consumption") in classes]
    total_itens = len(com_classe)
    peso: dict[str, Decimal] = {c: Decimal(0) for c in classes}
    itens = Counter(lp.classes["abc_consumption"] for lp in com_classe)
    for lp in com_classe:
        if lp.classes.get("abc_daily_value") is not None:
            peso[lp.classes["abc_consumption"]] += _dec(lp.classes["abc_daily_value"])
    total_peso = sum(peso.values(), Decimal(0))
    linhas = []
    for c in classes:
        sem_valor = c == "N"
        linhas.append({"classe": c, "percentual": None if sem_valor else percent(peso[c], total_peso),
                       "fracao_barra": None if sem_valor else fracao(peso[c], total_peso), "itens": itens[c],
                       "percentual_itens": percent(itens[c], total_itens)})
    destaque = None
    if itens["A"] and total_peso:
        destaque = {"classe": "A", "percentual_itens": percent(itens["A"], total_itens),
                    "percentual_valor": percent(peso["A"], total_peso)}
    return {"medida": "valor_consumido", "classes": linhas, "destaque": destaque}


def _implantacao(leituras: list[LeituraPosicao]) -> dict:
    com_md = [lp for lp in leituras if lp.master is not None]
    classificadas = [lp for lp in leituras if lp.classes.get("abc_consumption") in ("A", "B", "C", "D", "N")
                     and lp.classes.get("output_grade") in ("P", "Q", "R", "S", "N")]
    etapas = [
        ("dados_mestres", bool(com_md)),
        ("movimentos", any(lp.context.movements or lp.context.exclusions for lp in leituras)),
        ("precos", bool(com_md) and all(lp.master.average_price is not None for lp in com_md)),
        ("nivel_servico", bool(classificadas) and all(
            lp.service is not None and lp.service.get("effective_value") is not None for lp in classificadas)),
        # Conferido na hora da leitura (com_pedidos): a carga de pedidos não muda a versão dos dados.
        ("pedidos_em_aberto", False),
    ]
    return {"concluidas": sum(ok for _, ok in etapas), "total": len(etapas),
            "etapas": [{"id": i, "concluida": ok} for i, ok in etapas]}


def montar(leituras: list[LeituraPosicao], calculado_em: datetime,
           capas: dict[int, dict] | None = None) -> dict[str, Any]:
    capas = capas or {}
    leitura_em = iso_utc(calculado_em)
    periodo = _periodo_unico(leituras)
    vazio = not leituras

    # valor do estoque
    com_valor = [lp for lp in leituras if _valor(lp, "stock_value") is not None]
    datas = {lp.context.period["end"] for lp in com_valor}
    if vazio:
        motivo_valor = SEM_DADOS
    elif not com_valor:
        motivo_valor = "Nenhuma posição com preço e saldo final"
    elif len(datas) > 1:
        motivo_valor = "Datas finais diferentes; sem total único"
    else:
        motivo_valor = None
    total = sum((_valor(lp, "stock_value") for lp in com_valor), Decimal(0))
    valor_estoque = _kpi({"valor": None if motivo_valor else amount(total),
                          "posicoes_com_preco": None if vazio else len(com_valor)}, motivo_valor)

    def ativos(codigo: str) -> list[LeituraPosicao]:
        return [lp for lp in leituras if lp.sinal(codigo)["active"] is True]

    def avaliados(codigo: str) -> int:
        return sum(lp.sinal(codigo)["state"] == "evaluated" for lp in leituras)

    abaixo = ativos("AM-REP-001")
    abaixo_a = sum(lp.classes.get("abc_consumption") == "A" for lp in abaixo)
    motivo_pp = SEM_DADOS if vazio else None if avaliados("AM-REP-001") else "Nenhuma posição com ponto de pedido calculado"
    negativos = ativos("AM-EST-001")
    motivo_neg = SEM_DADOS if vazio else None if avaliados("AM-EST-001") else "Nenhuma posição com saldo final"
    entradas = sum(m.direction == "IN" for lp in leituras for m in lp.context.movements)
    saidas = sum(m.direction == "OUT" for lp in leituras for m in lp.context.movements)
    tem_janela = any(lp.context.period for lp in leituras)
    motivo_mov = SEM_DADOS if vazio else None if tem_janela else "Nenhuma posição com o período nos dados mestres"

    fila = sorted((lp for lp in leituras if lp.gravidade < 5),
                  key=lambda lp: (lp.gravidade, lp.material.code, lp.material.location, lp.material.id))
    sinais = []
    for codigo, am, filtro in SINAIS:
        pendente = am in ("AM-DAD-001", "AM-DAD-002")
        sinais.append({"codigo": codigo, "filtro": filtro,
                       "posicoes": None if pendente or not avaliados(am) else len(ativos(am))})

    return {
        "contexto": {"posicoes": len(leituras), "locais": len({lp.material.location for lp in leituras}),
                     "leitura_em": leitura_em, "periodo": periodo},
        "conclusao": None if vazio else {"tipo": "parado_e_abaixo_pp", "valores": {
            "valor_parado": None, "percentual_valor_parado": None, "itens_parados": None,
            "posicoes_abaixo_pp": None if motivo_pp else len(abaixo),
            "abaixo_pp_classe_a": None if motivo_pp else abaixo_a}},
        "implantacao": _implantacao(leituras),
        "kpis": {
            "valor_estoque": valor_estoque,
            "parado_180_dias": _kpi({"valor": None, "itens": None, "percentual_valor": None},
                                    SEM_DADOS if vazio else "Regra de item parado ainda não definida"),
            "abaixo_pp": _kpi({"posicoes": None if motivo_pp else len(abaixo),
                               "classe_a": None if motivo_pp else abaixo_a}, motivo_pp),
            "saldo_negativo": _kpi({"posicoes": None if motivo_neg else len(negativos)}, motivo_neg),
            "movimento": _kpi({"entradas": None if motivo_mov else entradas,
                               "saidas": None if motivo_mov else saidas, "periodo": periodo}, motivo_mov),
        },
        "prioridades": {"total_fila": len(fila),
                        "itens": [posicao(lp, capas.get(lp.material.id)) for lp in fila[:LIMITE_PRIORIDADES]]},
        "sinais": sinais,
        "matriz_abc_pqr": _matriz(leituras),
        "composicao": {
            "abc": _composicao_abc(leituras),
            "pqr": _composicao_posicoes([lp.classes.get("output_grade") for lp in leituras], ("P", "Q", "R", "S", "N")),
            "xyz": _composicao_posicoes([getattr(lp.master, "xyz_criticality", None) for lp in leituras], ("X", "Y", "Z")),
            "comprabilidade": _composicao_posicoes([getattr(lp.master, "purchasability", None) for lp in leituras],
                                                   (1, 2, 3)),
        },
        "memoria": {"periodo": periodo, "leitura_em": leitura_em, "versao_calculo": VERSAO_CALCULO,
                    "regras": REGRAS},
    }


# --- banco e cache ------------------------------------------------------------------------------

def _capas(db: Session, workspace_id: int, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    fotos = db.scalars(select(MaterialImage).where(MaterialImage.workspace_id == workspace_id,
                                                   MaterialImage.material_id.in_(ids), MaterialImage.position == 1))
    return {f.material_id: {"image_id": f.id, "thumb_url": para_api(f)["thumb_url"]} for f in fotos}


@dataclass(frozen=True)
class _ContextoResumo:
    """O pouco do contexto da análise que a Visão geral usa (período e sentido dos movimentos)."""
    period: dict | None
    movements: tuple
    exclusions: tuple


@dataclass(frozen=True)
class _Movimento:
    direction: str | None


def _enxuta(lp: LeituraPosicao) -> LeituraPosicao:
    """A leitura sem as cópias completas do cálculo (read, sheet e série do contexto).

    Cada ficha completa tem dezenas de KB de cópias; guardar todas até o fim do cálculo
    estourava a memória da API em espaços grandes (15,6 mil posições = uns 1,7 GB, acima do
    limite de 1 GB do contêiner: a tarefa era morta e a tela ficava em "calculando").
    Fica só o que montar/linha_excel/registro leem."""
    eff = lp.sheet["classification_view"]["effective"] if lp.sheet else None
    ctx = lp.context
    lp.context = _ContextoResumo(ctx.period, tuple(_Movimento(getattr(m, "direction", None)) for m in ctx.movements),
                                 (True,) * len(ctx.exclusions))
    lp.read = None
    lp.sheet = {"classification_view": {"effective": eff}} if eff is not None else None
    return lp


def _com_causas(lp: LeituraPosicao) -> LeituraPosicao:
    """As causas da Saúde dos dados leem a leitura completa: são anotadas antes de enxugar."""
    lp.causas = saude_dados.causas(lp)
    return lp


def ler_posicoes(pop) -> list[LeituraPosicao]:
    """Uma leitura enxuta por posição, uma de cada vez: a ficha completa de uma posição
    é solta antes de ler a próxima."""
    return [_enxuta(_com_causas(ler_posicao(pop, m))) for m in pop.materials]


def resumo(posicoes: list[dict[str, Any]]) -> dict[str, Any]:
    """O pouco que Regras e letras, Nível de serviço, Planejamento e Casos de controle usam da
    leitura, contado uma vez no cálculo (antes cada tela relia as 15 mil posições a cada abertura).
    ``casos``: por alerta AM, [posições com o alerta ativo, posições em que ele foi avaliado]."""
    abc = Counter(r["posicao"]["abc"] for r in posicoes if r["posicao"].get("abc") is not None)
    pqr = Counter(r["pqr"] for r in posicoes if r.get("pqr") is not None)
    pqr_abc = Counter(f"{r['pqr']}{r['posicao']['abc']}" for r in posicoes
                      if r.get("pqr") and r["posicao"].get("abc"))
    return {
        "posicoes": len(posicoes),
        "alertas": sum(len(r["sinais"]) for r in posicoes),
        "casos": {am: [sum(am in r["sinais"] for r in posicoes), sum(am in r["avaliados"] for r in posicoes)]
                  for am in CASOS},
        "abc": dict(sorted(abc.items())),
        "pqr": dict(sorted(pqr.items())),
        "pqr_abc": dict(sorted(pqr_abc.items())),
        # Na ordem das posições (SKU, Local), como a lista completa dava.
        "abaixo_pp": [{k: r["posicao"][k] for k in CAMPOS_SUGESTAO} for r in posicoes if "AM-REP-001" in r["sinais"]],
    }


def classes_enxutas(classes: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in classes.items() if k not in CLASSES_FORA}


def calcular(db: Session, workspace_id: int) -> tuple[int, dict[str, Any]]:
    """Lê a população num snapshot só leitura e monta a leitura. Devolve (data_version, conteúdo).
    As classes de cada posição saem em ``conteudo["_classes"]`` (material_id → classes enxutas),
    que ``obter`` grava em posicao_classes e tira do conteúdo antes de guardar."""
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
    versao = db.scalar(select(Workspace.data_version).where(Workspace.id == workspace_id))
    leituras = ler_posicoes(carregar_populacao(db, workspace_id))
    calculado_em = agora()
    fila = sorted((lp for lp in leituras if lp.gravidade < 5),
                  key=lambda lp: (lp.gravidade, lp.material.code, lp.material.location, lp.material.id))
    capas = _capas(db, workspace_id, [lp.material.id for lp in fila[:LIMITE_PRIORIDADES]])
    visao = montar(leituras, calculado_em, capas)
    ordem = sorted(leituras, key=lambda lp: (lp.material.code, lp.material.location))
    linhas = [linha_excel(lp) for lp in ordem]
    posicoes = [registro(lp) for lp in ordem]
    classes = {lp.material.id: classes_enxutas(lp.classes) for lp in leituras}
    return versao, {"formato": FORMATO, "visao": visao, "linhas": linhas, "posicoes": posicoes,
                    "resumo": resumo(posicoes), "saude": saude_dados.montar(ordem),
                    "calculado_em": iso_utc(calculado_em), "_classes": classes}


def obter(novo_db: Callable[[], Session], workspace_id: int, partes: tuple[str, ...] | None = None
          ) -> dict[str, Any]:
    """Conteúdo da leitura da versão atual dos dados ({visao, linhas, posicoes, resumo,
    calculado_em}), do cache ou novo. ``partes``: só essas chaves do cache (None = todas)."""
    with novo_db() as db:
        versao = db.scalar(select(Workspace.data_version).where(Workspace.id == workspace_id))
        guardada = _guardada(db, workspace_id, versao, partes)
        db.rollback()
    if guardada is not None:
        return guardada
    with novo_db() as escrita:
        escrita.execute(text("SELECT pg_advisory_xact_lock(:c, :w)"), {"c": TRAVA_VISAO_GERAL, "w": workspace_id})
        versao = escrita.scalar(select(Workspace.data_version).where(Workspace.id == workspace_id))
        guardada = _guardada(escrita, workspace_id, versao, partes)
        if guardada is not None:
            escrita.rollback()
            return guardada
        with novo_db() as leitura:
            versao_lida, conteudo = calcular(leitura, workspace_id)
            leitura.rollback()
        classes = conteudo.pop("_classes")
        gravar_classes(escrita, workspace_id, versao_lida, classes)
        calculado_em = datetime.fromisoformat(conteudo["calculado_em"].replace("Z", "+00:00"))
        # Atualiza a linha da mesma versão: ela pode estar num formato antigo (FORMATO).
        escrita.execute(insert(VisaoGeralLeitura).values(
            workspace_id=workspace_id, data_version=versao_lida, calculado_em=calculado_em,
            versao_calculo=VERSAO_CALCULO, payload=conteudo,
        ).on_conflict_do_update(index_elements=["workspace_id", "data_version"],
                                set_={"calculado_em": calculado_em, "versao_calculo": VERSAO_CALCULO,
                                      "payload": conteudo}))
        escrita.execute(delete(VisaoGeralLeitura).where(VisaoGeralLeitura.workspace_id == workspace_id,
                                                        VisaoGeralLeitura.data_version < versao_lida))
        _avisar(escrita, workspace_id, versao_lida, conteudo["posicoes"], calculado_em)
        escrita.commit()
    return conteudo


def _avisar(db: Session, workspace_id: int, versao: int, posicoes: list[dict[str, Any]], agora_: datetime) -> None:
    """Avisos do sino das posições que entraram nos alertas (app.services.notificacoes). Num
    savepoint: uma falha aqui nunca derruba a leitura calculada (fica só o log)."""
    from app.services import notificacoes

    try:
        with db.begin_nested():
            notificacoes.registrar_calculo(db, workspace_id, versao, posicoes, agora=agora_)
    except Exception:
        LOG.exception("avisos do sino não gravados", extra={"workspace_id": workspace_id})


def com_pedidos(novo_db: Callable[[], Session], workspace_id: int, visao: dict[str, Any]) -> dict[str, Any]:
    """A leitura com a etapa "Pedidos em aberto" da implantação conferida agora no banco."""
    with novo_db() as db:
        tem = db.scalar(select(PipelineOrder.id).where(PipelineOrder.workspace_id == workspace_id).limit(1)) is not None
        db.rollback()
    implantacao = visao.get("implantacao")
    if not tem or not implantacao:
        return visao
    etapas = [{**e, "concluida": True} if e["id"] == "pedidos_em_aberto" else e for e in implantacao["etapas"]]
    return {**visao, "implantacao": {**implantacao, "etapas": etapas,
                                     "concluidas": sum(1 for e in etapas if e["concluida"])}}


def gravar_classes(db: Session, workspace_id: int, versao: int, classes: dict[int, dict[str, Any]]) -> None:
    """Classes de cada posição da versão calculada (posicao_classes); as de versões anteriores saem."""
    db.execute(delete(PosicaoClasses).where(PosicaoClasses.workspace_id == workspace_id,
                                            PosicaoClasses.data_version <= versao))
    if classes:
        db.execute(insert(PosicaoClasses), [{"workspace_id": workspace_id, "data_version": versao,
                                             "material_id": mid, "classes": c} for mid, c in classes.items()])


class _CachePosicoes:
    """As posições da leitura (Materiais e a busca, que roda a cada letra digitada), já convertidas,
    por (workspace_id, data_version, id da linha, xmin). O xmin muda a cada gravação da linha: a
    leitura recalculada nunca usa a lista velha. Ninguém altera a lista devolvida (só leitura).

    Teto por posições somadas (~2,4 KB por posição em memória; 40 mil ≈ 100 MB): a API tem um
    processo só, com memória limitada. Espaço maior que o teto não entra; os mais antigos saem."""

    def __init__(self, teto_posicoes: int = 40_000) -> None:
        self.teto = teto_posicoes
        self._itens: OrderedDict[tuple[int, int, int, str], list[dict[str, Any]]] = OrderedDict()
        self._trava = threading.Lock()

    def obter(self, chave: tuple[int, int, int, str]) -> list[dict[str, Any]] | None:
        with self._trava:
            item = self._itens.get(chave)
            if item is not None:
                self._itens.move_to_end(chave)
            return item

    def guardar(self, chave: tuple[int, int, int, str], posicoes: list[dict[str, Any]]) -> None:
        if len(posicoes) > self.teto:
            return
        with self._trava:
            for antiga in [k for k in self._itens if k[0] == chave[0]]:
                del self._itens[antiga]  # versões anteriores do mesmo espaço não voltam
            self._itens[chave] = posicoes
            while sum(len(v) for v in self._itens.values()) > self.teto:
                self._itens.popitem(last=False)

    def limpar(self) -> None:
        with self._trava:
            self._itens.clear()


CACHE_POSICOES = _CachePosicoes()


def _guardada(db: Session, workspace_id: int, versao: int | None, partes: tuple[str, ...] | None = None
              ) -> dict[str, Any] | None:
    """Leitura guardada da versão, no formato atual. Com ``partes``, o banco devolve só essas chaves
    do JSON (o resto do conteúdo nem é convertido nem trafega); "posicoes" sai da memória do
    processo quando a linha não mudou desde a última leitura (CACHE_POSICOES)."""
    if versao is None:
        return None
    if partes is not None and "posicoes" in partes:
        return _guardada_com_posicoes(db, workspace_id, versao, partes)
    return _guardada_do_banco(db, workspace_id, versao, partes)


def _guardada_do_banco(db: Session, workspace_id: int, versao: int, partes: tuple[str, ...] | None
                       ) -> dict[str, Any] | None:
    onde = (VisaoGeralLeitura.workspace_id == workspace_id, VisaoGeralLeitura.data_version == versao)
    if partes is None:
        payload = db.scalar(select(VisaoGeralLeitura.payload).where(*onde))
        return payload if payload is not None and payload.get("formato") == FORMATO else None
    desconhecidas = set(partes) - set(PARTES)
    if desconhecidas:
        raise ValueError(f"partes desconhecidas: {sorted(desconhecidas)}")
    colunas = [VisaoGeralLeitura.payload["formato"], *(VisaoGeralLeitura.payload[p] for p in partes)]
    linha = db.execute(select(*colunas).where(*onde)).first()
    if linha is None or linha[0] != FORMATO:
        return None
    return {"formato": FORMATO, **dict(zip(partes, linha[1:], strict=True))}


def _guardada_com_posicoes(db: Session, workspace_id: int, versao: int, partes: tuple[str, ...]
                           ) -> dict[str, Any] | None:
    linha = db.execute(text("SELECT id, xmin::text FROM visao_geral_leituras "
                            "WHERE workspace_id = :w AND data_version = :v"), {"w": workspace_id, "v": versao}).first()
    if linha is None:
        return None
    chave = (workspace_id, versao, linha[0], linha[1])
    outras = tuple(p for p in partes if p != "posicoes")
    posicoes = CACHE_POSICOES.obter(chave)
    if posicoes is None:
        conteudo = _guardada_do_banco(db, workspace_id, versao, (*outras, "posicoes"))
        if conteudo is not None:
            CACHE_POSICOES.guardar(chave, conteudo["posicoes"])
        return conteudo
    conteudo = _guardada_do_banco(db, workspace_id, versao, outras)
    return None if conteudo is None else {**conteudo, "posicoes": posicoes}


# Tempo do cálculo por posição, medido no dev em 04/12/2026 (3.344 posições em 21,5–22,0 s;
# tools/sintetico/medir_importacao.py). Só para a estimativa da mensagem "calculando".
MS_POR_POSICAO = 6.6
SEGUNDOS_POUCOS = 10


def _duracao(posicoes: int) -> str:
    """"pode levar alguns segundos" / "leva cerca de N segundos|minutos", pelo número de posições."""
    segundos = posicoes * MS_POR_POSICAO / 1000
    if segundos < SEGUNDOS_POUCOS:
        return "pode levar alguns segundos"
    arredondado = int(-(-segundos // 5) * 5)  # para cima, de 5 em 5
    if arredondado < 60:
        return f"leva cerca de {arredondado} segundos"
    minutos = int(-(-segundos // 60))
    return f"leva cerca de {minutos} {'minuto' if minutos == 1 else 'minutos'}"


def mensagem_calculando(posicoes: int) -> str:
    """Estimativa pelo número de posições; abaixo de 10 s, "pode levar alguns segundos"."""
    return f"Calculando a sua visão geral, {_duracao(posicoes)}."


MENSAGEM_FALHOU = ("Não conseguimos calcular a sua visão geral agora. Vamos tentar de novo em alguns minutos; "
                   "se continuar assim, fale com o suporte.")


def mensagem_fila(posicoes: int, sit: fila_calculo.Situacao) -> str:
    """Mensagem do "calculando" no modo fila: posição na fila, estimativa ou falha."""
    if sit.estado == "falhou":
        return MENSAGEM_FALHOU
    if sit.estado == "pendente" and sit.a_frente > 0:
        n = sit.a_frente
        return (f"Sua visão geral está na fila do cálculo, com {n} {'cálculo' if n == 1 else 'cálculos'} "
                f"na frente. Depois, {_duracao(posicoes)}.")
    return mensagem_calculando(posicoes)


def segundos_estimados(posicoes: int) -> int:
    """Estimativa do cálculo em segundos (a mesma da mensagem), para a barra de progresso da tela."""
    return max(1, round(posicoes * MS_POR_POSICAO / 1000))


def aviso_calculando(posicoes: int, sit: fila_calculo.Situacao | None, *, agora_: datetime) -> dict[str, Any]:
    """Corpo do 202: a mensagem e, para a barra de progresso, a etapa (fila, calculando ou
    falhou), quantos cálculos estão na frente, a estimativa e quanto já passou do cálculo (só
    números de tempo e contagem: nada de outro espaço). Sem fila (``sit`` None), só calculando."""
    if sit is None:
        etapa, a_frente, decorrido = "calculando", 0, None
        mensagem = mensagem_calculando(posicoes)
    else:
        mensagem = mensagem_fila(posicoes, sit)
        etapa = {"falhou": "falhou", "pendente": "fila" if sit.a_frente > 0 else "calculando"}.get(
            sit.estado or "", "calculando")
        a_frente = sit.a_frente if etapa == "fila" else 0
        decorrido = None
        if etapa == "calculando" and sit.iniciado_em is not None:
            decorrido = max(0, int((agora_ - sit.iniciado_em).total_seconds()))
    return {"estado": "calculando", "message": mensagem, "etapa": etapa, "a_frente": a_frente,
            "estimativa_s": segundos_estimados(posicoes), "decorrido_s": decorrido}


def ler_ou_enfileirar(novo_db: Callable[[], Session], workspace_id: int, partes: tuple[str, ...] | None = None
                      ) -> tuple[dict[str, Any] | None, int, fila_calculo.Situacao]:
    """Modo fila (CALCULO_NA_FILA): (conteúdo, posições, situação do pedido). Sem leitura da
    versão atual, pede o recálculo (idempotente) e diz em que pé está. Espaço vazio: calcula na
    hora (sem posição não há cálculo pesado)."""
    with novo_db() as db:
        versao = db.scalar(select(Workspace.data_version).where(Workspace.id == workspace_id))
        guardada = _guardada(db, workspace_id, versao, partes)
        if guardada is not None:
            db.rollback()
            return guardada, 0, fila_calculo.Situacao("pronto")
        posicoes = db.scalar(select(func.count()).select_from(Material)
                             .where(Material.workspace_id == workspace_id)) or 0
        if not posicoes:
            db.rollback()
            return obter(novo_db, workspace_id, partes), 0, fila_calculo.Situacao(None)
        fila_calculo.enfileirar(db, workspace_id, versao, agora=agora())
        db.commit()
        sit = fila_calculo.situacao(db, workspace_id)
        db.rollback()
    return None, posicoes, sit


def enfileirar_versao_atual(novo_db: Callable[[], Session], workspace_id: int) -> None:
    """Modo fila: pede o recálculo depois de uma carga ou mudança de regra (a resposta não espera)."""
    with novo_db() as db:
        versao = db.scalar(select(Workspace.data_version).where(Workspace.id == workspace_id))
        if versao is None or _guardada(db, workspace_id, versao, ()) is not None:
            db.rollback()
            return
        fila_calculo.enfileirar(db, workspace_id, versao, agora=agora())
        db.commit()


def ler_ou_agendar(novo_db: Callable[[], Session], workspace_id: int, partes: tuple[str, ...] | None = None
                   ) -> tuple[dict[str, Any] | None, bool, int]:
    """(conteúdo, agendar, posições). Conteúdo None = ainda calculando; agendar = ninguém está
    calculando; posições = tamanho do espaço (para a estimativa de tempo)."""
    with novo_db() as db:
        versao = db.scalar(select(Workspace.data_version).where(Workspace.id == workspace_id))
        guardada = _guardada(db, workspace_id, versao, partes)
        if guardada is not None:
            db.rollback()
            return guardada, False, 0
        tem_posicao = db.scalar(select(func.count()).select_from(Material)
                                .where(Material.workspace_id == workspace_id)) or 0
        livre = bool(db.scalar(select(func.pg_try_advisory_xact_lock(TRAVA_VISAO_GERAL, workspace_id))))
        db.rollback()  # solta a trava de teste
    if not tem_posicao:
        return obter(novo_db, workspace_id, partes), False, 0
    return None, livre, tem_posicao


def pre_calcular(novo_db: Callable[[], Session], workspace_id: int) -> None:
    """Tarefa em segundo plano: calcula e guarda a leitura da versão atual. Nunca levanta."""
    try:
        obter(novo_db, workspace_id)
        LOG.info("leitura pré-calculada", extra={"workspace_id": workspace_id, "estado": "pronta"})
    except Exception as exc:  # o GET seguinte agenda de novo
        LOG.error("pré-cálculo da visão geral falhou",
                  extra={"workspace_id": workspace_id, "estado": "falhou", "erro_tipo": type(exc).__name__})
