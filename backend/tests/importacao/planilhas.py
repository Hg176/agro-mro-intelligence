"""Planilhas SINTÉTICAS geradas nos testes (nenhum dado de cliente)."""

from __future__ import annotations

import io
from collections.abc import Iterable, Sequence

from openpyxl import Workbook


def xlsx(linhas: Sequence[Sequence[object]], *, formatos: dict[tuple[int, int], str] | None = None,
         abas_extras: Iterable[str] = ()) -> bytes:
    """Gera um .xlsx em memória. ``formatos`` = {(linha, coluna) base 1: number_format}."""
    livro = Workbook()
    aba = livro.active
    aba.title = "Dados"
    for linha in linhas:
        aba.append(list(linha))
    for (lin, col), formato in (formatos or {}).items():
        aba.cell(row=lin, column=col).number_format = formato
    for nome in abas_extras:
        livro.create_sheet(nome)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def csv_bytes(linhas: Sequence[Sequence[object]], *, sep: str = ";", encoding: str = "utf-8") -> bytes:
    return "\r\n".join(sep.join("" if v is None else str(v) for v in linha) for linha in linhas).encode(encoding)
