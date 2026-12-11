"""Arquivos maliciosos na importação: pequenos no envio, enormes depois de abertos.

Todos SINTÉTICOS, montados no próprio teste. Os tetos são baixados com monkeypatch para o teste
ser rápido; o que se confere é que a leitura PARA no teto, com recusa em português, sem
montar tudo em memória e sem travar a CPU.
"""

from __future__ import annotations

import time

import pytest

from app.importacao import leitor
from app.importacao.leitor import LeituraRecusada, ler
from app.services.importacao import _CachePlanilhas
from tests.importacao.planilhas import celula_texto, csv_bytes, xlsx_bruto

CABECALHO = "<row r=\"1\">" + celula_texto("codigo") + celula_texto("local") + "</row>"


def _linhas_numericas(quantas: int, colunas: int, inicio: int = 2) -> str:
    celula = "<c><v>12345.5</v></c>" * colunas
    return "".join(f'<row r="{n}">{celula}</row>' for n in range(inicio, inicio + quantas))


def test_xlsx_bomba_de_celulas_recusada_no_teto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitor, "LIMITE_CELULAS", 1_000)
    cab = "<row r=\"1\">" + "".join(celula_texto(f"c{i}") for i in range(20)) + "</row>"
    arquivo = xlsx_bruto(cab + _linhas_numericas(500, 20))  # 10.020 células, teto 1.000
    with pytest.raises(LeituraRecusada) as exc:
        ler("bomba.xlsx", arquivo)
    assert "grande demais depois de aberta" in exc.value.motivo


def test_xlsx_bomba_compactada_de_verdade_para_no_teto(monkeypatch: pytest.MonkeyPatch) -> None:
    """Milhões de células repetidas cabem em poucos MB compactados (200 mil × 30 = 2 MB) e,
    antes, levavam minutos e gigabytes. A leitura para no teto de células (baixado aqui para o
    teste ser rápido; em produção, 5 milhões ≈ 35 s e ~300 MB, medido em 09/12/2026)."""
    monkeypatch.setattr(leitor, "LIMITE_CELULAS", 300_000)
    cab = "<row r=\"1\">" + "".join(celula_texto(f"c{i}") for i in range(30)) + "</row>"
    linha = ("<row>" + "<c><v>1</v></c>" * 30 + "</row>").encode()
    arquivo = xlsx_bruto(cab.encode() + linha * 20_000)  # 600 mil células, teto 300 mil
    assert len(arquivo) < leitor.LIMITE_BYTES
    inicio = time.monotonic()
    with pytest.raises(LeituraRecusada) as exc:
        ler("bomba.xlsx", arquivo)
    assert time.monotonic() - inicio < 15
    assert "grande demais" in exc.value.motivo


def test_xlsx_dimension_falsa_nao_cria_celulas_vazias() -> None:
    """A aba declara A1:XFD1048576 (17 bilhões de células); só as duas linhas reais são lidas."""
    corpo = CABECALHO + '<row r="2">' + celula_texto("10") + celula_texto("1001") + "</row>"
    inicio = time.monotonic()
    p = ler("dim.xlsx", xlsx_bruto(corpo, dimension="A1:XFD1048576"))
    assert time.monotonic() - inicio < 5
    assert p.colunas == ["codigo", "local"]
    assert p.linhas == [["10", "1001"]]
    assert p.numeros_linha == [2]


def test_xlsx_linhas_vazias_contam_no_teto(monkeypatch: pytest.MonkeyPatch) -> None:
    """Linha vazia é ignorada nos dados, mas conta como lida: um salto para a linha 1.048.576
    não pode virar um milhão de voltas sem limite."""
    monkeypatch.setattr(leitor, "LIMITE_LINHAS_LIDAS", 100)
    corpo = CABECALHO + '<row r="5000">' + celula_texto("10") + celula_texto("1001") + "</row>"
    with pytest.raises(LeituraRecusada) as exc:
        ler("vazias.xlsx", xlsx_bruto(corpo))
    assert "grande demais" in exc.value.motivo


def test_xlsx_linha_vazia_no_meio_continua_com_numero_certo() -> None:
    corpo = CABECALHO + '<row r="7">' + celula_texto("10") + celula_texto("1001") + "</row>"
    p = ler("buraco.xlsx", xlsx_bruto(corpo))
    assert p.numeros_linha == [7]


def test_xlsx_descompactado_grande_demais_recusado_sem_abrir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitor, "LIMITE_DESCOMPACTADO", 50_000)
    arquivo = xlsx_bruto(CABECALHO, extras={"xl/lixo.bin": b"\0" * 100_000})
    with pytest.raises(LeituraRecusada) as exc:
        ler("zip.xlsx", arquivo)
    assert "grande demais" in exc.value.motivo


def test_xlsx_textos_compartilhados_grandes_demais(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitor, "LIMITE_TEXTOS_COMPARTILHADOS", 10_000)
    arquivo = xlsx_bruto(CABECALHO, extras={"xl/sharedStrings.xml": b" " * 20_000})
    with pytest.raises(LeituraRecusada):
        ler("ss.xlsx", arquivo)


def test_xlsx_com_partes_demais(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitor, "LIMITE_PARTES_ZIP", 10)
    arquivo = xlsx_bruto(CABECALHO, extras={f"xl/p{i}.xml": b"x" for i in range(20)})
    with pytest.raises(LeituraRecusada):
        ler("partes.xlsx", arquivo)


def test_csv_linha_larguissima_nao_trava_a_cpu() -> None:
    """Uma linha com 200 mil separadores e 20 mil linhas curtas: antes, ~4 bilhões de passos
    (colunas × linhas) antes de recusar; agora uma passada só."""
    conteudo = ("a\n" + ";" * 200_000 + "x\n" + "1\n" * 20_000).encode()
    inicio = time.monotonic()
    with pytest.raises(LeituraRecusada) as exc:
        ler("largo.csv", conteudo)
    assert time.monotonic() - inicio < 5
    assert "não tem nome" in exc.value.motivo


def test_csv_celulas_demais_recusado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitor, "LIMITE_CELULAS", 100)
    with pytest.raises(LeituraRecusada) as exc:
        ler("m.csv", csv_bytes([["a", "b"]] + [["1", "2"]] * 60))
    assert "grande demais" in exc.value.motivo


def test_csv_linhas_vazias_contam_no_teto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitor, "LIMITE_LINHAS_LIDAS", 10)
    with pytest.raises(LeituraRecusada):
        ler("m.csv", b"a\n" + b"\n" * 50 + b"1\n")


def test_cache_respeita_teto_de_celulas() -> None:
    cache = _CachePlanilhas(tamanho=4, celulas=100)
    grande = leitor.Planilha(colunas=["a", "b"], linhas=[["1", "2"]] * 39, abas=[], numeros_linha=list(range(2, 41)))
    cache.guardar((1, "x", "h1"), grande)  # 80 células
    cache.guardar((1, "y", "h2"), grande)  # 160 no total: a mais antiga sai
    assert cache.obter((1, "x", "h1")) is None
    assert cache.obter((1, "y", "h2")) is grande


def test_cache_guarda_a_mais_recente_mesmo_acima_do_teto() -> None:
    cache = _CachePlanilhas(tamanho=4, celulas=10)
    p = leitor.Planilha(colunas=["a"], linhas=[["1"]] * 20, abas=[], numeros_linha=list(range(2, 22)))
    cache.guardar((1, "x", "h"), p)
    assert cache.obter((1, "x", "h")) is p


def test_openpyxl_usa_defusedxml() -> None:
    from openpyxl.xml import DEFUSEDXML

    assert DEFUSEDXML, "defusedxml precisa estar instalado (backend/requirements.txt)"


@pytest.mark.parametrize("doctype", [
    # XXE: entidade externa apontando para um arquivo do servidor.
    '<!DOCTYPE w [<!ENTITY e SYSTEM "file:///etc/hostname">]>',
    # "Billion laughs": entidades que se multiplicam.
    '<!DOCTYPE w [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
    '<!ENTITY e "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>',
])
def test_xlsx_com_entidades_xml_e_recusado(doctype: str) -> None:
    import io
    import zipfile

    original = xlsx_bruto('<row r="1"><c t="inlineStr"><is><t>&e;</t></is></c></row>')
    entrada, saida = zipfile.ZipFile(io.BytesIO(original)), io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        for nome in entrada.namelist():
            dados = entrada.read(nome)
            if nome == "xl/worksheets/sheet1.xml":
                dados = dados.replace(b'<?xml version="1.0"?>', b'<?xml version="1.0"?>' + doctype.encode())
            z.writestr(nome, dados)
    with pytest.raises(LeituraRecusada):
        ler("entidade.xlsx", saida.getvalue())
