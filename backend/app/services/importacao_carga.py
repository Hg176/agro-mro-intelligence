"""Confirmar a carga (tudo ou nada) e ler o recibo. D03-A03/A04/A05/A07, D12.

Uma transação só, na ordem:

1. ``pg_advisory_xact_lock`` do espaço (duas cargas do mesmo espaço nunca se misturam);
2. arquivo travado (FOR UPDATE). Já confirmado: 409 com o carga_id existente (clique duplo e
   reenvio nunca repetem a escrita);
3. revalida TUDO do zero (mapeamento da última prévia + correções salvas). Linha com erro ou
   limite da demonstração: recibo ``blocked`` (só ele é gravado) e 422 ``carga_bloqueada``;
4. aplica (MD: upsert da posição, MD inteiro e propagação do LT; movimentos: append ou replace
   com fingerprint por linha), sobe ``workspaces.data_version``, fecha o recibo ``completed`` e
   marca o arquivo como confirmado. Um commit.

Falha no meio (exceção depois do recibo criado): rollback; numa transação NOVA grava o recibo
``failed`` com o tipo da exceção e responde 500 ``carga_falhou``. Se nem isso gravar: 500
``carga_nao_registrada`` e log ERROR. Nunca tenta de novo sozinho (D12: escrita incerta não tem
retry automático).

Regras da carga (decisões registradas no prompt da tarefa I, 04/12/2026):
- MD: ausente grava NULL (é a declaração nova do MD, não mantém o antigo). LT declarado vai para
  planning_parameters.lead_time_days com lead_time_source=master_data, a não ser que a origem
  atual seja customer_manual (prevalece). LT ausente não mexe no parâmetro e não cria 15.
  Parâmetro criado quando não existe, sem padrão de R nem de cenário. NS: sem valor e sem origem,
  grava service_level_source="default" (matriz V3; decisão do Hugo, 04/12/2026).
- Movimentos: posição inexistente nasce sem descrição e sem unidade ("sem dados mestres"). A
  direção vem dos códigos padrão (external_system "standard"); o ERP escolhido fica no arquivo.
- Demonstração (regra do Sander, 10/12/2026): o MD aceita até 10 linhas (item + local) no espaço
  depois da carga; mais que isso → bloqueada. Movimentos ficam livres, mas só valem para as
  posições que já estão no MD: as linhas dos outros itens são ignoradas (contadas no recibo em
  ``resumo.ignoradas_demonstracao``). Sem MD no espaço, ou sem nenhuma linha de item do MD →
  bloqueada (nada é apagado, nem no "substituir tudo"). Depois da carga gravada, o arquivo
  original da demonstração é apagado do disco (custo de disco e backup perto de zero; o recibo e
  os dados gravados ficam). Arquivo de plano pago continua guardado.
- Pedidos em aberto (D03-A06, CONTEXTO §9.4): acrescentar (o mesmo pedido não duplica; valor e
  fornecedor informados atualizam o existente) ou substituir tudo (a lista do arquivo vira a
  lista de pedidos em aberto do espaço: o que foi entregue some). Em qualquer plano, só valem
  pedidos de itens que estão no MD (decisão do Hugo, 15/12/2026: posição só com pedido não tem
  cálculo nenhum); os outros são ignorados e contados no recibo (``resumo.ignoradas_sem_md``).
  Sem MD no espaço, ou nenhuma linha de item do MD → bloqueada (nada é apagado). Pedido NÃO
  entra no saldo nem no cálculo: a carga não cria posição e não sobe ``data_version`` (a Visão
  geral e os casos do plano continuam valendo).
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo
from typing import Any

from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from app.models import (
    ImportFile,
    ImportLoad,
    Material,
    MaterialMasterData,
    Movement,
    PipelineOrder,
    PlanningParameter,
    Workspace,
)
from app.services.imagens_material import Armazenamento
from app.services.importacao import (
    LIMITE_ERROS,
    CACHE,
    UUID_PUBLICO,
    ErroImportacao,
    agora,
    arquivo_do_espaco,
    avaliar,
    carga_confirmada,
    correcoes_do_arquivo,
    planilha_do_arquivo,
)

LOG = logging.getLogger("agro_mro.importacao")

# Classe do advisory lock (1º inteiro) e o workspace (2º). A Visão geral usa outra classe.
TRAVA_IMPORTACAO = 7101
LIMITE_DEMONSTRACAO = 10
VERSAO_FINGERPRINT = "importacao-v1"
VERSAO_FINGERPRINT_PEDIDO = "pedido-v1"
MODOS_COM_SUBSTITUIR = ("movements", "pipeline")
CAMPOS_MD = ("registered_on", "initial_stock", "initial_stock_date", "opening_balance_timing", "final_stock",
             "final_stock_date", "maximum_stock", "average_price", "customer_abc", "xyz_criticality", "xyz_source",
             "purchasability", "purchasability_source", "lead_time_days")
_LOTE = 1000


def hoje_local(fuso: str) -> date:
    """O dia de hoje no fuso de apresentação (APP_DISPLAY_TIMEZONE): "atrasado" é entrega
    prevista antes deste dia."""
    return agora().astimezone(ZoneInfo(fuso)).date()


def travar_espaco(db: Session, classe: int, workspace_id: int) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:c, :w)"), {"c": classe, "w": workspace_id})


def fingerprint(workspace_id: int, sha_arquivo: str, numero_linha: int, v: dict[str, Any]) -> str:
    """Como movement_row_fingerprint do protótipo: uma linha do mesmo arquivo é o mesmo evento."""
    identidade = (f"{VERSAO_FINGERPRINT}|{workspace_id}|{sha_arquivo}|{numero_linha}|{v['code']}|{v['location']}|"
                  f"{v['occurred_on'].isoformat()}|{v['external_type']}|{v['quantity']}")
    return hashlib.sha256(identidade.encode()).hexdigest()


def fingerprint_pedido(workspace_id: int, v: dict[str, Any]) -> str:
    """Identidade do pedido (D03-A06): espaço, SKU, Local, data prevista, quantidade e número do
    pedido. Não depende do arquivo: o mesmo pedido em outra planilha é o mesmo pedido."""
    identidade = (f"{VERSAO_FINGERPRINT_PEDIDO}|{workspace_id}|{v['code']}|{v['location']}|"
                  f"{v['expected_on'].isoformat()}|{_decimal_texto(v['quantity'])}|{v['reference'] or ''}")
    return hashlib.sha256(identidade.encode()).hexdigest()


def _decimal_texto(valor: Decimal | None) -> str | None:
    if valor is None:
        return None
    texto = format(valor, "f")
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return "0" if texto in ("", "-0") else texto


# --- aplicação ----------------------------------------------------------------------------------

def _materiais(db: Session, workspace_id: int) -> dict[tuple[str, str], Material]:
    return {(m.code, m.location): m for m in db.scalars(select(Material).where(Material.workspace_id == workspace_id))}


def _posicoes_com_md(db: Session, workspace_id: int) -> set[tuple[str, str]]:
    """Posições (item + local) do espaço que têm linha no MD."""
    return set(db.execute(
        select(Material.code, Material.location)
        .join(MaterialMasterData, (MaterialMasterData.workspace_id == Material.workspace_id)
              & (MaterialMasterData.material_id == Material.id))
        .where(Material.workspace_id == workspace_id)).tuples())


def _regra_demonstracao(db: Session, carga: ImportLoad, workspace_id: int, dataset: str,
                        linhas: list) -> tuple[list, int]:
    """Aplica a regra da demonstração. Devolve as linhas que valem e quantas foram ignoradas."""
    com_md = _posicoes_com_md(db, workspace_id)
    if dataset == "master_data":
        novas = {(ln.valores["code"], ln.valores["location"]) for ln in linhas}
        if len(com_md | novas) > LIMITE_DEMONSTRACAO:
            raise _bloquear(db, carga, f"A demonstração aceita até {LIMITE_DEMONSTRACAO} linhas no MD (item + local). "
                                       "Nenhuma linha foi aplicada.", [], 0)
        return linhas, 0
    if not com_md:
        raise _bloquear(db, carga, "Na demonstração, importe primeiro o MD (até "
                                   f"{LIMITE_DEMONSTRACAO} linhas). Os movimentos só valem para os itens dele.",
                        [], 0)
    validas = [ln for ln in linhas if (ln.valores["code"], ln.valores["location"]) in com_md]
    if not validas:
        raise _bloquear(db, carga, "Nenhuma linha deste arquivo é de um item do MD da demonstração. "
                                   "Nada foi aplicado.", [], 0)
    return validas, len(linhas) - len(validas)


def _regra_pedidos(db: Session, carga: ImportLoad, workspace_id: int, linhas: list) -> tuple[list, int]:
    """Pedidos só valem para itens do MD. Devolve as linhas que valem e quantas foram ignoradas."""
    com_md = _posicoes_com_md(db, workspace_id)
    if not com_md:
        raise _bloquear(db, carga, "Importe primeiro os dados mestres. Pedidos só valem para os itens do MD.", [], 0)
    validas = [ln for ln in linhas if (ln.valores["code"], ln.valores["location"]) in com_md]
    if not validas:
        raise _bloquear(db, carga, "Nenhuma linha deste arquivo é de um item do MD. Nada foi aplicado.", [], 0)
    return validas, len(linhas) - len(validas)


def _aplicar_md(db: Session, workspace_id: int, linhas: list) -> tuple[int, int, set[int]]:
    materiais = _materiais(db, workspace_id)
    inseridas = atualizadas = 0
    novos: list[tuple[Material, dict]] = []
    tocados: list[tuple[Material, dict]] = []
    for linha in linhas:
        v = linha.valores
        m = materiais.get((v["code"], v["location"]))
        if m is None:
            m = Material(workspace_id=workspace_id, code=v["code"], location=v["location"])
            novos.append((m, v))
            inseridas += 1
        else:
            atualizadas += 1
        m.short_description, m.unit, m.unit_source = v["short_description"], v["unit"], v["unit_source"]
        tocados.append((m, v))
    db.add_all(m for m, _ in novos)
    db.flush()
    ids = [m.id for m, _ in tocados]
    mds = {r.material_id: r for r in db.scalars(select(MaterialMasterData).where(
        MaterialMasterData.workspace_id == workspace_id, MaterialMasterData.material_id.in_(ids)))}
    params = {r.material_id: r for r in db.scalars(select(PlanningParameter).where(
        PlanningParameter.workspace_id == workspace_id, PlanningParameter.material_id.in_(ids)))}
    for m, v in tocados:
        md = mds.get(m.id)
        if md is None:
            md = MaterialMasterData(workspace_id=workspace_id, material_id=m.id)
            db.add(md)
        for campo in CAMPOS_MD:
            setattr(md, campo, v[campo])
        p = params.get(m.id)
        if p is None:
            p = PlanningParameter(workspace_id=workspace_id, material_id=m.id)
            db.add(p)
        if p.service_level is None and p.service_level_source is None:
            # NS não vem no MD: origem "default" = matriz V3 (decisão do Hugo, 04/12/2026), visível
            # como padrão e trocável na tela de NS. NS gravado (com ou sem origem) não é tocado.
            p.service_level_source = "default"
        if v["lead_time_days"] is not None and p.lead_time_source != "customer_manual":
            p.lead_time_days, p.lead_time_source = v["lead_time_days"], "master_data"
        # σLT e R (colunas do MD desde 22/12/2026): informado vai para o parâmetro; vazio não mexe
        # (o cálculo usa o padrão: 5% do LT e 30 dias, app/services/regras_produto.py).
        if v.get("lead_time_std_dev") is not None:
            p.lead_time_std_dev = v["lead_time_std_dev"]
        if v.get("review_period_days") is not None:
            p.review_period_days = v["review_period_days"]
    db.flush()
    return inseridas, atualizadas, set(ids)


def _aplicar_movimentos(db: Session, arq: ImportFile, carga: ImportLoad, linhas: list,
                        substituir: bool) -> tuple[int, int, set[int]]:
    ws = arq.workspace_id
    if substituir:
        db.execute(delete(Movement).where(Movement.workspace_id == ws))
    materiais = _posicoes_para(db, ws, linhas)
    digitais = [fingerprint(ws, arq.sha256, ln.numero, ln.valores) for ln in linhas]
    existentes: set[str] = set()
    if not substituir:
        for i in range(0, len(digitais), _LOTE):
            existentes.update(db.scalars(select(Movement.fingerprint).where(
                Movement.workspace_id == ws, Movement.fingerprint.in_(digitais[i:i + _LOTE]))))
    registros = []
    tocados: set[int] = set()
    for ln, digital in zip(linhas, digitais, strict=True):
        v = ln.valores
        material_id = materiais[(v["code"], v["location"])].id
        tocados.add(material_id)
        if digital in existentes:
            continue
        registros.append({"workspace_id": ws, "material_id": material_id, "occurred_on": v["occurred_on"],
                          "direction": v["direction"], "quantity": v["quantity"], "unit_price": None,
                          "source": "importacao", "external_system": "standard", "external_type": v["external_type"],
                          "mapping_version": None, "fingerprint": digital, "import_load_id": carga.id})
    for i in range(0, len(registros), _LOTE):
        db.execute(Movement.__table__.insert(), registros[i:i + _LOTE])
    return len(registros), len(linhas) - len(registros), tocados


def _posicoes_para(db: Session, ws: int, linhas: list) -> dict[tuple[str, str], Material]:
    """Posições por SKU + Local. A que não existe nasce sem dados mestres (movimentos)."""
    materiais = _materiais(db, ws)
    novos = []
    for linha in linhas:
        chave = (linha.valores["code"], linha.valores["location"])
        if chave not in materiais:
            m = Material(workspace_id=ws, code=chave[0], location=chave[1],
                         short_description=None, unit=None, unit_source=None)
            materiais[chave] = m
            novos.append(m)
    db.add_all(novos)
    db.flush()
    return materiais


def _aplicar_pedidos(db: Session, ws: int, carga: ImportLoad, linhas: list,
                     substituir: bool) -> tuple[int, int, int, set[int]]:
    """(inseridos, atualizados, repetidos, posições tocadas). Repetido = mesmo pedido já gravado
    (ou repetido no arquivo) sem valor nem fornecedor novo para atualizar. As linhas já são só de
    itens do MD (``_regra_pedidos``): nenhuma posição nasce aqui."""
    if substituir:
        db.execute(delete(PipelineOrder).where(PipelineOrder.workspace_id == ws))
    materiais = _materiais(db, ws)
    digitais = [fingerprint_pedido(ws, ln.valores) for ln in linhas]
    existentes: dict[str, PipelineOrder] = {}
    for i in range(0, len(digitais), _LOTE):
        for p in db.scalars(select(PipelineOrder).where(
                PipelineOrder.workspace_id == ws, PipelineOrder.fingerprint.in_(digitais[i:i + _LOTE]))):
            existentes[p.fingerprint] = p
    novos: dict[str, dict[str, Any]] = {}
    inseridos = atualizados = repetidos = 0
    tocados: set[int] = set()
    for ln, digital in zip(linhas, digitais, strict=True):
        v = ln.valores
        material_id = materiais[(v["code"], v["location"])].id
        tocados.add(material_id)
        novo = novos.get(digital)
        if novo is not None:
            # Repetido no próprio arquivo: o valor e o fornecedor informados por último valem.
            novo.update({c: v[c] for c in ("supply_value", "supplier") if v[c] is not None})
            repetidos += 1
            continue
        gravado = existentes.get(digital)
        if gravado is None:
            novos[digital] = {"workspace_id": ws, "material_id": material_id, "expected_on": v["expected_on"],
                              "quantity": v["quantity"], "reference": v["reference"], "supplier": v["supplier"],
                              "supply_value": v["supply_value"], "fingerprint": digital, "import_load_id": carga.id}
            inseridos += 1
            continue
        mudou = False
        for campo in ("supply_value", "supplier"):
            if v[campo] is not None and v[campo] != getattr(gravado, campo):
                setattr(gravado, campo, v[campo])
                mudou = True
        if mudou:
            gravado.import_load_id = carga.id
            atualizados += 1
        else:
            repetidos += 1
    registros = list(novos.values())
    for i in range(0, len(registros), _LOTE):
        db.execute(PipelineOrder.__table__.insert(), registros[i:i + _LOTE])
    db.flush()
    return inseridos, atualizados, repetidos, tocados


def resumo_pedidos(db: Session, workspace_id: int, tocados: set[int], hoje: date) -> dict[str, Any]:
    """ResumoCarga dos pedidos: as posições tocadas e os pedidos em aberto delas, depois da carga."""
    base = resumo(db, workspace_id, tocados)
    pedidos = db.execute(
        select(PipelineOrder.expected_on, PipelineOrder.supply_value)
        .where(PipelineOrder.workspace_id == workspace_id, PipelineOrder.material_id.in_(list(tocados)))
    ).all() if tocados else []
    com_valor = [p.supply_value for p in pedidos if p.supply_value is not None]
    return {**base, "pedidos": len(pedidos),
            "valor_pedidos": _decimal_texto(sum(com_valor, Decimal(0))) if com_valor else None,
            "pedidos_sem_valor": len(pedidos) - len(com_valor),
            "pedidos_atrasados": sum(1 for p in pedidos if p.expected_on < hoje)}


def resumo(db: Session, workspace_id: int, tocados: set[int]) -> dict[str, Any]:
    """ResumoCarga das posições tocadas pela carga. Valor só com uma data final única."""
    linhas = db.execute(
        select(Material.location, MaterialMasterData.final_stock, MaterialMasterData.average_price,
               MaterialMasterData.final_stock_date)
        .select_from(Material)
        .outerjoin(MaterialMasterData, (MaterialMasterData.workspace_id == Material.workspace_id)
                   & (MaterialMasterData.material_id == Material.id))
        .where(Material.workspace_id == workspace_id, Material.id.in_(list(tocados)))
    ).all() if tocados else []
    locais = sorted({r.location for r in linhas})
    com_preco = [r for r in linhas if r.average_price is not None]
    valor = None
    if com_preco and all(r.final_stock is not None for r in com_preco) \
            and len({r.final_stock_date for r in com_preco}) == 1:
        valor = sum((r.final_stock * r.average_price for r in com_preco), Decimal(0))
    return {"posicoes": len(linhas), "locais": len(locais), "nomes_locais": locais,
            "valor_estoque": _decimal_texto(valor), "sem_preco": len(linhas) - len(com_preco)}


# --- confirmar ----------------------------------------------------------------------------------

def _recibo(arq: ImportFile, user_id: int, modo: str, versao: int, recebidas: int) -> ImportLoad:
    return ImportLoad(workspace_id=arq.workspace_id, public_id=str(uuid.uuid4()), arquivo_id=arq.id,
                      dataset=arq.dataset, modo=modo, estado="gravando", linhas_recebidas=recebidas,
                      inseridas=0, atualizadas=0, duplicadas=0, recusadas=0, enviado_por=user_id,
                      iniciado_em=agora(), data_version_antes=versao)


def _bloquear(db: Session, carga: ImportLoad, motivo: str, erros: list[dict], recusadas: int) -> ErroImportacao:
    carga.estado, carga.motivo, carga.erros, carga.recusadas = "blocked", motivo, erros[:LIMITE_ERROS], recusadas
    carga.terminado_em, carga.data_version_depois = agora(), carga.data_version_antes
    db.add(carga)
    db.commit()
    LOG.info("carga bloqueada", extra={"carga_id": carga.public_id, "dataset": carga.dataset,
                                       "linhas": carga.linhas_recebidas, "estado": "blocked"})
    return ErroImportacao(422, "carga_bloqueada", motivo, carga_id=carga.public_id, erros=erros[:LIMITE_ERROS])


def confirmar(db: Session, novo_db: Callable[[], Session], disco: Armazenamento, workspace_id: int, user_id: int,
              plan_state: str, arquivo_id: str, modo: str, fuso: str = "America/Cuiaba") -> str:
    """Devolve o carga_id (completed). Levanta ErroImportacao nos outros casos."""
    travar_espaco(db, TRAVA_IMPORTACAO, workspace_id)
    arq = arquivo_do_espaco(db, workspace_id, arquivo_id, travar=True)
    if arq.estado == "confirmado":
        raise ErroImportacao(409, "arquivo_ja_confirmado", "Este arquivo já foi confirmado. Veja a carga no histórico.",
                             carga_id=carga_confirmada(db, arq))
    if arq.estado == "recusado":
        raise ErroImportacao(409, "arquivo_recusado", arq.motivo_recusa or "Este arquivo foi recusado na leitura.")
    if modo == "replace" and arq.dataset not in MODOS_COM_SUBSTITUIR:
        raise ErroImportacao(422, "modo_invalido",
                             "Substituir tudo só existe para Movimentos e Pedidos em aberto. Use acrescentar.")
    if arq.mapeamento is None:
        raise ErroImportacao(409, "previa_ausente", "Gere a prévia antes de confirmar.")
    planilha = planilha_do_arquivo(disco, arq)
    linhas, previa = avaliar(arq.dataset, planilha, dict(arq.mapeamento), correcoes_do_arquivo(db, arq))
    if modo == "replace" and not linhas:
        oque = "os pedidos" if arq.dataset == "pipeline" else "os movimentos"
        raise ErroImportacao(422, "substituicao_vazia",
                             f"O arquivo não tem nenhuma linha para substituir {oque}. Nada foi apagado.")
    versao = db.scalar(select(Workspace.data_version).where(Workspace.id == workspace_id).with_for_update())
    carga = _recibo(arq, user_id, modo, versao, len(linhas))
    if previa["com_erro"]:
        erros = [e for e in previa["erros"] if not e["corrigido"]]
        raise _bloquear(db, carga, "Há linhas com erro; nenhuma foi aplicada. Corrija na prévia e confirme de novo.",
                        erros, previa["com_erro"])
    ignoradas = ignoradas_sem_md = 0
    if arq.dataset == "pipeline":
        linhas, ignoradas_sem_md = _regra_pedidos(db, carga, workspace_id, linhas)
    elif plan_state == "demonstracao":
        linhas, ignoradas = _regra_demonstracao(db, carga, workspace_id, arq.dataset, linhas)
    db.add(carga)
    db.flush()
    carga_id = carga.public_id
    try:
        if arq.dataset == "master_data":
            inseridas, atualizadas, tocados = _aplicar_md(db, workspace_id, linhas)
            duplicadas = 0
        elif arq.dataset == "pipeline":
            inseridas, atualizadas, duplicadas, tocados = _aplicar_pedidos(
                db, workspace_id, carga, linhas, modo == "replace")
        else:
            inseridas, duplicadas, tocados = _aplicar_movimentos(db, arq, carga, linhas, modo == "replace")
            atualizadas = 0
        if arq.dataset == "pipeline":
            # Pedido não entra no saldo nem no cálculo e não cria posição: a versão não muda.
            nova = versao
        else:
            nova = db.execute(update(Workspace).where(Workspace.id == workspace_id)
                              .values(data_version=Workspace.data_version + 1)
                              .returning(Workspace.data_version)).scalar_one()
        carga.resumo = (resumo_pedidos(db, workspace_id, tocados, hoje_local(fuso)) if arq.dataset == "pipeline"
                        else resumo(db, workspace_id, tocados))
        carga.estado, carga.inseridas, carga.atualizadas, carga.duplicadas = "completed", inseridas, atualizadas, duplicadas
        if ignoradas:
            carga.resumo["ignoradas_demonstracao"] = ignoradas
        if ignoradas_sem_md:
            carga.resumo["ignoradas_sem_md"] = ignoradas_sem_md
        carga.terminado_em, carga.data_version_depois = agora(), nova
        arq.estado = "confirmado"
        db.commit()
    except Exception as exc:
        db.rollback()
        _registrar_falha(novo_db, arq, user_id, modo, versao, len(linhas), carga_id, exc)
        raise ErroImportacao(500, "carga_falhou",
                             "A gravação falhou e nada foi aplicado. Confira o histórico antes de tentar de novo.",
                             carga_id=carga_id) from None
    if plan_state == "demonstracao":
        CACHE.descartar((arq.workspace_id, arq.public_id, arq.sha256))
        disco.apagar(arq.storage_key)
    LOG.info("carga concluída", extra={"carga_id": carga_id, "dataset": arq.dataset,
                                       "linhas": len(linhas), "estado": "completed"})
    return carga_id


def _registrar_falha(novo_db: Callable[[], Session], arq: ImportFile, user_id: int, modo: str, versao: int,
                     recebidas: int, carga_id: str, exc: Exception) -> None:
    tipo = type(exc).__name__
    LOG.warning("carga falhou", extra={"carga_id": carga_id, "dataset": arq.dataset, "linhas": recebidas,
                                       "estado": "failed", "erro_tipo": tipo})
    try:
        with novo_db() as outro:
            falha = ImportLoad(workspace_id=arq.workspace_id, public_id=carga_id, arquivo_id=arq.id,
                               dataset=arq.dataset, modo=modo, estado="failed", linhas_recebidas=recebidas,
                               inseridas=0, atualizadas=0, duplicadas=0, recusadas=0, enviado_por=user_id,
                               iniciado_em=agora(), terminado_em=agora(), data_version_antes=versao,
                               data_version_depois=versao,
                               motivo=f"Transação revertida ({tipo}). Nada foi aplicado.")
            outro.add(falha)
            outro.commit()
    except Exception:
        LOG.error("recibo da falha não gravado", extra={"carga_id": carga_id, "dataset": arq.dataset,
                                                         "estado": "not_persisted", "erro_tipo": tipo})
        raise ErroImportacao(500, "carga_nao_registrada",
                             "A gravação falhou e o registro da falha também. Confira o histórico antes de "
                             "tentar de novo.") from None


# --- leitura do recibo --------------------------------------------------------------------------

def progresso(db: Session, workspace_id: int, carga_id: str) -> dict[str, Any]:
    carga = db.scalars(select(ImportLoad).where(ImportLoad.workspace_id == workspace_id,
                                                ImportLoad.public_id == carga_id)).one_or_none() \
        if UUID_PUBLICO.fullmatch(carga_id or "") else None
    if carga is None:
        raise ErroImportacao(404, "carga_nao_encontrada", "Carga não encontrada.")
    estado = {"completed": "concluida", "gravando": "gravando"}.get(carga.estado, "falhou")
    return {"carga_id": carga.public_id, "estado": estado, "gravadas": carga.linhas_recebidas,
            "total": carga.linhas_recebidas, "percentual": "100" if estado != "gravando" else "0",
            "resumo": carga.resumo, "motivo": carga.motivo}
