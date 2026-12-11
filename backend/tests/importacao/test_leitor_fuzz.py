"""Fuzz do leitor: milhares de arquivos corrompidos, truncados ou aleatórios.

Regra: qualquer bytes que chegue no envio vira planilha lida OU ``LeituraRecusada`` (recusa em
português). Nunca outra exceção, que na API viraria erro 500. Semente fixa: reproduzível.
"""

from __future__ import annotations

import random

import pytest

from app.importacao.leitor import LeituraRecusada, Planilha, ler
from tests.importacao.planilhas import csv_bytes, xlsx

CASOS_POR_SEMENTE = 150


def _base_xlsx() -> bytes:
    return xlsx([["Código", "Local", "Descrição", "Saldo"]] +
                [[f"{i:06d}", "1001", f"Peça genérica {i}", i * 1.5] for i in range(1, 40)])


def _base_csv() -> bytes:
    return csv_bytes([["Código", "Local", "Descrição"]] + [[f"{i:06d}", "1001", f"Peça {i}"] for i in range(1, 40)])


def _mutar(sorteio: random.Random, dados: bytes) -> bytes:
    b = bytearray(dados)
    tipo = sorteio.randrange(5)
    if tipo == 0:  # troca bytes ao acaso
        for _ in range(sorteio.randint(1, 20)):
            b[sorteio.randrange(len(b))] = sorteio.randrange(256)
    elif tipo == 1:  # corta o arquivo
        del b[sorteio.randrange(1, len(b)):]
    elif tipo == 2:  # insere lixo no meio
        pos = sorteio.randrange(len(b))
        b[pos:pos] = bytes(sorteio.randrange(256) for _ in range(sorteio.randint(1, 200)))
    elif tipo == 3:  # repete um pedaço
        ini = sorteio.randrange(len(b))
        b[ini:ini] = b[ini:ini + sorteio.randint(1, 500)] * sorteio.randint(2, 50)
    else:  # bytes totalmente aleatórios
        b = bytearray(sorteio.randbytes(sorteio.randint(0, 4000)))
    return bytes(b)


def _confere(nome: str, dados: bytes) -> None:
    try:
        resultado = ler(nome, dados)
    except LeituraRecusada as exc:
        assert exc.motivo and "Traceback" not in exc.motivo
        return
    assert isinstance(resultado, Planilha)


@pytest.mark.parametrize("semente", range(4))
@pytest.mark.parametrize(("nome", "base"), [("f.xlsx", _base_xlsx), ("f.csv", _base_csv), ("f.txt", _base_csv)])
def test_arquivo_corrompido_vira_recusa_nunca_erro_cru(nome: str, base, semente: int) -> None:
    sorteio = random.Random(f"{nome}-{semente}")
    original = base()
    for _ in range(CASOS_POR_SEMENTE):
        _confere(nome, _mutar(sorteio, original))


def test_zip_com_versao_desconhecida_vira_recusa() -> None:
    """Achado pelo fuzz (10/12/2026): o zipfile levanta NotImplementedError para "zip file
    version 11.7"; antes virava erro 500 no envio."""
    dados = bytearray(_base_xlsx())
    pos = dados.find(b"PK\x01\x02")  # primeiro registro do diretório central
    dados[pos + 6:pos + 8] = (117).to_bytes(2, "little")  # versão necessária para extrair
    with pytest.raises(LeituraRecusada):
        ler("versao.xlsx", bytes(dados))
