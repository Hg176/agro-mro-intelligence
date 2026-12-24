"""Leitura da planilha num processo separado (etapa 3 da segurança da importação, 24/12/2026).

Planilhas SINTÉTICAS geradas aqui. Os tetos usados nos testes são pequenos de propósito, para
estourar rápido sem precisar de arquivo grande.
"""

from __future__ import annotations

import pytest

from app.importacao import leitor, leitura_isolada
from tests.importacao.planilhas import csv_bytes, xlsx

LINHAS = [["Código", "Local", "Saldo"], ["000123", "1001", "10"], ["000124", "1001", "2,5"]]


def test_xlsx_lido_no_filho_igual_ao_lido_direto() -> None:
    dados = xlsx(LINHAS)
    assert leitura_isolada.ler("md.xlsx", dados, ativa=True) == leitor.ler("md.xlsx", dados)


def test_csv_lido_no_filho_igual_ao_lido_direto() -> None:
    dados = csv_bytes(LINHAS)
    planilha = leitura_isolada.ler("md.csv", dados, ativa=True)
    assert planilha == leitor.ler("md.csv", dados)
    assert planilha.linhas[0][0] == "000123"  # zeros à esquerda continuam texto


def test_recusa_do_leitor_volta_com_o_mesmo_motivo() -> None:
    with pytest.raises(leitor.LeituraRecusada) as exc:
        leitura_isolada.ler("md.xls", b"qualquer coisa", ativa=True)
    assert ".xls" in exc.value.motivo


def test_arquivo_grande_recusado_sem_criar_processo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitura_isolada.subprocess, "Popen", lambda *a, **k: pytest.fail("não devia criar processo"))
    with pytest.raises(leitor.ArquivoGrande):
        leitura_isolada.ler("md.csv", b"x" * (leitor.LIMITE_BYTES + 1), ativa=True)


def test_desligada_le_no_proprio_processo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitura_isolada.subprocess, "Popen", lambda *a, **k: pytest.fail("não devia criar processo"))
    dados = csv_bytes(LINHAS)
    assert leitura_isolada.ler("md.csv", dados, ativa=False) == leitor.ler("md.csv", dados)


def test_falta_de_memoria_no_leitor_vira_recusa(monkeypatch: pytest.MonkeyPatch) -> None:
    def sem_memoria(_conteudo: bytes) -> object:
        raise MemoryError

    monkeypatch.setattr(leitor, "_ler_texto", sem_memoria)
    with pytest.raises(leitor.LeituraRecusada) as exc:
        leitor.ler("md.csv", csv_bytes(LINHAS))
    assert "grande demais depois de aberta" in exc.value.motivo


# Os tetos só existem no Linux (VPS e CI). No Windows a leitura é no próprio processo, e a sessão
# de testes não aceita teste pulado: estes nem são coletados lá.
if leitura_isolada.disponivel():

    def test_teto_de_memoria_estourado_vira_grande_demais() -> None:
        # 10 MB de espaço de endereços não dá nem para o Python do filho subir: ele morre, a API não.
        with pytest.raises(leitor.LeituraRecusada) as exc:
            leitura_isolada.ler("md.xlsx", xlsx(LINHAS), ativa=True, memoria_mb=10)
        assert "grande demais depois de aberta" in exc.value.motivo

    def test_teto_de_tempo_mata_o_filho_e_recusa() -> None:
        with pytest.raises(leitor.LeituraRecusada) as exc:
            leitura_isolada.ler("md.xlsx", xlsx(LINHAS), ativa=True, tempo_segundos=0.000001)
        assert "demorou demais" in exc.value.motivo

    def test_configurar_muda_o_padrao(monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(leitura_isolada, "_config", dict(leitura_isolada._config))
        leitura_isolada.configurar(ativa=True, memoria_mb=10, tempo_segundos=100)
        with pytest.raises(leitor.LeituraRecusada):
            leitura_isolada.ler("md.xlsx", xlsx(LINHAS))
