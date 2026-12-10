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


_CT = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
       '<Default Extension="xml" ContentType="application/xml"/>'
       '<Override PartName="/xl/workbook.xml" '
       'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
       '<Override PartName="/xl/worksheets/sheet1.xml" '
       'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
_RELS = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
         'officeDocument" Target="xl/workbook.xml"/></Relationships>')
_WB = ('<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
       '<sheet name="Dados" sheetId="1" r:id="rId1"/></sheets></workbook>')
_WB_RELS = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'worksheet" Target="worksheets/sheet1.xml"/></Relationships>')


def xlsx_bruto(sheet_data: str | bytes, *, dimension: str | None = None,
               extras: dict[str, bytes] | None = None) -> bytes:
    """Monta um .xlsx à mão (XML da aba escrito no teste), para simular arquivo malicioso:
    milhões de células repetidas, dimension falsa, linhas vazias sem fim, partes enormes."""
    import zipfile

    corpo = sheet_data.encode() if isinstance(sheet_data, str) else sheet_data
    dim = f'<dimension ref="{dimension}"/>'.encode() if dimension else b""
    aba = (b'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           + dim + b"<sheetData>" + corpo + b"</sheetData></worksheet>")
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CT)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("xl/workbook.xml", _WB)
        z.writestr("xl/_rels/workbook.xml.rels", _WB_RELS)
        z.writestr("xl/worksheets/sheet1.xml", aba)
        for nome, dados in (extras or {}).items():
            z.writestr(nome, dados)
    return saida.getvalue()


def celula_texto(texto: str) -> str:
    return f'<c t="inlineStr"><is><t>{texto}</t></is></c>'
