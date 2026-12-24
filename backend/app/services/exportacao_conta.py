"""Cópia dos dados do espaço (LGPD, portabilidade): um .zip com uma planilha CSV por assunto.

- CSV separado por ";" e em UTF-8 com BOM: abre direto no Excel em português.
- Decimais com vírgula; datas em ISO (AAAA-MM-DD e AAAA-MM-DDTHH:MM:SS+00:00, UTC).
- Texto que começa com = + - @, tab ou CR leva um apóstrofo (nunca vira fórmula; ``texto_seguro``).
- Tabelas com ``material_id`` ganham as colunas ``sku`` e ``local`` (o id sozinho não diz nada).
- Toda consulta filtra pelo workspace da sessão. Linhas lidas aos poucos (``yield_per``) e o .zip
  vai para um arquivo temporário (memória só até 16 MB): um espaço grande não derruba a API.
- ``acessos.csv``: os registros de acesso da própria pessoa (só dela, mesmo se o espaço tiver mais gente).
- ``dias_de_uso.csv``: os dias em que a pessoa usou o sistema (tela Uso do painel), só dela.
- Fora da cópia (``FORA_DA_COPIA``): o que é cálculo refeito sozinho ou controle interno. Fotos
  vão só como lista (nome, tamanho, data), sem o arquivo da imagem.
Um teste falha se aparecer tabela nova de espaço sem estar na cópia ou em ``FORA_DA_COPIA``.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from tempfile import SpooledTemporaryFile
from typing import IO, Any

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from app.api.visao_geral import texto_seguro
from app.db.base import Base
from app.models import AccessRecord, Material, UsageDay, User, Workspace

# arquivo no .zip → tabela
NA_COPIA: dict[str, str] = {
    "materiais.csv": "materials",
    "dados_mestres.csv": "material_master_data",
    "parametros_planejamento.csv": "planning_parameters",
    "movimentos.csv": "movements",
    "pedidos_em_aberto.csv": "pipeline_orders",
    "nivel_servico_matrizes.csv": "service_level_matrices",
    "nivel_servico_casos.csv": "service_level_rules",
    "nivel_servico_alteracoes.csv": "service_level_changes",
    "casos_controle_acoes.csv": "control_case_preferences",
    "academia_aulas_concluidas.csv": "lesson_completions",
    "avisos_sino.csv": "notifications",
    "avisos_sino_alertas_desligados.csv": "notification_preferences",
    "suporte_chamados.csv": "support_tickets",
    "suporte_mensagens.csv": "support_messages",
    "assinaturas.csv": "subscriptions",
    "faturas.csv": "subscription_invoices",
    "planejamento_casos.csv": "planning_cases",
    "planejamento_historico.csv": "planning_events",
    "planejamento_excel_emitidos.csv": "planning_export_batches",
    "importacao_cargas.csv": "import_loads",
    "importacao_arquivos.csv": "import_files",
    "importacao_correcoes.csv": "import_file_corrections",
    "importacao_colunas_lembradas.csv": "import_column_mappings",
    "fotos_lista.csv": "material_images",
}
FORA_DA_COPIA: dict[str, str] = {
    "calculo_fila": "controle interno da fila de cálculo",
    "visao_geral_leituras": "resultado de cálculo, refeito a partir dos dados exportados",
    "posicao_classes": "resultado de cálculo (classes por posição), refeito a partir dos dados exportados",
    "alert_states": "resultado de cálculo (posições em cada alerta), refeito a partir dos dados exportados",
    "user_sessions": "sessões de login (controle de segurança)",
    "workspace_members": "vínculo interno de papel; o papel vai em conta.csv",
}
COLUNAS_FORA = {"workspace_id", "storage_key", "thumb_key"}

LEIA_ME = """Cópia dos seus dados no Agro MRO Intelligence
=============================================

Gerada em {gerado_em} (UTC) para a conta de {nome}.

- Cada arquivo .csv é uma planilha. Abre no Excel (separador ";", texto em UTF-8).
- Datas e horas em UTC, no formato AAAA-MM-DD.
- As colunas "sku" e "local" identificam o material em cada linha. Os códigos podem ter zeros à
  esquerda (000123): para não perder os zeros no Excel, abra por Dados > De Texto/CSV e marque
  essas colunas como Texto.
- Texto que começava com = + - ou @ ganhou um apóstrofo na frente, para não virar fórmula.
- As fotos vão como lista (fotos_lista.csv), sem a imagem. Peça as imagens ao suporte se precisar.
- acessos.csv traz a data, a hora e o endereço de internet (IP) dos seus acessos nos últimos 6 meses.
- dias_de_uso.csv traz os dias em que você usou o sistema (sem hora e sem tela), dos últimos 13 meses.
- Resultados de cálculo (Visão geral) não vão: o sistema refaz a partir destes dados.
"""


def _valor(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "sim" if v else "não"
    if isinstance(v, Decimal):
        return format(v, "f").replace(".", ",")
    if isinstance(v, float):
        return repr(v).replace(".", ",")
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, dict | list):
        return texto_seguro(json.dumps(v, ensure_ascii=False, default=str))
    return texto_seguro(v) if isinstance(v, str) else v


def _escrever_csv(zipado: zipfile.ZipFile, nome: str, cabecalho: list[str], linhas: Iterable[Iterable[Any]]) -> int:
    total = 0
    with zipado.open(nome, "w") as bruto:
        texto = io.TextIOWrapper(bruto, encoding="utf-8-sig", newline="")
        escritor = csv.writer(texto, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        escritor.writerow(cabecalho)
        for linha in linhas:
            escritor.writerow([_valor(v) for v in linha])
            total += 1
        texto.flush()
        texto.detach()
    return total


def _tabela(db: Session, zipado: zipfile.ZipFile, nome: str, tabela: Table, workspace_id: int) -> int:
    colunas = [c for c in tabela.c if c.name not in COLUNAS_FORA]
    extras: list[Any] = []
    consulta = select(*colunas).where(tabela.c.workspace_id == workspace_id)
    if "material_id" in tabela.c:
        consulta = (select(*colunas, Material.code, Material.location)
                    .outerjoin(Material, (Material.id == tabela.c.material_id)
                               & (Material.workspace_id == workspace_id))
                    .where(tabela.c.workspace_id == workspace_id))
        extras = ["sku", "local"]
    consulta = consulta.order_by(tabela.c.id) if "id" in tabela.c else consulta
    cabecalho = [c.name for c in colunas] + extras
    return _escrever_csv(zipado, nome, cabecalho, db.execute(consulta.execution_options(yield_per=2000)))


def gerar(db: Session, *, user_id: int, workspace_id: int, papel: str, agora: datetime) -> IO[bytes]:
    """Devolve o .zip (posicionado no início). Quem chama fecha o arquivo."""
    usuario = db.get(User, user_id)
    espaco = db.get(Workspace, workspace_id)
    assert usuario is not None and espaco is not None
    saida: IO[bytes] = SpooledTemporaryFile(max_size=16 * 1024 * 1024)  # noqa: SIM115 (fechado por quem chama)
    with zipfile.ZipFile(saida, "w", compression=zipfile.ZIP_DEFLATED) as zipado:
        zipado.writestr("LEIA-ME.txt", LEIA_ME.format(gerado_em=agora.isoformat(timespec="seconds"),
                                                      nome=usuario.name))
        _escrever_csv(zipado, "conta.csv",
                      ["nome", "email", "entra_com_google", "papel", "termos_versao", "termos_aceitos_em",
                       "conta_criada_em", "ultimo_login_em"],
                      [[usuario.name, usuario.email, usuario.google_sub is not None, papel, usuario.terms_version,
                        usuario.terms_accepted_at, usuario.created_at, usuario.last_login_at]])
        _escrever_csv(zipado, "plano.csv", ["plano", "criado_em"],
                      [[espaco.plan_state, espaco.created_at]])
        acessos = select(AccessRecord.first_at, AccessRecord.last_at, AccessRecord.ip, AccessRecord.port).where(
            AccessRecord.user_ref == user_id).order_by(AccessRecord.first_at, AccessRecord.id)
        _escrever_csv(zipado, "acessos.csv", ["primeiro_uso_em", "ultimo_uso_em", "ip", "porta"],
                      db.execute(acessos.execution_options(yield_per=2000)))
        _escrever_csv(zipado, "dias_de_uso.csv", ["dia"],
                      db.execute(select(UsageDay.day).where(UsageDay.user_id == user_id).order_by(UsageDay.day)))
        tabelas = Base.metadata.tables
        for nome, tabela in NA_COPIA.items():
            _tabela(db, zipado, nome, tabelas[tabela], workspace_id)
    saida.seek(0)
    return saida


def nome_do_arquivo(agora: datetime) -> str:
    return f"agro-mro-meus-dados-{agora.strftime('%Y-%m-%d')}.zip"
