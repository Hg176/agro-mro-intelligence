"""Campos de cada dataset da importação e o reconhecimento automático de colunas.

Base: FILE_IMPORT_HEADERS do protótipo (main.py), mais "unidade"/"un"/"unidade de medida"/"unit"
e o próprio nome da tela de cada campo (a planilha modelo usa esses nomes). Nomes de coluna do SAP
(MATNR, MAKTX...) NÃO entram: é pendência aberta da especificação; o usuário liga na tela Colunas.

Reconhecimento (passo Colunas):
- ``alta``: o cabeçalho (sem espaços nas pontas) é exatamente um apelido do campo;
- ``media``: bate depois de tirar acento, caixa e espaços repetidos;
- ``nenhuma``: não achou. Duas colunas candidatas com a mesma confiança também ficam sem
  coluna (o usuário escolhe), para nunca ligar a coluna errada em silêncio.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.importacao.leitor import chave_cabecalho

DATASETS = ("master_data", "movements", "pipeline")


@dataclass(frozen=True)
class Campo:
    id: str
    nome: str
    obrigatorio: bool
    detalhe: str | None
    formato: str
    apelidos: tuple[str, ...]


def _c(id_: str, nome: str, apelidos: tuple[str, ...], *, obrigatorio: bool = False,
       detalhe: str | None = None, formato: str = "Texto") -> Campo:
    return Campo(id_, nome, obrigatorio, detalhe, formato, (nome, id_, *apelidos))


_DATA = "Data: DD/MM/AAAA ou AAAA-MM-DD"
_NUMERO = "Número com vírgula ou ponto decimal (até 4 casas), sem separar milhar com espaço"

CAMPOS: dict[str, tuple[Campo, ...]] = {
    "master_data": (
        _c("code", "Código", ("codigo erp", "código erp", "codigo", "código", "erp_code", "sku"),
           obrigatorio=True, formato="Texto; zeros à esquerda contam (00150 é diferente de 150)"),
        _c("location", "Local", ("local",), obrigatorio=True,
           formato="Texto (ex.: 1001); zeros à esquerda contam"),
        _c("short_description", "Descrição",
           ("descrição produto", "descricao produto", "descrição", "descricao", "description"),
           obrigatorio=True, formato="Texto, até 180 caracteres"),
        _c("unit", "Unidade", ("unidade", "un", "unidade de medida", "unit"),
           formato="Sigla (ex.: UN, PC, KG). Vazio: sem unidade, e ES/PP/EM ficam sem cálculo"),
        _c("registered_on", "Data de cadastro", ("data cadastro",), formato=_DATA),
        _c("initial_stock", "Saldo inicial", ("saldo inicial estoque",), formato=_NUMERO),
        _c("initial_stock_date", "Data inicial do saldo", ("data inicial do saldo", "data saldo inicial"),
           formato=_DATA),
        _c("opening_balance_timing", "Referência do saldo inicial",
           ("referência saldo inicial", "referencia saldo inicial"),
           detalhe="obrigatória quando há saldo inicial",
           formato="antes ou depois (dos movimentos da data inicial)"),
        _c("final_stock", "Saldo final", ("saldo final estoque",), formato=_NUMERO),
        _c("final_stock_date", "Data final do saldo", ("data final do saldo", "data saldo final"),
           formato=_DATA),
        _c("maximum_stock", "Saldo máximo", ("saldo maximo", "saldo máximo"), formato=_NUMERO),
        _c("average_price", "Preço médio", ("preço médio", "preco medio"),
           formato=_NUMERO + "; não pode ser negativo"),
        _c("customer_abc", "Curva ABC do cliente", ("curva abc cliente",),
           formato="Texto curto (ex.: A). Vazio, - ou ND: não declarada"),
        _c("xyz_criticality", "Criticidade (XYZ)", ("criticidade (xyz)", "criticidade", "xyz"),
           formato="X, Y ou Z. Vazio: X (padrão Agro MRO)"),
        _c("purchasability", "Comprabilidade", ("comprabilidade (1,2,3)", "comprabilidade"),
           formato="1, 2 ou 3. Vazio: 3 (padrão Agro MRO)"),
        _c("lead_time_days", "Lead time (dias)", ("lead time",),
           formato="Número inteiro de 1 a 365. Vazio: não informado"),
        _c("lead_time_std_dev", "Variação do prazo (σLT, dias)",
           ("variação do prazo", "variacao do prazo", "variação do prazo (σlt)", "desvio do lead time",
            "desvio padrão do lead time", "σlt", "sigma lt"),
           formato="Número de dias (até 4 casas), zero ou mais. Vazio: 5% do lead time (padrão Agro MRO)"),
        _c("review_period_days", "Revisão (R, dias)", ("revisão", "revisao", "revisão (r)", "período de revisão",
                                                       "periodo de revisao"),
           formato="Número inteiro de 1 a 365. Vazio: 30 dias (padrão Agro MRO)"),
    ),
    "movements": (
        _c("code", "Código", ("codigo", "código", "sku"), obrigatorio=True,
           formato="Texto; zeros à esquerda contam"),
        _c("location", "Local", ("local",), obrigatorio=True, formato="Texto (ex.: 1001)"),
        _c("occurred_on", "Data", ("data", "date"), obrigatorio=True, detalhe="ou Dia, Mês e Ano",
           formato=_DATA),
        _c("occurred_day", "Dia", ("dia", "day"), formato="Número do dia (use com Mês e Ano)"),
        _c("occurred_month", "Mês", ("mês", "mes", "month"), formato="Número do mês (use com Dia e Ano)"),
        _c("occurred_year", "Ano", ("ano", "year"), formato="Ano com 4 algarismos (use com Dia e Mês)"),
        _c("direction", "Entrada ou saída",
           ("tipo movimento", "tipo_movimento", "movement_type", "direção", "direcao", "sentido"),
           obrigatorio=True, formato="Entrada (IN, ENTRADA, E) ou Saída (OUT, SAÍDA, SAIDA, S)"),
        _c("quantity", "Quantidade", ("quantidade", "qtd"), obrigatorio=True,
           formato=_NUMERO + "; maior que zero"),
        _c("external_type", "Código do tipo no ERP", ("tipo externo", "codigo do tipo", "código do tipo"),
           formato="Texto, como veio do ERP (opcional)"),
    ),
    # Pedidos em aberto (D03-A06): compra ainda não entregue. Não entra no saldo.
    "pipeline": (
        _c("code", "Código", ("codigo", "código", "sku", "material"), obrigatorio=True,
           formato="Texto; zeros à esquerda contam"),
        _c("location", "Local", ("local", "centro"), obrigatorio=True, formato="Texto (ex.: 1001)"),
        _c("expected_on", "Entrega prevista",
           ("data prevista", "previsão de entrega", "previsao de entrega", "data de entrega", "entrega",
            "data remessa", "chegada", "expected_on"),
           obrigatorio=True, formato=_DATA),
        _c("quantity", "Quantidade em aberto",
           ("quantidade", "qtd", "quantidade pendente", "qtd pendente", "saldo do pedido"), obrigatorio=True,
           formato=_NUMERO + "; maior que zero"),
        _c("reference", "Número do pedido",
           ("pedido", "nº pedido", "n° pedido", "numero pedido", "número pedido", "numero do pedido",
            "referência", "referencia", "documento", "reference"),
           formato="Texto, até 60 caracteres (opcional)"),
        _c("supplier", "Fornecedor", ("fornecedor", "supplier"), formato="Texto, até 160 caracteres (opcional)"),
        _c("supply_value", "Valor do pedido",
           ("valor", "valor total", "valor do item", "supply_value"),
           formato=_NUMERO + "; valor total em R$ (não o preço unitário); não pode ser negativo (opcional)"),
    ),
}

# Campos de data de movimento que substituem "Data" quando os três vêm juntos.
PARTES_DATA = ("occurred_day", "occurred_month", "occurred_year")


def campos(dataset: str) -> tuple[Campo, ...]:
    return CAMPOS[dataset]


def campo(dataset: str, campo_id: str) -> Campo | None:
    return next((c for c in CAMPOS[dataset] if c.id == campo_id), None)


def _confianca(cabecalho: str, campo_: Campo) -> str:
    texto = cabecalho.strip()
    if texto in campo_.apelidos:
        return "alta"
    chave = chave_cabecalho(texto)
    if any(chave == chave_cabecalho(a) for a in campo_.apelidos):
        return "media"
    return "nenhuma"


def reconhecer(dataset: str, colunas: list[str]) -> dict[str, tuple[str | None, str]]:
    """campo → (coluna, confiança). Cada coluna serve a um campo só."""
    resultado: dict[str, tuple[str | None, str]] = {}
    for campo_ in CAMPOS[dataset]:
        candidatos = [(col, _confianca(col, campo_)) for col in colunas]
        for nivel in ("alta", "media"):
            achados = [col for col, conf in candidatos if conf == nivel]
            if len(achados) == 1:
                resultado[campo_.id] = (achados[0], nivel)
                break
            if len(achados) > 1:
                resultado[campo_.id] = (None, "nenhuma")
                break
        else:
            resultado[campo_.id] = (None, "nenhuma")
    return resultado
