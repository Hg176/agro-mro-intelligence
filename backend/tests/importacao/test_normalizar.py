"""Normalização da importação (app.importacao.normalizar e campos). Valores sintéticos."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.importacao import campos as C
from app.importacao.normalizar import (
    _Erro,
    classe_opcional,
    data,
    normalizar,
    normalizar_linha,
    numero,
    texto_exibicao,
    unidade,
)


@pytest.mark.parametrize(("texto", "esperado"), [
    ("1234,56", Decimal("1234.56")), ("1234.56", Decimal("1234.56")), ("1.234,56", Decimal("1234.56")),
    ("1,234.56", Decimal("1234.56")), ("1.234.567,89", Decimal("1234567.89")), ("-45,00", Decimal("-45.00")),
    ("0", Decimal("0")), ("  7 ", Decimal("7")), ("", None), ("0,1", Decimal("0.1")), (",5", Decimal("0.5")),
    ("1,23400", Decimal("1.23400")),
])
def test_numero_aceito(texto: str, esperado: Decimal | None) -> None:
    valor = numero(texto)
    assert valor == esperado
    assert valor is None or isinstance(valor, Decimal)


@pytest.mark.parametrize(("texto", "trecho"), [
    ("12,50,00", "duas vírgulas"), ("12.50.00", "dois pontos"), ("1,2.3,4", "misturados"),
    ("R$ 10", "Não é um número"), ("1e3", "Não é um número"), ("NaN", "Não é um número"),
    ("abc", "Não é um número"), ("-", "Não é um número"), ("1,23456", "4 casas"),
    ("123456789012345", "grande demais"), ("1 234,56", "Não é um número"),
])
def test_numero_recusado(texto: str, trecho: str) -> None:
    with pytest.raises(_Erro) as exc:
        numero(texto)
    assert trecho in exc.value.motivo


@pytest.mark.parametrize(("texto", "esperado"), [
    ("2026-01-31", date(2026, 1, 31)), ("31/01/2026", date(2026, 1, 31)), ("31-01-2026", date(2026, 1, 31)),
    ("46053", date(2026, 1, 31)), ("", None),
])
def test_data_aceita(texto: str, esperado: date | None) -> None:
    assert data(texto) == esperado


@pytest.mark.parametrize("texto", ["31/02/2026", "2026/13/01", "1/2/26", "ontem", "45000,5", "0"])
def test_data_recusada(texto: str) -> None:
    with pytest.raises(_Erro):
        data(texto)


@pytest.mark.parametrize(("texto", "esperado"), [
    ("", None), ("-", None), ("ND", None), ("n/d", None), ("nan", None), ("None", None), ("null", None),
    ("N/A", None), (" a ", "A"),
])
def test_classe_opcional(texto: str, esperado: str | None) -> None:
    assert classe_opcional(texto) == esperado


@pytest.mark.parametrize(("texto", "esperado"), [
    ("", None), ("  ", None), ("UND", "UN"), ("unid", "UN"), ("Unidade", "UN"), ("PC", "PC"), (" kg ", "kg"),
    ("LITRO", "l"),
])
def test_unidade_sem_padrao(texto: str, esperado: str | None) -> None:
    assert unidade(texto) == esperado


def _md(**valores: str) -> dict[str, str]:
    base = {"code": "000123", "location": "1001", "short_description": "Peça genérica"}
    base.update(valores)
    return base


def test_md_minimo_com_padroes_e_sem_unidade() -> None:
    linha = normalizar_linha("master_data", 2, _md())
    assert linha.ok
    v = linha.valores
    assert v["code"] == "000123" and v["location"] == "1001"
    assert v["unit"] is None and v["unit_source"] is None
    assert (v["xyz_criticality"], v["xyz_source"]) == ("X", "agro_mro_default")
    assert (v["purchasability"], v["purchasability_source"]) == (3, "agro_mro_default")
    assert v["lead_time_days"] is None
    assert v["final_stock"] is None and v["average_price"] is None  # ausente não vira zero


def test_md_declarado_fica_com_origem_do_cliente() -> None:
    linha = normalizar_linha("master_data", 2, _md(unit="UND", xyz_criticality="z", purchasability="1",
                                                  lead_time_days="30", customer_abc="nd"))
    assert linha.ok
    v = linha.valores
    assert (v["unit"], v["unit_source"]) == ("UN", "customer")
    assert (v["xyz_criticality"], v["xyz_source"]) == ("Z", "customer")
    assert (v["purchasability"], v["purchasability_source"]) == (1, "customer")
    assert v["lead_time_days"] == 30 and v["customer_abc"] is None


# (valores da linha, campo do erro, trecho do motivo). Inclui os erros do mock do front.
CASOS_ERRO_MD = [
    (_md(average_price="12,50,00"), "average_price", "Número com duas vírgulas. Use 12,50 ou 1250,00."),
    (_md(code=""), "code", "Código vazio"),
    (_md(code="   "), "code", "Código vazio"),
    (_md(average_price="-45,00"), "average_price", "Preço negativo"),
    (_md(location=""), "location", "Local vazio"),
    (_md(short_description=""), "short_description", "Descrição vazia"),
    (_md(xyz_criticality="W"), "xyz_criticality", "X, Y ou Z"),
    (_md(purchasability="4"), "purchasability", "1, 2 ou 3"),
    (_md(lead_time_days="0"), "lead_time_days", "entre 1 e 365"),
    (_md(lead_time_days="366"), "lead_time_days", "entre 1 e 365"),
    (_md(lead_time_days="10,5"), "lead_time_days", "inteiro"),
    (_md(initial_stock="10"), "opening_balance_timing", "antes ou depois"),
    (_md(initial_stock="10", opening_balance_timing="durante"), "opening_balance_timing", "antes ou depois"),
    (_md(initial_stock_date="10/01/2026", final_stock_date="09/01/2026"), "final_stock_date", "antes da data inicial"),
    (_md(final_stock_date="32/01/2026"), "final_stock_date", "Data inválida"),
    (_md(maximum_stock="-1"), "maximum_stock", "negativo"),
    (_md(code="x" * 81), "code", "máximo 80"),
]


@pytest.mark.parametrize(("valores", "campo", "trecho"), CASOS_ERRO_MD)
def test_md_erros(valores: dict[str, str], campo: str, trecho: str) -> None:
    linha = normalizar_linha("master_data", 5, valores)
    assert [e.campo for e in linha.erros] == [campo]
    assert trecho in linha.erros[0].motivo


def test_md_saldo_inicial_com_referencia_e_negativo_final_aceito() -> None:
    linha = normalizar_linha("master_data", 2, _md(initial_stock="10", opening_balance_timing="Antes",
                                                  final_stock="-2"))
    assert linha.ok
    assert linha.valores["opening_balance_timing"] == "before_first_day"
    assert linha.valores["final_stock"] == Decimal("-2")


def test_md_repetido_no_mesmo_local_erro_na_segunda() -> None:
    linhas = normalizar("master_data", [(2, _md()), (3, _md(location="2001")), (7, _md())])
    assert [linha.ok for linha in linhas] == [True, True, False]
    erro = linhas[2].erros[0]
    assert erro.campo == "code"
    assert erro.motivo == "Repetido no mesmo local (já está na linha 2). Apague um dos dois."


def test_zeros_a_esquerda_preservados() -> None:
    a, b = normalizar("master_data", [(2, _md(code="00150")), (3, _md(code="150"))])
    assert a.ok and b.ok
    assert (a.valores["code"], b.valores["code"]) == ("00150", "150")


def _mov(**valores: str) -> dict[str, str]:
    base = {"code": "000123", "location": "1001", "occurred_on": "02/01/2026", "direction": "S", "quantity": "3"}
    base.update(valores)
    return base


@pytest.mark.parametrize(("texto", "esperado"), [
    ("IN", "IN"), ("entrada", "IN"), ("E", "IN"), ("OUT", "OUT"), ("Saída", "OUT"), ("saida", "OUT"), ("s", "OUT"),
])
def test_movimento_direcao_padrao(texto: str, esperado: str) -> None:
    linha = normalizar_linha("movements", 2, _mov(direction=texto))
    assert linha.ok
    assert linha.valores["direction"] == esperado
    assert linha.valores["external_type"] == texto


def test_movimento_dia_mes_ano_e_tipo_externo() -> None:
    linha = normalizar_linha("movements", 2, {"code": "1", "location": "1001", "occurred_day": "5",
                                             "occurred_month": "3", "occurred_year": "2026", "direction": "E",
                                             "quantity": "1,5", "external_type": "101"})
    assert linha.ok
    assert linha.valores["occurred_on"] == date(2026, 3, 5)
    assert linha.valores["quantity"] == Decimal("1.5")
    assert linha.valores["external_type"] == "101"


@pytest.mark.parametrize(("valores", "campo", "trecho"), [
    (_mov(direction="Z61"), "direction", "Tipo Z61 sem mapeamento; use Entrada ou Saída."),
    (_mov(quantity="0"), "quantity", "maior que zero"),
    (_mov(quantity="-2"), "quantity", "maior que zero"),
    (_mov(quantity=""), "quantity", "Quantidade vazia"),
    (_mov(occurred_on=""), "occurred_on", "Data vazia"),
    (_mov(occurred_on="2026-02-30"), "occurred_on", "Data inválida"),
    (_mov(code=""), "code", "Código vazio"),
    (_mov(location=""), "location", "Local vazio"),
])
def test_movimento_erros(valores: dict[str, str], campo: str, trecho: str) -> None:
    linha = normalizar_linha("movements", 9, valores)
    assert [e.campo for e in linha.erros] == [campo]
    assert trecho in linha.erros[0].motivo


def test_movimento_repetido_no_arquivo_nao_e_erro() -> None:
    assert all(linha.ok for linha in normalizar("movements", [(2, _mov()), (3, _mov())]))


def test_texto_exibicao() -> None:
    assert texto_exibicao(date(2026, 1, 2)) == "02/01/2026"
    assert texto_exibicao(Decimal("1234.500")) == "1234,5"
    assert texto_exibicao("000123") == "000123"
    assert texto_exibicao(None) is None


# --- campos e reconhecimento ------------------------------------------------------------------

@pytest.mark.parametrize("dataset", C.DATASETS)
def test_apelidos_nao_se_repetem_entre_campos(dataset: str) -> None:
    from app.importacao.leitor import chave_cabecalho

    vistos: dict[str, str] = {}
    for campo in C.campos(dataset):
        for apelido in campo.apelidos:
            chave = chave_cabecalho(apelido)
            assert vistos.setdefault(chave, campo.id) == campo.id, (apelido, campo.id, vistos[chave])


def test_obrigatorios() -> None:
    assert [c.id for c in C.campos("master_data") if c.obrigatorio] == ["code", "location", "short_description"]
    assert [c.id for c in C.campos("movements") if c.obrigatorio] == [
        "code", "location", "occurred_on", "direction", "quantity"]


def test_sem_nomes_de_coluna_do_sap() -> None:
    todos = {a.casefold() for d in C.DATASETS for c in C.campos(d) for a in c.apelidos}
    assert not todos & {"matnr", "maktx", "werks", "lgort", "verpr", "matkl", "meins"}


def test_reconhecer_alta_media_nenhuma() -> None:
    r = C.reconhecer("master_data", ["Código", "LOCAL", "Descricao  Produto", "Unidade", "MATNR"])
    assert r["code"] == ("Código", "alta")
    assert r["location"] == ("LOCAL", "media")
    assert r["short_description"] == ("Descricao  Produto", "media")
    assert r["unit"] == ("Unidade", "alta")
    assert r["average_price"] == (None, "nenhuma")


def test_reconhecer_ambiguo_fica_sem_coluna() -> None:
    r = C.reconhecer("master_data", ["codigo", "codigo erp"])
    assert r["code"] == (None, "nenhuma")


@pytest.mark.parametrize("campo", ["code", "location"])
@pytest.mark.parametrize("invisivel", ["​", "‮", "⁦", "﻿", "\x07", "­"])
def test_identificador_com_caractere_invisivel_e_erro(campo: str, invisivel: str) -> None:
    """ "0001" + espaço de largura zero viraria outro SKU; a inversão (U+202E) faz um código
    parecer outro na tela. Em código e local isso é erro, nunca limpeza silenciosa."""
    linha = normalizar_linha("master_data", 2, _md(**{campo: f"0001{invisivel}"}))
    assert [e.campo for e in linha.erros] == [campo]
    assert "invisível" in linha.erros[0].motivo


def test_identificador_com_caractere_invisivel_no_movimento_e_erro() -> None:
    linha = normalizar_linha("movements", 2, {"code": "​0001", "location": "1001", "occurred_on": "2026-01-05",
                                              "direction": "OUT", "quantity": "1"})
    assert [e.campo for e in linha.erros] == ["code"]


def test_descricao_perde_caractere_invisivel_e_fica_em_nfc() -> None:
    decomposto = "Peça​ genérica‮"
    linha = normalizar_linha("master_data", 2, _md(short_description=decomposto))
    assert linha.ok
    assert linha.valores["short_description"] == "Peça genérica"


def test_codigo_em_nfc_e_o_mesmo_sku() -> None:
    composto = normalizar_linha("master_data", 2, _md(location="Almoxarifado São José"))
    decomposto = normalizar_linha("master_data", 3, _md(location="Almoxarifado São José"))
    assert composto.valores["location"] == decomposto.valores["location"]
