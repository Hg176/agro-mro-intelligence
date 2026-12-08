"""Regras e letras, só leitura (RegrasLetras de frontend/src/api/tipos.ts).

Os cortes são os do motor (app.motor.classifications.DEFAULT_CLASSIFICATION_SETTINGS): o espaço
ainda não tem cortes próprios gravados, então origem = agro_mro e versão = 0. Salvar e restaurar
cortes (PUT/POST) ficam para depois.

Contagens por letra: da mesma leitura em cache da Visão geral (campo "posicoes"), ou seja, das
classes que o motor calculou. ABC = abc_consumption; PQR de saídas = output_grade; item novo =
output_grade N (mesmo critério de item novo do motor). Leitura ainda em cálculo: contagens null.
Nenhuma fórmula aqui: a barra e o exemplo só mostram os cortes.
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any

from app.motor.approved_classifications import VERSION as VERSAO_CLASSIFICACAO
from app.motor.classifications import DEFAULT_CLASSIFICATION_SETTINGS
from app.services.leitura_posicoes import VERSAO as VERSAO_LEITURA

ABAS = ("abc", "pqr_saidas", "pqr_entradas", "xyz", "comprabilidade", "item_novo")
MAX_PQR = Decimal(24)  # fim da barra da PQR (transações por ano), como no design


def _texto(valor: Decimal) -> str:
    """Decimal sem zeros à direita e sem notação científica ("80", "3", "12.5")."""
    normal = valor.normalize()
    return format(normal, "f") if normal == normal.to_integral() else format(normal, "f").rstrip("0")


def cortes_padrao() -> dict[str, Any]:
    """CortesDoEspaco do padrão do motor: ABC em %, PQR em transações por ano, item novo em dias."""
    s = DEFAULT_CLASSIFICATION_SETTINGS
    return {
        "abc_a_percentual": _texto(Decimal(str(s["abc_a"])) * 100),
        "abc_b_percentual": _texto(Decimal(str(s["abc_b"])) * 100),
        "pqr_saidas_q": _texto(Decimal(str(s["pqr_output_q"]))),
        "pqr_saidas_p": _texto(Decimal(str(s["pqr_output_p"]))),
        "pqr_entradas_q": _texto(Decimal(str(s["pqr_entry_q"]))),
        "pqr_entradas_p": _texto(Decimal(str(s["pqr_entry_p"]))),
        "item_novo_dias": int(s["new_item_days"]),
    }


def _fracao(valor: Decimal, maximo: Decimal) -> str:
    return _texto(min(Decimal(1), max(Decimal(0), valor / maximo)).quantize(Decimal("0.0001")))


def _barra(segmentos: list[tuple[str, Decimal, Decimal]], maximo: Decimal) -> list[dict[str, str]]:
    return [{"letra": letra, "inicio": _fracao(ini, maximo), "fim": _fracao(fim, maximo)}
            for letra, ini, fim in segmentos]


def _br(texto: str) -> str:
    return texto.replace(".", ",")


def paineis(c: dict[str, Any], posicoes: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    """PainelRegra de cada aba. Exemplos ilustrativos do design (RegrasLetras.dc.html)."""
    a, b = Decimal(c["abc_a_percentual"]), Decimal(c["abc_b_percentual"])
    q, p = Decimal(c["pqr_saidas_q"]), Decimal(c["pqr_saidas_p"])
    eq, ep = Decimal(c["pqr_entradas_q"]), Decimal(c["pqr_entradas_p"])
    abc = pqr = novo = None
    if posicoes is not None:
        cont_abc = Counter(r["posicao"]["abc"] for r in posicoes)
        cont_pqr = Counter(r["pqr"] for r in posicoes)
        abc = {letra: cont_abc[letra] for letra in ("A", "B", "C", "D", "N")}
        pqr = {letra: cont_pqr[letra] for letra in ("P", "Q", "R", "S", "N")}
        novo = {"N": cont_pqr["N"]}
    doze = Decimal(12)
    classe_saidas = "P (popular)." if doze >= p else "Q (quase popular)." if doze >= q else "R (rara)."
    tres = Decimal(3)
    classe_entradas = "p." if tres >= ep else "q." if tres >= eq else "r."
    return {
        "abc": {
            "exemplo": ("O Rolamento 6205 2RS sai bastante e custa caro. Ordenando todos os itens pelo valor "
                        f"consumido, ele cai dentro dos primeiros {_br(c['abc_a_percentual'])}% do valor "
                        "acumulado: classe A."),
            "contagens": abc,
            "barra": _barra([("A", Decimal(0), a), ("B", a, b), ("C", b, Decimal(100))], Decimal(100)),
        },
        "pqr_saidas": {
            "exemplo": ("A Correia B-52 teve 7 saídas em 7 meses, o que dá 12 por ano. Como "
                        f"{_br(c['pqr_saidas_p'])} é o corte de P, ela é {classe_saidas}"),
            "contagens": pqr,
            "barra": _barra([("R", Decimal(0), q), ("Q", q, p), ("P", p, MAX_PQR)], MAX_PQR),
        },
        "pqr_entradas": {
            "exemplo": ("O Óleo hidráulico 68 recebeu 2 entradas em 8 meses, cerca de 3 por ano: classe "
                        f"{classe_entradas}"),
            "contagens": None,
            "barra": _barra([("r", Decimal(0), eq), ("q", eq, ep), ("p", ep, MAX_PQR)], MAX_PQR),
        },
        "xyz": {"exemplo": "Sem o Bico pulverizador, a pulverização para no meio da safra. Você declara Z (vital).",
                "contagens": None, "barra": None},
        "comprabilidade": {
            "exemplo": ("A Faca da plataforma de corte só vem do fabricante da colhedora e demora a chegar: "
                        "Comprabilidade 3."),
            "contagens": None, "barra": None},
        "item_novo": {
            "exemplo": ("A Junta homocinética foi cadastrada há 37 dias e ainda não teve saída. Fica N até "
                        f"{c['item_novo_dias']} dias ou até a primeira saída válida."),
            "contagens": novo, "barra": None},
    }


def montar(conteudo: dict[str, Any] | None, total_posicoes: int) -> dict[str, Any]:
    """RegrasLetras. conteudo = leitura em cache da Visão geral (None = ainda calculando)."""
    cortes = cortes_padrao()
    posicoes = conteudo["posicoes"] if conteudo is not None else None
    alertas = sum(len(r["sinais"]) for r in posicoes) if posicoes is not None else 0
    return {
        "conclusao": {"tipo": "padrao_agro_mro", "valores": {
            "corte_a_percentual": cortes["abc_a_percentual"],
            "limite_p_saidas_ano": cortes["pqr_saidas_p"],
            "prazo_item_novo_dias": cortes["item_novo_dias"]}},
        "origem": "agro_mro",
        "versao": 0,
        "cortes": cortes,
        "padrao": cortes,
        "posicoes": len(posicoes) if posicoes is not None else total_posicoes,
        "paineis": paineis(cortes, posicoes),
        "versao_classificacoes": VERSAO_CLASSIFICACAO.removeprefix("agro-mro-approved-classification-"),
        "versao_alertas": VERSAO_LEITURA.removeprefix("agro-mro-leitura-posicoes-"),
        "alertas_ativos": alertas,
    }
