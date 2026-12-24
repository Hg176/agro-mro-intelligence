"""Importação de planilhas: receber, reconhecer colunas, prévia, correções, confirmar e recibos.

Fluxo (D03, D10.1): o arquivo é lido e GUARDADO (inclusive quando a leitura recusa, D03-A01); a
prévia normaliza todas as linhas com o mapeamento e as correções, sem tocar materials/movements;
a confirmação (``confirmar``) revalida tudo do zero e aplica tudo ou nada, com recibo.

Isolamento: todo acesso a arquivo, correção, mapeamento e carga filtra pelo workspace da sessão.
Arquivo ou carga de outro espaço responde "não encontrado" (404), igual a inexistente. O cache
de planilha lida em memória tem o workspace na chave e só é consultado depois do banco confirmar
que o arquivo é do espaço.

Logs (agro_mro.importacao): arquivo_id, carga_id, dataset, linhas e estado. Nunca conteúdo de
célula, nome de material ou nome do arquivo.
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
import threading
import unicodedata
import uuid
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.importacao import campos as C
from app.importacao import leitor, leitura_isolada
from app.importacao.normalizar import LinhaNormalizada, normalizar, texto_exibicao
from app.models import (
    ImportColumnMapping,
    ImportFile,
    ImportFileCorrection,
    ImportLoad,
    Material,
    MaterialMasterData,
    User,
)
from app.core.limites import JanelaDeslizante
from app.models.importacao import ERPS
from app.services import cota
from app.services.imagens_material import Armazenamento, ArquivoIndisponivel

LOG = logging.getLogger("agro_mro.importacao")

PASTA = "importacoes"
LIMITE_ERROS = 100
LIMITE_HISTORICO = 20
# Correções guardadas por arquivo (cada uma relê a planilha inteira). Acima disso o certo é
# corrigir no ERP ou na planilha e enviar de novo.
LIMITE_CORRECOES = 1000
_EXTENSAO = re.compile(r"\.[a-z0-9]{1,8}")
UUID_PUBLICO = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
EXIBICAO_DIRECAO = {"IN": "Entrada", "OUT": "Saída"}
ABA_MODELO = {"master_data": "Dados mestres", "movements": "Movimentos", "pipeline": "Pedidos em aberto"}
ARQUIVO_MODELO = {"master_data": "modelo-dados-mestres.xlsx", "movements": "modelo-movimentos.xlsx",
                  "pipeline": "modelo-pedidos-em-aberto.xlsx"}
EXIBICAO_REFERENCIA = {"before_first_day": "antes", "after_first_day": "depois"}


class ErroImportacao(Exception):
    """Erro com status, código estável e mensagem humana (mais campos extras na resposta)."""

    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra

    def detalhe(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message,
                **{k: v for k, v in self.extra.items() if k != "retry_after"}}

    def cabecalhos(self) -> dict[str, str] | None:
        espera = self.extra.get("retry_after")
        return {"Retry-After": str(espera)} if espera is not None else None


def _nao_encontrado() -> ErroImportacao:
    return ErroImportacao(404, "arquivo_nao_encontrado", "Arquivo não encontrado.")


def iso_utc(valor: datetime | None) -> str | None:
    if valor is None:
        return None
    return valor.astimezone(UTC).isoformat().replace("+00:00", "Z")


def agora() -> datetime:
    return datetime.now(UTC)


def nome_curto(nome: str | None) -> str:
    """'Hugo dos Santos' → 'Hugo S.' (primeiro nome + inicial do último sobrenome)."""
    partes = (nome or "").split()
    if not partes:
        return "—"
    return partes[0] if len(partes) == 1 else f"{partes[0]} {partes[-1][0].upper()}."


def nome_original(nome: str | None) -> str:
    """Só o nome (sem pasta), sem caractere de controle, até 255. Fica só no banco."""
    base = re.split(r"[\\/]", nome or "")[-1]
    base = "".join(c for c in unicodedata.normalize("NFC", base) if unicodedata.category(c)[0] != "C").strip()
    return (base or "arquivo")[:255]


# --- cache da planilha lida (por processo) ------------------------------------------------------

class _CachePlanilhas:
    """Planilhas já lidas, por (workspace_id, public_id, sha256). Só é consultado depois de o
    banco confirmar o dono do arquivo.

    Teto por quantidade (``tamanho``) E por células somadas (``celulas``): cada célula é um texto
    em memória, e a API tem um processo só com memória limitada. A planilha mais recente fica
    sempre; as mais antigas saem até caber no teto."""

    def __init__(self, tamanho: int = 4, celulas: int = leitor.LIMITE_CELULAS) -> None:
        self.tamanho = tamanho
        self.celulas = celulas
        self._itens: OrderedDict[tuple[int, str, str], tuple[leitor.Planilha, int]] = OrderedDict()
        self._trava = threading.Lock()

    def obter(self, chave: tuple[int, str, str]) -> leitor.Planilha | None:
        with self._trava:
            item = self._itens.get(chave)
            if item is None:
                return None
            self._itens.move_to_end(chave)
            return item[0]

    def guardar(self, chave: tuple[int, str, str], planilha: leitor.Planilha) -> None:
        celulas = len(planilha.colunas) * (len(planilha.linhas) + 1)
        with self._trava:
            self._itens[chave] = (planilha, celulas)
            self._itens.move_to_end(chave)
            while len(self._itens) > 1 and (
                len(self._itens) > self.tamanho or sum(c for _, c in self._itens.values()) > self.celulas
            ):
                self._itens.popitem(last=False)

    def limpar(self) -> None:
        with self._trava:
            self._itens.clear()

    def descartar(self, chave: tuple[int, str, str]) -> None:
        with self._trava:
            self._itens.pop(chave, None)


CACHE = _CachePlanilhas()


# --- freios contra abuso (um processo só: ver app/core/limites.py) ------------------------------

# Por usuário. O Nginx tem outro limite, por IP.
ENVIOS_POR_MINUTO = JanelaDeslizante(10, 60)
ENVIOS_POR_HORA = JanelaDeslizante(60, 3600)
OPERACOES_POR_MINUTO = JanelaDeslizante(60, 60)  # prévia, correção e confirmação
# Recusas em série do mesmo usuário (arquivo recusado, grande demais ou limite estourado): a
# partir de RECUSAS_ALERTA em 10 minutos, cada nova vira um aviso no log (WARNING), sem conteúdo.
RECUSAS = JanelaDeslizante(10_000, 600)
RECUSAS_ALERTA = 5

# Trabalho pesado (ler a planilha, normalizar todas as linhas, gravar a carga): UM de cada vez
# no processo inteiro. Cada um pode ocupar ~300 MB e a API tem 1 GB; em fila, nunca somam.
_PESADO = threading.BoundedSemaphore(1)
ESPERA_PESADO_SEGUNDOS = 20.0


def _muitas(segundos: int) -> ErroImportacao:
    minutos = max(1, round(segundos / 60))
    quando = "1 minuto" if minutos == 1 else f"{minutos} minutos"
    return ErroImportacao(429, "muitas_tentativas",
                          f"Muitos envios em pouco tempo. Espere {quando} e tente de novo.", retry_after=segundos)


def registrar_recusa(workspace_id: int, user_id: int, motivo: str) -> None:
    """``motivo`` é um código curto (nunca conteúdo do arquivo)."""
    total = RECUSAS.contar(user_id)
    extra = {"user_id": user_id, "workspace_id": workspace_id, "estado": motivo, "quantidade": total}
    if total >= RECUSAS_ALERTA:
        LOG.warning("recusas em série na importação", extra=extra)
    else:
        LOG.info("importação recusada", extra=extra)


def conferir_envio(workspace_id: int, user_id: int) -> None:
    for janela in (ENVIOS_POR_MINUTO, ENVIOS_POR_HORA):
        espera = janela.tentar(user_id)
        if espera is not None:
            registrar_recusa(workspace_id, user_id, "limite_envios")
            raise _muitas(espera)


def conferir_operacao(workspace_id: int, user_id: int) -> None:
    espera = OPERACOES_POR_MINUTO.tentar(user_id)
    if espera is not None:
        registrar_recusa(workspace_id, user_id, "limite_operacoes")
        raise _muitas(espera)


@contextmanager
def trabalho_pesado() -> Iterator[None]:
    if not _PESADO.acquire(timeout=ESPERA_PESADO_SEGUNDOS):
        raise ErroImportacao(429, "importacao_ocupada",
                             "Outra planilha está sendo processada agora. Tente de novo em um minuto.",
                             retry_after=60)
    try:
        yield
    finally:
        _PESADO.release()


def zerar_limites() -> None:
    """Para os testes."""
    for janela in (ENVIOS_POR_MINUTO, ENVIOS_POR_HORA, OPERACOES_POR_MINUTO, RECUSAS):
        janela.limpar()


# --- arquivo ------------------------------------------------------------------------------------

def arquivo_do_espaco(db: Session, workspace_id: int, arquivo_id: str, *, travar: bool = False) -> ImportFile:
    if not UUID_PUBLICO.fullmatch(arquivo_id or ""):
        raise _nao_encontrado()
    consulta = select(ImportFile).where(ImportFile.workspace_id == workspace_id, ImportFile.public_id == arquivo_id)
    if travar:
        consulta = consulta.with_for_update()
    arq = db.scalars(consulta).one_or_none()
    if arq is None:
        raise _nao_encontrado()
    return arq


def planilha_do_arquivo(disco: Armazenamento, arq: ImportFile) -> leitor.Planilha:
    chave = (arq.workspace_id, arq.public_id, arq.sha256)
    guardada = CACHE.obter(chave)
    if guardada is not None:
        return guardada
    try:
        dados = disco.ler(arq.storage_key)
    except ArquivoIndisponivel:
        raise ErroImportacao(409, "arquivo_indisponivel",
                             "O arquivo guardado não está disponível. Envie a planilha de novo.") from None
    if hashlib.sha256(dados).hexdigest() != arq.sha256:
        raise ErroImportacao(409, "arquivo_indisponivel",
                             "O arquivo guardado não confere com o recebido. Envie a planilha de novo.")
    try:
        planilha = leitura_isolada.ler(arq.storage_key, dados)
    except leitor.LeituraRecusada as exc:
        # Já foi lido no envio; aqui só recusa se o teto da leitura isolada mudou ou estourou.
        raise ErroImportacao(409, "arquivo_recusado", exc.motivo) from None
    CACHE.guardar(chave, planilha)
    return planilha


def receber(db: Session, disco: Armazenamento, workspace_id: int, user_id: int, nome: str | None,
            dados: bytes, dataset: str, erp: str, limite_bytes: int | None = None) -> dict[str, Any]:
    """``limite_bytes``: cota do espaço (fotos + planilhas, app/services/cota.py); None = sem conferir."""
    if dataset not in C.DATASETS:
        raise ErroImportacao(422, "dataset_invalido", "Escolha Dados mestres, Movimentos ou Pedidos em aberto.")
    if erp not in ERPS:
        raise ErroImportacao(422, "erp_invalido", "Escolha o sistema de origem: SAP, TOTVS, Senior ou outro.")
    if limite_bytes is not None:
        try:
            cota.conferir(db, workspace_id, limite_bytes, len(dados))
        except cota.CotaCheia as exc:
            db.rollback()
            registrar_recusa(workspace_id, user_id, "cota_cheia")
            raise ErroImportacao(409, "cota_cheia", exc.mensagem) from None
    original = nome_original(nome)
    try:
        planilha: leitor.Planilha | None = leitura_isolada.ler(original, dados)
        motivo = None
    except leitor.ArquivoGrande:
        registrar_recusa(workspace_id, user_id, "arquivo_grande")
        raise ErroImportacao(413, "arquivo_grande", leitor.ArquivoGrande().motivo) from None
    except leitor.LeituraRecusada as exc:
        planilha, motivo = None, exc.motivo

    public_id = str(uuid.uuid4())
    ext = leitor.extensao(original)
    chave = f"{PASTA}/{workspace_id}/{public_id}{ext if _EXTENSAO.fullmatch(ext) else ''}"
    sha = hashlib.sha256(dados).hexdigest()
    disco.gravar_temporario(chave, dados)
    try:
        arq = ImportFile(
            workspace_id=workspace_id, public_id=public_id, dataset=dataset, erp=erp, original_name=original,
            storage_key=chave, size_bytes=len(dados), sha256=sha,
            abas=planilha.abas if planilha else None, colunas=planilha.colunas if planilha else None,
            total_linhas=len(planilha.linhas) if planilha else None,
            estado="lido" if planilha else "recusado", motivo_recusa=motivo, enviado_por=user_id,
        )
        db.add(arq)
        db.commit()
    except Exception:
        db.rollback()
        disco.apagar(chave, temporario=True)
        raise
    disco.efetivar(chave)
    LOG.info("arquivo recebido", extra={"arquivo_id": public_id, "dataset": dataset,
                                        "linhas": arq.total_linhas, "estado": arq.estado})
    if planilha is None:
        registrar_recusa(workspace_id, user_id, "arquivo_recusado")
        raise ErroImportacao(422, "arquivo_recusado", motivo or "Arquivo recusado.", arquivo_id=public_id)
    CACHE.guardar((workspace_id, public_id, sha), planilha)
    return {"arquivo_id": public_id, "nome": original, "tamanho_bytes": len(dados),
            "linhas": len(planilha.linhas), "abas": planilha.abas}


def limpar_recusados(db: Session, disco: Armazenamento, dias: int, *, apagar: bool,
                     quando: datetime | None = None) -> list[dict[str, Any]]:
    """Arquivos recusados na leitura há mais de ``dias``: lista ou apaga (arquivo + registro).

    Etapa 3 da segurança da importação (24/12/2026). Arquivo recusado nunca vira carga (não tem
    recibo, correção nem mapeamento), então apagar o registro não perde histórico; ele só ocupava
    disco, backup e cota do espaço. Apaga o arquivo antes do registro: se o registro falhar, sobra
    um registro sem arquivo, inofensivo (recusado nunca é relido). Um por vez, cada um no seu commit.
    Devolve id público, espaço, tamanho e data (nunca o nome do arquivo).
    """
    if dias <= 0:
        return []
    limite = (quando or agora()) - timedelta(days=dias)
    velhos = db.scalars(select(ImportFile).where(ImportFile.estado == "recusado", ImportFile.created_at < limite)
                        .order_by(ImportFile.id)).all()
    saida = [{"arquivo_id": a.public_id, "workspace_id": a.workspace_id, "tamanho_bytes": a.size_bytes,
              "enviado_em": iso_utc(a.created_at)} for a in velhos]
    if not apagar:
        db.rollback()
        return saida
    for arq in velhos:
        disco.apagar(arq.storage_key)
        db.delete(arq)
        db.commit()
        LOG.info("arquivo recusado apagado", extra={"arquivo_id": arq.public_id, "estado": "recusado_apagado"})
    return saida


def carga_confirmada(db: Session, arq: ImportFile) -> str | None:
    return db.scalar(select(ImportLoad.public_id).where(
        ImportLoad.workspace_id == arq.workspace_id, ImportLoad.arquivo_id == arq.id,
        ImportLoad.estado == "completed"))


def _exigir_lido(db: Session, arq: ImportFile) -> None:
    if arq.estado == "recusado":
        raise ErroImportacao(409, "arquivo_recusado", arq.motivo_recusa or "Este arquivo foi recusado na leitura.")
    if arq.estado == "confirmado":
        raise ErroImportacao(409, "arquivo_ja_confirmado", "Este arquivo já foi confirmado. Veja a carga no histórico.",
                             carga_id=carga_confirmada(db, arq))


# --- colunas ------------------------------------------------------------------------------------

def _mapeamento_lembrado(db: Session, workspace_id: int, dataset: str, erp: str) -> ImportColumnMapping | None:
    return db.scalars(select(ImportColumnMapping).where(
        ImportColumnMapping.workspace_id == workspace_id, ImportColumnMapping.dataset == dataset,
        ImportColumnMapping.erp == erp)).one_or_none()


def _exemplo(dataset: str, planilha: leitor.Planilha, campo_id: str, coluna: str | None) -> str | None:
    if coluna is None or not planilha.linhas:
        return None
    bruto = planilha.linhas[0][planilha.colunas.index(coluna)]
    linha = normalizar(dataset, [(planilha.numeros_linha[0], {campo_id: bruto})])[0]
    if any(e.campo == campo_id for e in linha.erros):
        return bruto or None
    valor = linha.valores.get(campo_id)
    if campo_id == "direction":
        return EXIBICAO_DIRECAO.get(valor, bruto or None)
    if campo_id == "opening_balance_timing":
        return EXIBICAO_REFERENCIA.get(valor)
    if campo_id in ("occurred_day", "occurred_month", "occurred_year"):
        return bruto or None
    if campo_id in ("xyz_criticality", "purchasability") and not bruto.strip():
        return None  # o padrão (X, 3) não é exemplo do arquivo
    return texto_exibicao(valor) if valor is not None else None


def colunas(db: Session, disco: Armazenamento, workspace_id: int, arquivo_id: str) -> dict[str, Any]:
    arq = arquivo_do_espaco(db, workspace_id, arquivo_id)
    if arq.estado == "recusado":
        _exigir_lido(db, arq)
    planilha = planilha_do_arquivo(disco, arq)
    automatico = C.reconhecer(arq.dataset, planilha.colunas)
    lembrado = _mapeamento_lembrado(db, workspace_id, arq.dataset, arq.erp)
    salvo = dict(lembrado.mapeamento) if lembrado else {}
    campos = []
    for campo_ in C.campos(arq.dataset):
        coluna, confianca = automatico[campo_.id]
        if salvo.get(campo_.id) in planilha.colunas:
            coluna, confianca = salvo[campo_.id], "alta"
        campos.append({"campo": campo_.id, "nome": campo_.nome, "obrigatorio": campo_.obrigatorio,
                       "detalhe": campo_.detalhe, "coluna": coluna,
                       "exemplo": _exemplo(arq.dataset, planilha, campo_.id, coluna), "confianca": confianca})
    return {
        "lembrado": {"erp": lembrado.erp, "carga_em": iso_utc(lembrado.updated_at)} if lembrado else None,
        "campos_ligados": sum(c["coluna"] is not None for c in campos),
        "total_campos": len(campos),
        "campos": campos,
        "colunas_do_arquivo": list(planilha.colunas),
    }


# --- mapeamento e prévia ------------------------------------------------------------------------

def validar_mapeamento(dataset: str, colunas_arquivo: list[str], mapeamento: dict[str, Any]) -> dict[str, str | None]:
    ids = {c.id for c in C.campos(dataset)}
    for campo_id in mapeamento:
        if campo_id not in ids:
            raise ErroImportacao(422, "campo_desconhecido", "Há um campo que não existe nesta carga.", campo=campo_id)
    resultado: dict[str, str | None] = {}
    for campo_ in C.campos(dataset):
        coluna = mapeamento.get(campo_.id)
        if coluna is not None and not isinstance(coluna, str):
            raise ErroImportacao(422, "coluna_inexistente", f"Escolha uma coluna do arquivo para {campo_.nome}.",
                                 campo=campo_.id)
        coluna = coluna or None
        if coluna is not None and coluna not in colunas_arquivo:
            raise ErroImportacao(422, "coluna_inexistente",
                                 f"A coluna escolhida para {campo_.nome} não está no arquivo.", campo=campo_.id)
        resultado[campo_.id] = coluna
    for campo_ in C.campos(dataset):
        if not campo_.obrigatorio or resultado[campo_.id] is not None:
            continue
        if campo_.id == "occurred_on" and all(resultado.get(p) for p in C.PARTES_DATA):
            continue
        raise ErroImportacao(422, "campo_obrigatorio_sem_coluna",
                             f"Ligue uma coluna ao campo {campo_.nome} (obrigatório).", campo=campo_.id)
    return resultado


def correcoes_do_arquivo(db: Session, arq: ImportFile) -> dict[tuple[int, str], str]:
    return {(c.linha, c.campo): c.valor for c in db.scalars(select(ImportFileCorrection).where(
        ImportFileCorrection.workspace_id == arq.workspace_id, ImportFileCorrection.arquivo_id == arq.id))}


def linhas_brutas(planilha: leitor.Planilha, mapeamento: dict[str, str | None],
                  correcoes: dict[tuple[int, str], str]) -> Iterator[tuple[int, dict[str, str]]]:
    indices = {campo_id: planilha.colunas.index(col) for campo_id, col in mapeamento.items() if col is not None}
    por_linha: dict[int, dict[str, str]] = {}
    for (linha, campo_id), valor in correcoes.items():
        por_linha.setdefault(linha, {})[campo_id] = valor
    for numero, valores in zip(planilha.numeros_linha, planilha.linhas, strict=True):
        bruto = {campo_id: valores[i] for campo_id, i in indices.items()}
        if numero in por_linha:
            bruto.update(por_linha[numero])
            # Corrigir "Data" vale mesmo quando o arquivo usa Dia, Mês e Ano.
            if (por_linha[numero].get("occurred_on") or "").strip():
                for parte in C.PARTES_DATA:
                    bruto.pop(parte, None)
        yield numero, bruto


def _erro_api(dataset: str, e: Any, linha: int, *, corrigido: bool = False, valor: str | None = None) -> dict[str, Any]:
    campo_ = C.campo(dataset, e.campo)
    return {"linha": linha, "campo": e.campo, "coluna": campo_.nome if campo_ else e.campo,
            "valor": valor if corrigido else e.valor, "motivo": e.motivo, "corrigido": corrigido}


def avaliar(dataset: str, planilha: leitor.Planilha, mapeamento: dict[str, str | None],
            correcoes: dict[tuple[int, str], str]) -> tuple[list[LinhaNormalizada], dict[str, Any]]:
    """Normaliza tudo e monta a prévia (PreviaImportacao). Nada é gravado."""
    linhas = normalizar(dataset, linhas_brutas(planilha, mapeamento, correcoes))
    erros = [_erro_api(dataset, e, ln.numero) for ln in linhas for e in ln.erros]
    if correcoes:
        # Erros que sumiram por causa de uma correção: o mesmo (linha, campo) dava erro sem as
        # correções e não dá mais. Voltam com corrigido=true (o front mostra como resolvido).
        atuais = {(e["linha"], e["campo"]) for e in erros}
        base = normalizar(dataset, linhas_brutas(planilha, mapeamento, {}))
        for ln in base:
            for e in ln.erros:
                chave = (ln.numero, e.campo)
                if chave in correcoes and chave not in atuais:
                    erros.append(_erro_api(dataset, e, ln.numero, corrigido=True, valor=correcoes[chave] or None))
        erros.sort(key=lambda e: e["linha"])
    com_erro = sum(1 for ln in linhas if ln.erros)
    resultado = {"linhas_lidas": len(linhas), "prontas": len(linhas) - com_erro, "com_erro": com_erro,
                 "erros": erros[:LIMITE_ERROS]}
    if dataset == "master_data":
        # Aviso (não é erro): sem Data inicial do saldo, o cálculo usa a data do movimento mais antigo
        # do espaço (decisão do Sander, 22/12/2026, app/services/regras_produto.py).
        resultado["sem_data_inicial"] = sum(
            1 for ln in linhas if not ln.erros and ln.valores.get("initial_stock_date") is None
            and ln.valores.get("final_stock_date") is not None)
    return linhas, resultado


def previa(db: Session, disco: Armazenamento, workspace_id: int, user_id: int, arquivo_id: str,
           mapeamento: dict[str, Any], lembrar: bool) -> dict[str, Any]:
    arq = arquivo_do_espaco(db, workspace_id, arquivo_id, travar=True)
    _exigir_lido(db, arq)
    planilha = planilha_do_arquivo(disco, arq)
    valido = validar_mapeamento(arq.dataset, planilha.colunas, mapeamento)
    _, resultado = avaliar(arq.dataset, planilha, valido, correcoes_do_arquivo(db, arq))
    arq.mapeamento = valido
    if lembrar:
        salvar = {k: v for k, v in valido.items() if v is not None}
        db.execute(insert(ImportColumnMapping).values(
            workspace_id=workspace_id, dataset=arq.dataset, erp=arq.erp, mapeamento=salvar, atualizado_por=user_id,
        ).on_conflict_do_update(
            index_elements=["workspace_id", "dataset", "erp"],
            set_={"mapeamento": salvar, "atualizado_por": user_id, "updated_at": func.now()},
        ))
    db.commit()
    LOG.info("prévia", extra={"arquivo_id": arq.public_id, "dataset": arq.dataset,
                              "linhas": resultado["linhas_lidas"], "estado": "previa"})
    return resultado


def corrigir(db: Session, disco: Armazenamento, workspace_id: int, user_id: int, arquivo_id: str,
             linha: int, campo_id: str, valor: str) -> dict[str, Any]:
    arq = arquivo_do_espaco(db, workspace_id, arquivo_id, travar=True)
    _exigir_lido(db, arq)
    if arq.mapeamento is None:
        raise ErroImportacao(409, "previa_ausente", "Gere a prévia antes de corrigir uma linha.")
    planilha = planilha_do_arquivo(disco, arq)
    if C.campo(arq.dataset, campo_id) is None:
        raise ErroImportacao(422, "campo_inexistente", "Esse campo não existe nesta carga.", campo=campo_id)
    if linha not in set(planilha.numeros_linha):
        raise ErroImportacao(422, "linha_inexistente", "Essa linha não existe no arquivo.", linha=linha)
    existentes = correcoes_do_arquivo(db, arq)
    if (linha, campo_id) not in existentes and len(existentes) >= LIMITE_CORRECOES:
        raise ErroImportacao(422, "correcoes_demais",
                             f"Este arquivo já tem {LIMITE_CORRECOES:,} correções. Corrija na planilha ou no ERP e "
                             "envie o arquivo de novo.".replace(",", "."))
    db.execute(insert(ImportFileCorrection).values(
        workspace_id=workspace_id, arquivo_id=arq.id, linha=linha, campo=campo_id, valor=valor,
        corrigido_por=user_id,
    ).on_conflict_do_update(
        index_elements=["workspace_id", "arquivo_id", "linha", "campo"],
        set_={"valor": valor, "corrigido_por": user_id, "updated_at": func.now()},
    ))
    db.flush()
    _, resultado = avaliar(arq.dataset, planilha, dict(arq.mapeamento), correcoes_do_arquivo(db, arq))
    db.commit()
    LOG.info("correção", extra={"arquivo_id": arq.public_id, "dataset": arq.dataset,
                                "linhas": resultado["linhas_lidas"], "estado": "correcao"})
    return resultado


# --- painel e modelo ----------------------------------------------------------------------------

def painel(db: Session, workspace_id: int) -> dict[str, Any]:
    tem_md = db.scalar(select(func.count()).select_from(MaterialMasterData)
                       .where(MaterialMasterData.workspace_id == workspace_id)) or 0
    posicoes = db.scalar(select(func.count()).select_from(Material).where(Material.workspace_id == workspace_id)) or 0
    cargas = db.execute(
        select(ImportLoad, ImportFile.original_name, User.name)
        .join(ImportFile, (ImportFile.workspace_id == ImportLoad.workspace_id) & (ImportFile.id == ImportLoad.arquivo_id))
        .join(User, User.id == ImportLoad.enviado_por)
        .where(ImportLoad.workspace_id == workspace_id, ImportLoad.estado != "gravando")
        .order_by(ImportLoad.iniciado_em.desc(), ImportLoad.id.desc())
        .limit(LIMITE_HISTORICO)
    ).all()
    return {
        "conclusao": None if tem_md else {"tipo": "comecar_pelos_dados_mestres", "valores": {"minutos_estimados": None}},
        "abas": [{"dataset": "master_data", "disponivel": True}, {"dataset": "movements", "disponivel": True},
                 {"dataset": "pipeline", "disponivel": True}],
        "posicoes_atuais": posicoes or None,
        "historico": [{"id": c.public_id, "dataset": c.dataset, "arquivo": nome, "modo": c.modo, "status": c.estado,
                       "linhas": c.linhas_recebidas, "recebida_em": iso_utc(c.iniciado_em), "por": nome_curto(autor)}
                      for c, nome, autor in cargas],
    }


def modelo(dataset: str) -> bytes:
    """Planilha modelo: cabeçalho com os nomes da tela e a aba "Como preencher". Sem dado."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    if dataset not in C.DATASETS:
        raise ErroImportacao(422, "dataset_invalido", "Escolha Dados mestres, Movimentos ou Pedidos em aberto.")
    lista = [c for c in C.campos(dataset) if c.id not in C.PARTES_DATA]
    livro = Workbook()
    dados = livro.active
    dados.title = ABA_MODELO[dataset]
    dados.append([c.nome for c in lista])
    for celula in dados[1]:
        celula.font = Font(bold=True)
    guia = livro.create_sheet("Como preencher")
    guia.append(["Campo", "Obrigatório", "Formato"])
    for celula in guia[1]:
        celula.font = Font(bold=True)
    for c in C.campos(dataset):
        obrigatorio = "Sim" if c.obrigatorio else "Não"
        if c.detalhe:
            obrigatorio += f" ({c.detalhe})"
        guia.append([c.nome, obrigatorio, c.formato])
    for aba in (dados, guia):
        for coluna in aba.columns:
            aba.column_dimensions[coluna[0].column_letter].width = max(14, *(len(str(x.value or "")) + 2 for x in coluna))
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()
