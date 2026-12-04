"""Leitor de planilha (app.importacao.leitor). Arquivos sintéticos gerados no teste."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from app.importacao.leitor import (
    LIMITE_BYTES,
    ArquivoGrande,
    LeituraRecusada,
    ler,
    separador,
    texto_numero,
)
from tests.importacao.planilhas import csv_bytes, xlsx


def test_xlsx_codigo_com_zeros_em_celula_numerica_formatada() -> None:
    conteudo = xlsx([["Código", "Local", "Descrição"], [123, "1001", "Peça genérica A"]],
                    formatos={(2, 1): "000000"}, abas_extras=["Outra"])
    p = ler("md.xlsx", conteudo)
    assert p.colunas == ["Código", "Local", "Descrição"]
    assert p.linhas == [["000123", "1001", "Peça genérica A"]]
    assert p.abas == ["Dados", "Outra"]
    assert p.numeros_linha == [2]


def test_xlsx_numero_exato_e_datas() -> None:
    conteudo = xlsx([["a", "b", "c", "d", "e"], [0.1, 12.5, 7, datetime(2026, 1, 2, 13, 5), date(2025, 12, 31)]])
    p = ler("x.xlsx", conteudo)
    assert p.linhas == [["0.1", "12.5", "7", "2026-01-02", "2025-12-31"]]


def test_texto_numero_nao_usa_conta_em_float() -> None:
    assert texto_numero(0.1) == "0.1"
    assert texto_numero(1e-7) == "0.0000001"
    assert texto_numero(5.0) == "5"
    assert texto_numero(-0.0) == "0"


@pytest.mark.parametrize("encoding", ["utf-8", "latin-1"])
@pytest.mark.parametrize("sep", [";", ","])
def test_csv_utf8_e_latin1_com_separador_detectado(encoding: str, sep: str) -> None:
    conteudo = csv_bytes([["Código", "Descrição", "Local"], ["000123", "Válvula genérica", "1001"]],
                         sep=sep, encoding=encoding)
    p = ler("md.csv", conteudo)
    assert p.colunas == ["Código", "Descrição", "Local"]
    assert p.linhas == [["000123", "Válvula genérica", "1001"]]
    assert p.abas == []


def test_csv_utf8_com_bom_e_tab_em_txt() -> None:
    conteudo = "\ufeffcodigo\tlocal\n000123\t1001\n".encode()
    p = ler("mov.txt", conteudo)
    assert p.colunas == ["codigo", "local"]
    assert p.linhas == [["000123", "1001"]]


def test_separador_padrao_e_ponto_e_virgula() -> None:
    assert separador("so_uma_coluna\n1") == ";"
    assert separador("a;b,c") == ";"  # empate: padrão
    assert separador("a|b|c") == "|"


@pytest.mark.parametrize("nome", ["md.xls", "md.xlsm", "md.pdf", "md", "md.ods"])
def test_extensao_nao_aceita(nome: str) -> None:
    with pytest.raises(LeituraRecusada) as exc:
        ler(nome, b"qualquer coisa")
    assert ".xlsx ou .csv" in exc.value.motivo


def test_acima_de_15_mib_recusado() -> None:
    with pytest.raises(ArquivoGrande):
        ler("md.csv", b"a" * (LIMITE_BYTES + 1))


def test_linha_vazia_ignorada_e_numero_original_preservado() -> None:
    conteudo = csv_bytes([["codigo", "local"], ["1", "1001"], ["", ""], ["2", "2001"]])
    p = ler("m.csv", conteudo)
    assert p.linhas == [["1", "1001"], ["2", "2001"]]
    assert p.numeros_linha == [2, 4]


def test_xlsx_linha_vazia_ignorada() -> None:
    p = ler("m.xlsx", xlsx([["codigo", "local"], ["1", "1001"], [None, None], ["2", "2001"]]))
    assert p.numeros_linha == [2, 4]


def test_cabecalho_repetido_recusado() -> None:
    with pytest.raises(LeituraRecusada) as exc:
        ler("m.csv", csv_bytes([["codigo", "local", "codigo"], ["1", "2", "3"]]))
    assert "aparece duas vezes" in exc.value.motivo


def test_cabecalho_ambiguo_recusado() -> None:
    with pytest.raises(LeituraRecusada) as exc:
        ler("m.csv", csv_bytes([["Código", "codigo"], ["1", "2"]]))
    assert "mesmo nome" in exc.value.motivo


def test_coluna_com_dado_sem_cabecalho_recusada() -> None:
    with pytest.raises(LeituraRecusada) as exc:
        ler("m.csv", csv_bytes([["codigo", ""], ["1", "2"]]))
    assert "coluna B" in exc.value.motivo


def test_coluna_vazia_sem_cabecalho_e_ignorada() -> None:
    p = ler("m.csv", csv_bytes([["codigo", "", "local"], ["1", "", "1001"]]))
    assert p.colunas == ["codigo", "local"]
    assert p.linhas == [["1", "1001"]]


def test_xlsx_corrompido_vira_recusa_sem_excecao_crua() -> None:
    with pytest.raises(LeituraRecusada) as exc:
        ler("m.xlsx", b"PK\x03\x04 isto nao e um zip valido")
    assert "Excel" in exc.value.motivo


def test_arquivo_vazio() -> None:
    with pytest.raises(LeituraRecusada):
        ler("m.csv", b"")
    with pytest.raises(LeituraRecusada):
        ler("m.csv", b"\r\n\r\n")


def test_limite_de_colunas() -> None:
    cab = [f"c{i}" for i in range(201)]
    with pytest.raises(LeituraRecusada) as exc:
        ler("m.csv", csv_bytes([cab, ["x"] * 201]))
    assert "200 colunas" in exc.value.motivo


def test_limite_de_linhas(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.importacao import leitor

    monkeypatch.setattr(leitor, "LIMITE_LINHAS", 3)
    with pytest.raises(LeituraRecusada) as exc:
        ler("m.csv", csv_bytes([["a"], ["1"], ["2"], ["3"], ["4"]]))
    assert "linhas" in exc.value.motivo
    assert ler("m.csv", csv_bytes([["a"], ["1"], ["2"], ["3"]])).linhas == [["1"], ["2"], ["3"]]


def test_csv_com_aspas_quebradas() -> None:
    p = ler("m.csv", b'a;b\r\n"1;2\r\n')
    # O csv do Python aceita aspas sem fechar até o fim: vira uma célula só, sem exceção crua.
    assert p.colunas == ["a", "b"]
