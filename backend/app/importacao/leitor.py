"""Leitor de planilha: bytes do arquivo → cabeçalho + linhas em texto. Puro (sem banco).

Base: read_import_file, _cell_text e _excel_cell_text do protótipo (main.py), com as regras do
produto:

- .xlsx (openpyxl, read_only + data_only): só a aba ativa é lida; os nomes de todas voltam em
  ``abas``. Célula numérica inteira com formato só de zeros ("000000") volta com os zeros à
  esquerda. Número vira texto pela representação exata (float → Decimal(repr)), nunca por conta
  em float. Data e data/hora viram AAAA-MM-DD.
- .csv e .txt: utf-8-sig, senão latin-1; separador entre ; , tab e | pelo cabeçalho (padrão ;).
- .xls, .xlsm e qualquer outra extensão: recusa com o que fazer.
- Limites: 15 MiB, 200.000 linhas de dados, 200 colunas. Linha totalmente vazia é ignorada (o
  número da linha na planilha é preservado em ``numeros_linha``, para o erro apontar a linha
  certa). Cabeçalho vazio (com dado na coluna), repetido ou ambíguo: recusa.
- Freios contra arquivo malicioso (pequeno no envio, enorme depois de aberto), conferidos
  DURANTE a leitura, antes de montar tudo em memória:
  - .xlsx: o tamanho descompactado declarado no zip é conferido antes de abrir (total, aba
    de textos compartilhados e quantidade de partes); a ``dimension`` declarada na aba é
    ignorada (não cria linhas e colunas vazias de enfeite);
  - .xlsx e .csv: toda linha lida conta, vazia ou não (teto ``LIMITE_LINHAS_LIDAS``), e toda
    célula lida conta, vazia ou não (teto ``LIMITE_CELULAS``).

- Falta de memória (MemoryError, por exemplo no teto da leitura isolada,
  ``leitura_isolada.py``) vira a mesma recusa de "grande demais depois de aberta".

Nenhuma exceção crua sai daqui: tudo vira ``LeituraRecusada(motivo)``, com o motivo em português
dizendo o que fazer. O motivo nunca repete conteúdo de célula.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import PurePath

LIMITE_BYTES = 15 * 1024 * 1024
LIMITE_LINHAS = 200_000
LIMITE_COLUNAS = 200
# Células lidas no arquivo inteiro, vazias incluídas (200.000 linhas × 25 colunas). É o que
# segura a memória: cada célula vira um texto em Python.
LIMITE_CELULAS = 5_000_000
# Linhas lidas, vazias incluídas. O Excel tem no máximo 1.048.576 linhas: acima disso só um
# arquivo montado à mão.
LIMITE_LINHAS_LIDAS = 1_048_576
# Zip do .xlsx: soma do tamanho descompactado de todas as partes, da parte de textos
# compartilhados e quantidade de partes.
LIMITE_DESCOMPACTADO = 300 * 1024 * 1024
LIMITE_TEXTOS_COMPARTILHADOS = 100 * 1024 * 1024
LIMITE_PARTES_ZIP = 1000
EXTENSOES = (".xlsx", ".csv", ".txt")
SEPARADORES = (";", ",", "\t", "|")

_SO_ZEROS = re.compile(r"0{2,}")


class LeituraRecusada(Exception):
    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


class ArquivoGrande(LeituraRecusada):
    def __init__(self) -> None:
        super().__init__("O arquivo passa de 15 MB. Divida a planilha em partes menores e envie uma de cada vez.")


def _grande_demais() -> LeituraRecusada:
    return LeituraRecusada(
        "A planilha é grande demais depois de aberta. Apague as colunas que não vai usar ou divida "
        "o arquivo em partes menores e envie uma de cada vez."
    )


class _Contador:
    """Conta linhas e células lidas (vazias incluídas) e recusa ao passar do teto."""

    def __init__(self) -> None:
        self.linhas = 0
        self.celulas = 0

    def somar(self, celulas: int) -> None:
        self.linhas += 1
        self.celulas += celulas
        if self.linhas > LIMITE_LINHAS_LIDAS or self.celulas > LIMITE_CELULAS:
            raise _grande_demais()


@dataclass(frozen=True)
class Planilha:
    colunas: list[str]
    linhas: list[list[str]]
    abas: list[str]
    # Número de cada linha de ``linhas`` na planilha original (o cabeçalho é a linha dele).
    numeros_linha: list[int]


def extensao(nome_arquivo: str | None) -> str:
    return PurePath(nome_arquivo or "").suffix.lower()


def ler(nome_arquivo: str | None, conteudo: bytes) -> Planilha:
    if len(conteudo) > LIMITE_BYTES:
        raise ArquivoGrande()
    ext = extensao(nome_arquivo)
    if ext not in EXTENSOES:
        if ext in (".xls", ".xlsm", ".xlsb", ".ods"):
            raise LeituraRecusada(f"Arquivos {ext} não são aceitos. Salve como .xlsx ou .csv e envie de novo.")
        raise LeituraRecusada("Formato não aceito. Salve como .xlsx ou .csv e envie de novo.")
    if not conteudo:
        raise LeituraRecusada("O arquivo está vazio. Confira se salvou a planilha antes de enviar.")
    try:
        if ext == ".xlsx":
            brutas, abas = _ler_xlsx(conteudo)
        else:
            brutas, abas = _ler_texto(conteudo), []
        return _montar(brutas, abas)
    except MemoryError:
        # Teto de memória da leitura isolada (leitura_isolada.py) ou falta de memória: a
        # planilha é grande demais para abrir aqui.
        raise _grande_demais() from None


# --- xlsx -----------------------------------------------------------------------------------

def texto_numero(valor: int | float | Decimal) -> str:
    """Número → texto decimal exato (sem expoente e sem zeros à direita). 0.1 → "0.1"."""
    if isinstance(valor, float):
        valor = Decimal(repr(valor))
    d = Decimal(valor)
    if not d.is_finite():
        raise LeituraRecusada("A planilha tem um número inválido (infinito). Corrija a célula e envie de novo.")
    texto = format(d, "f")
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return "0" if texto in ("", "-0") else texto


def _celula_texto(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "VERDADEIRO" if valor else "FALSO"
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, time):
        return valor.isoformat()
    if isinstance(valor, (int, float, Decimal)):
        return texto_numero(valor)
    return str(valor).strip()


def _celula_excel(celula: object) -> str:
    valor = getattr(celula, "value", None)
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        formato = str(getattr(celula, "number_format", "") or "").strip()
        if float(valor).is_integer() and _SO_ZEROS.fullmatch(formato):
            return str(int(valor)).zfill(len(formato))
    return _celula_texto(valor)


def _conferir_zip(conteudo: bytes) -> None:
    """Confere o zip pelo índice (sem descompactar nada). O zipfile do Python nunca entrega mais
    bytes que o tamanho declarado de cada parte, então o declarado é um teto real."""
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            partes = z.infolist()
    except MemoryError:
        raise
    except Exception:  # BadZipFile, NotImplementedError (versão de zip desconhecida), OSError...
        raise LeituraRecusada(
            "Não foi possível abrir o arquivo como planilha Excel. Abra no Excel, salve como .xlsx e envie de novo."
        ) from None
    if len(partes) > LIMITE_PARTES_ZIP or sum(p.file_size for p in partes) > LIMITE_DESCOMPACTADO:
        raise _grande_demais()
    if any(p.filename.lower().endswith("sharedstrings.xml") and p.file_size > LIMITE_TEXTOS_COMPARTILHADOS
           for p in partes):
        raise _grande_demais()


def _ler_xlsx(conteudo: bytes) -> tuple[list[tuple[int, list[str]]], list[str]]:
    from openpyxl import load_workbook

    _conferir_zip(conteudo)
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except MemoryError:
        raise
    except Exception:  # openpyxl levanta vários tipos para arquivo corrompido ou não-xlsx
        raise LeituraRecusada(
            "Não foi possível abrir o arquivo como planilha Excel. Abra no Excel, salve como .xlsx e envie de novo."
        ) from None
    try:
        abas = list(livro.sheetnames)
        aba = livro.active
        if aba is None or not hasattr(aba, "iter_rows"):
            raise LeituraRecusada("A aba aberta do arquivo não é uma planilha. Deixe a aba dos dados aberta e salve de novo.")
        # A dimension vem do arquivo (pode declarar A1:XFD1048576): ignorada, para o openpyxl não
        # completar cada linha com milhares de células vazias.
        aba.reset_dimensions()
        brutas: list[tuple[int, list[str]]] = []
        dados = 0
        contador = _Contador()
        for numero, linha in enumerate(aba.iter_rows(), start=1):
            contador.somar(len(linha))
            valores = [_celula_excel(c) for c in linha]
            if not any(valores):
                continue
            brutas.append((numero, valores))
            dados += 1
            if dados > LIMITE_LINHAS + 1:  # + cabeçalho
                break
        return brutas, abas
    except (LeituraRecusada, MemoryError):
        raise
    except Exception:
        raise LeituraRecusada(
            "Não foi possível ler a planilha. Abra no Excel, salve como .xlsx e envie de novo."
        ) from None
    finally:
        livro.close()


# --- csv / txt ------------------------------------------------------------------------------

def _decodificar(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("latin-1")


def separador(texto: str) -> str:
    """Separador pela primeira linha com conteúdo: o mais frequente entre ; , tab e |."""
    for linha in texto.splitlines():
        if linha.strip():
            contagem = {s: linha.count(s) for s in SEPARADORES}
            melhor = max(SEPARADORES, key=lambda s: contagem[s])
            empatados = [s for s in SEPARADORES if contagem[s] == contagem[melhor]]
            if contagem[melhor] == 0 or len(empatados) > 1:
                return ";"
            return melhor
    return ";"


def _ler_texto(conteudo: bytes) -> list[tuple[int, list[str]]]:
    texto = _decodificar(conteudo)
    if "\x00" in texto:
        raise LeituraRecusada("O arquivo não parece texto (.csv). Salve como .csv ou .xlsx e envie de novo.")
    leitor = csv.reader(io.StringIO(texto, newline=""), delimiter=separador(texto))
    brutas: list[tuple[int, list[str]]] = []
    inicio = 1
    contador = _Contador()
    try:
        for valores in leitor:
            numero, inicio = inicio, leitor.line_num + 1
            contador.somar(len(valores))
            valores = [v.strip() for v in valores]
            if not any(valores):
                continue
            brutas.append((numero, valores))
            if len(brutas) > LIMITE_LINHAS + 1:
                break
    except csv.Error:
        raise LeituraRecusada(
            "O arquivo .csv tem aspas sem fechar ou uma linha quebrada. Salve de novo pelo Excel e envie outra vez."
        ) from None
    return brutas


# --- cabeçalho e linhas ---------------------------------------------------------------------

def chave_cabecalho(nome: str) -> str:
    """Nome de coluna sem acento, sem caixa e com espaços simples (para comparar)."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", nome) if not unicodedata.combining(c))
    return " ".join(sem_acento.casefold().split())


def _montar(brutas: list[tuple[int, list[str]]], abas: list[str]) -> Planilha:
    if not brutas:
        raise LeituraRecusada("O arquivo não tem linhas. Confira se a planilha certa estava aberta ao salvar.")
    _, cabecalho = brutas[0]
    dados = brutas[1:]
    if len(dados) > LIMITE_LINHAS:
        raise LeituraRecusada(
            f"O arquivo passa de {LIMITE_LINHAS:,} linhas. Divida em partes menores e envie uma de cada vez.".replace(",", ".")
        )
    # Colunas que têm algo no cabeçalho ou em alguma linha (as vazias no fim são sobra do Excel).
    # Uma passada só pelas células (nunca colunas × linhas: uma linha larguíssima travaria a CPU).
    preenchidas = {i for i, valor in enumerate(cabecalho) if valor}
    for _, valores in dados:
        preenchidas.update(i for i, valor in enumerate(valores) if valor)
    usadas = sorted(preenchidas)
    if len(usadas) > LIMITE_COLUNAS:
        raise LeituraRecusada(f"O arquivo tem mais de {LIMITE_COLUNAS} colunas. Deixe só as colunas dos dados e envie de novo.")
    if not usadas:
        raise LeituraRecusada("O arquivo não tem colunas. Confira a primeira linha da planilha.")
    colunas: list[str] = []
    vistas: dict[str, str] = {}
    for i in usadas:
        nome = cabecalho[i] if i < len(cabecalho) else ""
        if not nome:
            raise LeituraRecusada(
                f"A coluna {_letra(i)} tem dados mas não tem nome na primeira linha. Dê um nome a ela ou apague a coluna."
            )
        chave = chave_cabecalho(nome)
        if chave in vistas:
            if vistas[chave] == nome:
                raise LeituraRecusada(f'A coluna "{nome}" aparece duas vezes. Deixe só uma e envie de novo.')
            raise LeituraRecusada(
                f'As colunas "{vistas[chave]}" e "{nome}" têm o mesmo nome. Renomeie uma delas e envie de novo.'
            )
        vistas[chave] = nome
        colunas.append(nome)
    linhas = [[v[i] if i < len(v) else "" for i in usadas] for _, v in dados]
    return Planilha(colunas=colunas, linhas=linhas, abas=abas, numeros_linha=[n for n, _ in dados])


def _letra(indice: int) -> str:
    """0 → A, 25 → Z, 26 → AA (nome da coluna como o Excel mostra)."""
    nome = ""
    n = indice + 1
    while n:
        n, resto = divmod(n - 1, 26)
        nome = chr(65 + resto) + nome
    return nome
