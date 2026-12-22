"""Normalização por dataset: texto da planilha → valor do banco, ou erro de linha. Puro.

Base: _table_import, parse_flexible_date, normalize_opening_balance_timing, optional_import_class,
normalize_unit_symbol, STANDARD_MOVEMENT_TYPES e master_lead_time.parse_lead_time do protótipo,
com as regras do produto:

- números em Decimal, nunca float. Aceita "1234,56", "1234.56", "1.234,56" e "1,234.56" (com os
  dois separadores, o último é o decimal). Duas vírgulas ou dois pontos sem o outro separador é
  erro. Mais de 4 casas decimais é erro (a coluna é NUMERIC(18,4) e o banco arredondaria em
  silêncio);
- datas: serial do Excel, AAAA-MM-DD e DD/MM/AAAA (DD-MM-AAAA também, como o protótipo);
- code e location: texto, strip nas pontas, zeros à esquerda preservados, vazio é erro (sem o
  "GERAL" do protótipo: local é obrigatório);
- todo texto: forma Unicode NFC (o mesmo "ç" sempre com os mesmos bytes). Em code e location,
  caractere invisível, de controle ou de formatação (categorias Cc e Cf, como o espaço de largura
  zero e a inversão de direção) é ERRO: "0001" + espaço invisível viraria outro SKU, e a
  inversão faz um código parecer outro na tela. Nos demais textos esses caracteres são tirados;
- classes: vazio, "-", "ND", "N/D", "nan", "none", "null", "n/a" = não declarado. XYZ só X/Y/Z,
  comprabilidade só 1/2/3. Ausentes: X e 3 com origem agro_mro_default (D-09); presentes: origem
  customer;
- unidade ausente fica None, SEM padrão (decisão do Hugo, 04/12/2026); presente: strip e
  UND/UNID/UNIDADE(S) → UN, LITRO(S) → l (normalize_unit_symbol), origem customer;
- saldo inicial informado sem a referência antes/depois é erro (D-05); data final anterior à
  inicial é erro; LT inteiro de 1 a 365 ou vazio (zero é erro);
- movimento: quantidade > 0; direção pelos códigos padrão; outro código é erro;
- pedido em aberto: data de entrega e quantidade > 0 obrigatórias; número do pedido (até 60),
  fornecedor (até 160) e valor total (>= 0) opcionais.

Todo motivo é uma frase curta do que fazer, sem código técnico.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from app.importacao.campos import PARTES_DATA

ORIGEM_CLIENTE = "customer"
ORIGEM_PADRAO = "agro_mro_default"

NAO_DECLARADO = {"", "-", "nd", "n/d", "nan", "none", "null", "n/a"}
TIPOS_PADRAO = {"IN": "IN", "ENTRADA": "IN", "E": "IN",
                "OUT": "OUT", "SAIDA": "OUT", "SAÍDA": "OUT", "S": "OUT"}
UNIDADES_SINONIMAS = {"UND": "UN", "UNID": "UN", "UNIDADE": "UN", "UNIDADES": "UN", "LITRO": "l", "LITROS": "l"}
REFERENCIA_SALDO = {"antes": "before_first_day", "before": "before_first_day", "before_first_day": "before_first_day",
                    "depois": "after_first_day", "after": "after_first_day", "after_first_day": "after_first_day"}

CASAS_DECIMAIS = 4
DIGITOS_INTEIROS = 14  # NUMERIC(18,4)
_SO_DIGITOS_E_SEPARADORES = re.compile(r"[0-9.,]+")
_INTEIRO = re.compile(r"[0-9]+")
_DECIMAL_LIMPO = re.compile(r"[0-9]*\.?[0-9]+|[0-9]+\.")

LIMITES_TEXTO = {"code": 80, "location": 80, "short_description": 180, "unit": 20, "customer_abc": 10,
                 "external_type": 60, "reference": 60, "supplier": 160}


@dataclass(frozen=True)
class ErroDeLinha:
    campo: str
    valor: str | None
    motivo: str


class _Erro(Exception):
    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


# --- valores ------------------------------------------------------------------------------------

def numero(texto: str) -> Decimal | None:
    """Texto → Decimal (None se vazio). Levanta _Erro com o que fazer."""
    bruto = (texto or "").strip()
    if not bruto:
        return None
    sinal = ""
    if bruto[0] in "+-":
        sinal, bruto = ("-" if bruto[0] == "-" else ""), bruto[1:].strip()
    if not bruto or not _SO_DIGITOS_E_SEPARADORES.fullmatch(bruto) or not any(c.isdigit() for c in bruto):
        raise _Erro("Não é um número. Use só algarismos, como 12,50.")
    virgulas, pontos = bruto.count(","), bruto.count(".")
    if virgulas and pontos:
        decimal_sep = "," if bruto.rfind(",") > bruto.rfind(".") else "."
        milhar_sep = "." if decimal_sep == "," else ","
        if bruto.count(decimal_sep) > 1 or bruto.rfind(milhar_sep) > bruto.find(decimal_sep):
            raise _Erro("Número com separadores misturados. Use 1234,56 ou 1.234,56.")
        limpo = bruto.replace(milhar_sep, "").replace(decimal_sep, ".")
    elif virgulas > 1:
        raise _Erro("Número com duas vírgulas. Use 12,50 ou 1250,00.")
    elif pontos > 1:
        raise _Erro("Número com dois pontos. Use 12,50 ou 1250,00.")
    else:
        limpo = bruto.replace(",", ".")
    if not _DECIMAL_LIMPO.fullmatch(limpo):
        raise _Erro("Não é um número. Use só algarismos, como 12,50.")
    try:
        valor = Decimal(sinal + limpo)
    except InvalidOperation:  # pragma: no cover - o regex já garante o formato
        raise _Erro("Não é um número. Use só algarismos, como 12,50.") from None
    expoente = valor.normalize().as_tuple().exponent  # "1,2300" tem 2 casas de verdade
    if isinstance(expoente, int) and -expoente > CASAS_DECIMAIS:
        raise _Erro(f"Número com mais de {CASAS_DECIMAIS} casas decimais. Arredonde no ERP e envie de novo.")
    if abs(valor) >= Decimal(10) ** DIGITOS_INTEIROS:
        raise _Erro("Número grande demais. Confira o valor no ERP.")
    return valor


def data(texto: str) -> date | None:
    bruto = (texto or "").strip()
    if not bruto:
        return None
    try:
        serial = Decimal(bruto.replace(",", "."))
    except InvalidOperation:
        serial = None
    if serial is not None and serial.is_finite():
        if serial == serial.to_integral_value() and 1 <= serial <= 2_958_465:
            # Base 1899-12-30 do Excel (já compensa o 29/02/1900 que não existiu).
            return date(1899, 12, 30) + timedelta(days=int(serial))
        raise _Erro("Data inválida. Use DD/MM/AAAA.")
    partes = bruto.replace("/", "-").split("-")
    try:
        if len(partes) != 3 or not all(p.strip().isdigit() for p in partes):
            raise ValueError
        if len(partes[0].strip()) == 4:
            ano, mes, dia = (int(p) for p in partes)
        elif len(partes[2].strip()) == 4:
            dia, mes, ano = (int(p) for p in partes)
        else:
            raise ValueError
        return date(ano, mes, dia)
    except ValueError:
        raise _Erro("Data inválida. Use DD/MM/AAAA.") from None


# Campos que identificam a posição: caractere invisível é erro (nos outros, é tirado).
CAMPOS_IDENTIFICADORES = ("code", "location")


def _invisivel(c: str) -> bool:
    return unicodedata.category(c) in ("Cc", "Cf")


def _texto(campo: str, texto: str, obrigatorio_msg: str | None = None) -> str | None:
    valor = unicodedata.normalize("NFC", texto or "")
    if any(_invisivel(c) for c in valor):
        if campo in CAMPOS_IDENTIFICADORES:
            raise _Erro("Tem caractere invisível ou de controle. Apague a célula e digite o valor de novo.")
        valor = "".join(c for c in valor if not _invisivel(c))
    valor = valor.strip()
    if not valor:
        if obrigatorio_msg:
            raise _Erro(obrigatorio_msg)
        return None
    limite = LIMITES_TEXTO.get(campo)
    if limite and len(valor) > limite:
        raise _Erro(f"Texto longo demais (máximo {limite} caracteres). Encurte e envie de novo.")
    return valor


def classe_opcional(texto: str | None) -> str | None:
    limpo = (texto or "").strip()
    return None if limpo.casefold() in NAO_DECLARADO else limpo.upper()


def unidade(texto: str) -> str | None:
    valor = _texto("unit", texto)
    if valor is None:
        return None
    return UNIDADES_SINONIMAS.get(valor.upper(), valor)


def lead_time(texto: str) -> int | None:
    bruto = (texto or "").strip()
    if not bruto:
        return None
    if not _INTEIRO.fullmatch(bruto):
        raise _Erro("Lead time deve ser um número inteiro de dias, de 1 a 365. Vazio: não informado.")
    valor = int(bruto)
    if not 1 <= valor <= 365:
        raise _Erro("Lead time deve ficar entre 1 e 365 dias. Zero não vale como vazio: apague a célula.")
    return valor


def revisao(texto: str) -> int | None:
    bruto = (texto or "").strip()
    if not bruto:
        return None
    if not _INTEIRO.fullmatch(bruto) or not 1 <= int(bruto) <= 365:
        raise _Erro("Revisão (R) deve ser um número inteiro de dias, de 1 a 365. Vazio: 30 dias (padrão).")
    return int(bruto)


def referencia_saldo(texto: str) -> str | None:
    bruto = (texto or "").strip().casefold()
    if not bruto:
        return None
    if bruto not in REFERENCIA_SALDO:
        raise _Erro("Use antes ou depois (dos movimentos da data inicial).")
    return REFERENCIA_SALDO[bruto]


def direcao(texto: str) -> str:
    bruto = (texto or "").strip()
    if not bruto:
        raise _Erro("Tipo de movimento vazio. Use Entrada ou Saída.")
    achado = TIPOS_PADRAO.get(bruto.upper())
    if achado is None:
        raise _Erro(f"Tipo {bruto} sem mapeamento; use Entrada ou Saída.")
    return achado


# --- linhas -------------------------------------------------------------------------------------

@dataclass
class LinhaNormalizada:
    numero: int
    valores: dict[str, Any] = field(default_factory=dict)
    erros: list[ErroDeLinha] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.erros


def _tentar(linha: LinhaNormalizada, bruto: dict[str, str], campo: str, funcao, *args) -> Any:
    try:
        return funcao(*args)
    except _Erro as exc:
        valor = (bruto.get(campo) or "").strip()
        linha.erros.append(ErroDeLinha(campo, valor or None, exc.motivo))
        return None


def _md(linha: LinhaNormalizada, b: dict[str, str]) -> None:
    v = linha.valores
    v["code"] = _tentar(linha, b, "code", _texto, "code", b.get("code", ""),
                        "Código vazio. Toda posição precisa de um código.")
    v["location"] = _tentar(linha, b, "location", _texto, "location", b.get("location", ""),
                            "Local vazio. Informe onde o material fica.")
    v["short_description"] = _tentar(linha, b, "short_description", _texto, "short_description",
                                     b.get("short_description", ""), "Descrição vazia. Informe o nome do material.")
    v["unit"] = _tentar(linha, b, "unit", unidade, b.get("unit", ""))
    v["unit_source"] = ORIGEM_CLIENTE if v["unit"] is not None else None
    v["registered_on"] = _tentar(linha, b, "registered_on", data, b.get("registered_on", ""))
    v["initial_stock"] = _tentar(linha, b, "initial_stock", numero, b.get("initial_stock", ""))
    v["initial_stock_date"] = _tentar(linha, b, "initial_stock_date", data, b.get("initial_stock_date", ""))
    v["opening_balance_timing"] = _tentar(linha, b, "opening_balance_timing", referencia_saldo,
                                          b.get("opening_balance_timing", ""))
    v["final_stock"] = _tentar(linha, b, "final_stock", numero, b.get("final_stock", ""))
    v["final_stock_date"] = _tentar(linha, b, "final_stock_date", data, b.get("final_stock_date", ""))
    v["maximum_stock"] = _tentar(linha, b, "maximum_stock", numero, b.get("maximum_stock", ""))
    v["average_price"] = _tentar(linha, b, "average_price", numero, b.get("average_price", ""))
    v["lead_time_days"] = _tentar(linha, b, "lead_time_days", lead_time, b.get("lead_time_days", ""))
    v["lead_time_std_dev"] = _tentar(linha, b, "lead_time_std_dev", numero, b.get("lead_time_std_dev", ""))
    v["review_period_days"] = _tentar(linha, b, "review_period_days", revisao, b.get("review_period_days", ""))

    abc = classe_opcional(b.get("customer_abc"))
    if abc is not None and len(abc) > LIMITES_TEXTO["customer_abc"]:
        linha.erros.append(ErroDeLinha("customer_abc", abc, "Curva ABC longa demais (máximo 10 caracteres)."))
        abc = None
    v["customer_abc"] = abc
    xyz = classe_opcional(b.get("xyz_criticality"))
    if xyz is not None and xyz not in {"X", "Y", "Z"}:
        linha.erros.append(ErroDeLinha("xyz_criticality", (b.get("xyz_criticality") or "").strip(),
                                       "Criticidade deve ser X, Y ou Z (ou vazio)."))
    v["xyz_criticality"] = xyz or "X"
    v["xyz_source"] = ORIGEM_CLIENTE if xyz else ORIGEM_PADRAO
    compra = classe_opcional(b.get("purchasability"))
    if compra is not None and compra not in {"1", "2", "3"}:
        linha.erros.append(ErroDeLinha("purchasability", (b.get("purchasability") or "").strip(),
                                       "Comprabilidade deve ser 1, 2 ou 3 (ou vazio)."))
        compra = None
    v["purchasability"] = int(compra) if compra else 3
    v["purchasability_source"] = ORIGEM_CLIENTE if compra else ORIGEM_PADRAO

    for nome, mensagem in (("lead_time_std_dev", "Variação do prazo (σLT) negativa. Confira o valor."),
                           ("maximum_stock", "Saldo máximo negativo. Confira o valor no ERP."),
                           ("average_price", "Preço negativo. Confira o valor no ERP.")):
        if v.get(nome) is not None and v[nome] < 0:
            linha.erros.append(ErroDeLinha(nome, (b.get(nome) or "").strip(), mensagem))
    if v["initial_stock"] is not None and v["opening_balance_timing"] is None and not any(
            e.campo == "opening_balance_timing" for e in linha.erros):
        linha.erros.append(ErroDeLinha("opening_balance_timing", None,
                                       "Há saldo inicial: informe se ele é antes ou depois dos movimentos da data inicial."))
    inicio, fim = v["initial_stock_date"], v["final_stock_date"]
    if inicio is not None and fim is not None and fim < inicio:
        linha.erros.append(ErroDeLinha("final_stock_date", (b.get("final_stock_date") or "").strip(),
                                       "Data final do saldo antes da data inicial. Confira as duas datas."))


def _data_movimento(b: dict[str, str]) -> date:
    if (b.get("occurred_on") or "").strip():
        return data(b["occurred_on"])  # type: ignore[return-value]
    partes = [(b.get(p) or "").strip() for p in PARTES_DATA]
    if not all(partes):
        raise _Erro("Data vazia. Informe a data do movimento (DD/MM/AAAA).")
    try:
        return date(*(int(p) for p in reversed(partes)))
    except ValueError:
        raise _Erro("Data inválida. Confira Dia, Mês e Ano.") from None


def _movimento(linha: LinhaNormalizada, b: dict[str, str]) -> None:
    v = linha.valores
    v["code"] = _tentar(linha, b, "code", _texto, "code", b.get("code", ""),
                        "Código vazio. Todo movimento precisa de um código.")
    v["location"] = _tentar(linha, b, "location", _texto, "location", b.get("location", ""),
                            "Local vazio. Informe o local do movimento.")
    v["occurred_on"] = _tentar(linha, b, "occurred_on", _data_movimento, b)
    v["direction"] = _tentar(linha, b, "direction", direcao, b.get("direction", ""))
    v["quantity"] = _tentar(linha, b, "quantity", numero, b.get("quantity", ""))
    if v["quantity"] is None and not any(e.campo == "quantity" for e in linha.erros):
        linha.erros.append(ErroDeLinha("quantity", None, "Quantidade vazia. Informe quanto entrou ou saiu."))
    elif v["quantity"] is not None and v["quantity"] <= 0:
        linha.erros.append(ErroDeLinha("quantity", (b.get("quantity") or "").strip(),
                                       "Quantidade deve ser maior que zero. A direção diz se entrou ou saiu."))
    tipo = (b.get("external_type") or "").strip() or (b.get("direction") or "").strip()
    v["external_type"] = _tentar(linha, b, "external_type", _texto, "external_type", tipo)


def _pedido(linha: LinhaNormalizada, b: dict[str, str]) -> None:
    v = linha.valores
    v["code"] = _tentar(linha, b, "code", _texto, "code", b.get("code", ""),
                        "Código vazio. Todo pedido precisa de um código.")
    v["location"] = _tentar(linha, b, "location", _texto, "location", b.get("location", ""),
                            "Local vazio. Informe o local de entrega do pedido.")
    v["expected_on"] = _tentar(linha, b, "expected_on", data, b.get("expected_on", ""))
    if v["expected_on"] is None and not any(e.campo == "expected_on" for e in linha.erros):
        linha.erros.append(ErroDeLinha("expected_on", None, "Data de entrega vazia. Informe quando o pedido deve chegar."))
    v["quantity"] = _tentar(linha, b, "quantity", numero, b.get("quantity", ""))
    if v["quantity"] is None and not any(e.campo == "quantity" for e in linha.erros):
        linha.erros.append(ErroDeLinha("quantity", None, "Quantidade vazia. Informe quanto falta entregar."))
    elif v["quantity"] is not None and v["quantity"] <= 0:
        linha.erros.append(ErroDeLinha("quantity", (b.get("quantity") or "").strip(),
                                       "Quantidade deve ser maior que zero. Pedido já entregue não entra."))
    v["reference"] = _tentar(linha, b, "reference", _texto, "reference", b.get("reference", ""))
    v["supplier"] = _tentar(linha, b, "supplier", _texto, "supplier", b.get("supplier", ""))
    v["supply_value"] = _tentar(linha, b, "supply_value", numero, b.get("supply_value", ""))
    if v["supply_value"] is not None and v["supply_value"] < 0:
        linha.erros.append(ErroDeLinha("supply_value", (b.get("supply_value") or "").strip(),
                                       "Valor negativo. Confira o valor do pedido no ERP."))


def normalizar_linha(dataset: str, numero_linha: int, bruto: dict[str, str]) -> LinhaNormalizada:
    linha = LinhaNormalizada(numero_linha)
    if dataset == "master_data":
        _md(linha, bruto)
    elif dataset == "movements":
        _movimento(linha, bruto)
    elif dataset == "pipeline":
        _pedido(linha, bruto)
    else:  # pragma: no cover - o dataset é validado na entrada
        raise ValueError(f"dataset desconhecido: {dataset}")
    return linha


def normalizar(dataset: str, linhas: Iterable[tuple[int, dict[str, str]]]) -> list[LinhaNormalizada]:
    """Normaliza todas as linhas e marca, no MD, o code + location repetido (erro na 2ª)."""
    saida: list[LinhaNormalizada] = []
    vistos: dict[tuple[str, str], int] = {}
    for numero_linha, bruto in linhas:
        linha = normalizar_linha(dataset, numero_linha, bruto)
        if dataset == "master_data":
            chave = (linha.valores.get("code"), linha.valores.get("location"))
            if chave[0] is not None and chave[1] is not None:
                if chave in vistos:
                    linha.erros.append(ErroDeLinha(
                        "code", chave[0],
                        f"Repetido no mesmo local (já está na linha {vistos[chave]}). Apague um dos dois."))
                else:
                    vistos[chave] = numero_linha
        saida.append(linha)
    return saida


# --- exibição -----------------------------------------------------------------------------------

def texto_exibicao(valor: Any) -> str | None:
    """Valor normalizado → texto pronto para a tela (data DD/MM/AAAA, vírgula decimal)."""
    if valor is None:
        return None
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, Decimal):
        texto = format(valor, "f")
        if "." in texto:
            texto = texto.rstrip("0").rstrip(".")
        return texto.replace(".", ",")
    return str(valor)
