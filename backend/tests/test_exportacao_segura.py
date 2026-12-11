"""Exportação para Excel sem fórmula injetada (OWASP "CSV injection").

Texto do usuário (descrição, código, local...) que começa com = + - @, tab ou CR pode virar
fórmula ao abrir no Excel. Toda planilha gerada pelo backend com texto do usuário passa por
``texto_seguro``; este teste falha se aparecer um ``Workbook(`` novo sem ele.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.api.visao_geral import texto_seguro

APP = Path(__file__).resolve().parents[1] / "app"
# Planilhas que NÃO levam texto do usuário (só nomes fixos de colunas).
SEM_TEXTO_DO_USUARIO = {"services/importacao.py"}  # planilha modelo da importação


@pytest.mark.parametrize("inicio", ["=", "+", "-", "@", "\t", "\r"])
def test_texto_perigoso_vira_texto(inicio: str) -> None:
    assert texto_seguro(f"{inicio}HYPERLINK(\"http://exemplo.invalid\")").startswith("'")


@pytest.mark.parametrize("valor", ["Peça genérica", "000123", " =não é início", "", None, 12])
def test_texto_comum_fica_igual(valor: object) -> None:
    assert texto_seguro(valor) == valor


def test_toda_exportacao_com_texto_do_usuario_usa_texto_seguro() -> None:
    sem_protecao = []
    for arquivo in APP.rglob("*.py"):
        codigo = arquivo.read_text(encoding="utf-8")
        relativo = arquivo.relative_to(APP).as_posix()
        if "Workbook(" in codigo and "texto_seguro" not in codigo and relativo not in SEM_TEXTO_DO_USUARIO:
            sem_protecao.append(relativo)
    assert sem_protecao == [], f"Excel gerado sem texto_seguro: {sem_protecao}"
