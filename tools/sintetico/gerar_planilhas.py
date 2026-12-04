"""Gera planilhas SINTÉTICAS de Dados mestres e Movimentos para teste manual e medição.

Nenhum dado de cliente: códigos sequenciais ("000001"...), locais "1001"/"2001", descrições
genéricas, números de um gerador pseudoaleatório com semente fixa (mesma saída a cada execução).

    .venv/Scripts/python.exe tools/sintetico/gerar_planilhas.py                  # 50 posições × 365 dias
    .venv/Scripts/python.exe tools/sintetico/gerar_planilhas.py --posicoes 3344 --movimentos 50000
    .venv/Scripts/python.exe tools/sintetico/gerar_planilhas.py --com-erros       # alguns erros de linha
    .venv/Scripts/python.exe tools/sintetico/gerar_planilhas.py --completa        # tudo calculável

--completa (para conferir ES/PP/EM e ABC na tela): toda posição com unidade UN, preço e ao menos
uma saída por mês da janela (12 ou mais por ano: PQR P, NS da matriz maior que zero), sem erro.
Saída em tools/sintetico/saida/completa/.

Saída (fora do git): tools/sintetico/saida/dados-mestres.xlsx e movimentos.xlsx (ou .csv com
--formato csv). Toda posição com MD recebe ao menos uma saída na janela (na V3, um membro da coorte
sem consumo bloqueia o ABC da coorte inteira).
"""

from __future__ import annotations

import argparse
import csv
import random
from datetime import date, timedelta
from pathlib import Path

PASTA_PADRAO = Path(__file__).resolve().parent / "saida"
CAB_MD = ["Código", "Local", "Descrição", "Unidade", "Data inicial do saldo", "Data final do saldo",
          "Saldo final", "Preço médio", "Criticidade (XYZ)", "Comprabilidade", "Lead time (dias)"]
CAB_MOV = ["Código", "Local", "Data", "Entrada ou saída", "Quantidade"]
LOCAIS = ("1001", "2001")


def _br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def gerar(posicoes: int, dias: int, movimentos: int | None, com_erros: bool, semente: int = 20261204,
          *, completa: bool = False) -> tuple[list[list[str]], list[list[str]]]:
    rnd = random.Random(semente)
    fim = date(2026, 11, 30)
    inicio = fim - timedelta(days=dias - 1)
    md: list[list[str]] = [CAB_MD]
    chaves = []
    for i in range(1, posicoes + 1):
        code, local = f"{i:06d}", LOCAIS[i % len(LOCAIS)]
        chaves.append((code, local))
        preco = f"{rnd.randint(100, 50000) / 100:.2f}".replace(".", ",")
        unidade = "UN" if completa or i % 10 else ""
        md.append([code, local, f"Material sintético {i}", unidade, _br(inicio), _br(fim),
                   str(rnd.randint(-2, 60)), preco, rnd.choice(["X", "Y", "Z", ""]), rnd.choice(["1", "2", "3", ""]),
                   str(rnd.randint(5, 60))])
    alvo = movimentos if movimentos is not None else posicoes * dias // 8
    mov: list[list[str]] = [CAB_MOV]
    # Saídas garantidas: uma por posição (na V3, um membro da coorte sem consumo bloqueia o ABC da
    # coorte inteira); com --completa, uma por mês da janela. O resto é distribuído ao acaso.
    fatias = max(12, round(dias / 30)) if completa else 1
    for code, local in chaves:
        for k in range(fatias):
            a, b = k * dias // fatias, max(k * dias // fatias + 1, (k + 1) * dias // fatias)
            dia = inicio + timedelta(days=rnd.randrange(a, b))
            mov.append([code, local, _br(dia), "S", str(rnd.randint(1, 3))])
    alvo = max(alvo, len(mov) - 1)
    while len(mov) - 1 < alvo:
        code, local = rnd.choice(chaves)
        direcao = "E" if rnd.random() < 0.2 else "S"
        qtd = rnd.randint(5, 20) if direcao == "E" else rnd.randint(1, 3)
        mov.append([code, local, _br(inicio + timedelta(days=rnd.randrange(dias))), direcao, str(qtd)])
    if com_erros and posicoes >= 5:
        md[2][7] = "12,50,00"          # duas vírgulas
        md[3][0] = ""                  # código vazio
        md[4][1] = ""                  # local vazio
        md[5][7] = "-45,00"            # preço negativo
        md.append(list(md[1]))         # repetido no mesmo local
        mov[2][3] = "Z61"              # tipo sem mapeamento
        mov[3][4] = "0"                # quantidade zero
    return md, mov


def _gravar(caminho: Path, linhas: list[list[str]], formato: str) -> Path:
    if formato == "csv":
        destino = caminho.with_suffix(".csv")
        with open(destino, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f, delimiter=";").writerows(linhas)
        return destino
    from openpyxl import Workbook

    destino = caminho.with_suffix(".xlsx")
    livro = Workbook(write_only=True)
    aba = livro.create_sheet("Dados")
    for linha in linhas:
        aba.append(linha)
    livro.save(destino)
    return destino


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--posicoes", type=int, default=50)
    p.add_argument("--dias", type=int, default=365)
    p.add_argument("--movimentos", type=int, default=None, help="total de linhas de movimento (padrão: posições × dias ÷ 8)")
    p.add_argument("--com-erros", action="store_true")
    p.add_argument("--completa", action="store_true", help="toda posição calculável (unidade, preço, saídas todo mês)")
    p.add_argument("--formato", choices=("xlsx", "csv"), default="xlsx")
    p.add_argument("--saida", type=Path, default=PASTA_PADRAO)
    a = p.parse_args()
    if a.completa and a.com_erros:
        p.error("--completa e --com-erros não combinam")
    saida = a.saida / "completa" if a.completa and a.saida == PASTA_PADRAO else a.saida
    saida.mkdir(parents=True, exist_ok=True)
    md, mov = gerar(a.posicoes, a.dias, a.movimentos, a.com_erros, completa=a.completa)
    faltando = {(l[0], l[1]) for l in md[1:]} - {(l[0], l[1]) for l in mov[1:] if l[3] == "S"}
    if faltando:  # garantia da coorte: nunca deve acontecer
        raise SystemExit(f"{len(faltando)} posições sem saída")
    for nome, linhas in (("dados-mestres", md), ("movimentos", mov)):
        destino = _gravar(saida / nome, linhas, a.formato)
        print(f"{destino}: {len(linhas) - 1} linhas")


if __name__ == "__main__":
    main()
