/**
 * Importar dados: valores ilustrativos no MESMO formato do backend (app/api/importacao.py).
 * Dados mestres: arquivo de 818 linhas, 813 prontas, 5 erros. Movimentos: 4.312 linhas, 2 erros.
 * Pedidos em aberto: 32 linhas, 1 erro.
 * Os campos e os textos de erro são os do backend (app/importacao/campos.py e normalizar.py).
 * Horários em UTC, como a API manda.
 */
import type {
  CampoMapeado,
  CargaImportacao,
  ColunasDoArquivo,
  DatasetImportacao,
  ErroLinhaImportacao,
  PainelImportacao,
  ResumoCarga,
} from "@/api/tipos";

import { LOCAIS } from "./locais";
import { d, iso } from "./util";

export const HISTORICO_IMPORTACAO: CargaImportacao[] = [
  {
    id: "7b6f0d1e-0000-4000-8000-000000000003",
    dataset: "movements",
    arquivo: "movimentos_sap_jul-out.xlsx",
    modo: "append",
    status: "completed",
    linhas: 4312,
    recebida_em: iso("2026-11-04T18:12:00Z"),
    por: "Hugo S.",
  },
  {
    id: "7b6f0d1e-0000-4000-8000-000000000002",
    dataset: "master_data",
    arquivo: "materiais_sap_out.xlsx",
    modo: "append",
    status: "completed",
    linhas: 806,
    recebida_em: iso("2026-11-04T17:58:00Z"),
    por: "Hugo S.",
  },
  {
    id: "7b6f0d1e-0000-4000-8000-000000000001",
    dataset: "master_data",
    arquivo: "materiais_sap_out.xlsx",
    modo: "append",
    status: "blocked",
    linhas: 806,
    recebida_em: iso("2026-11-04T17:41:00Z"),
    por: "Hugo S.",
  },
];

export const PAINEL_IMPORTACAO: PainelImportacao = {
  conclusao: null,
  abas: [
    { dataset: "master_data", disponivel: true },
    { dataset: "movements", disponivel: true },
    { dataset: "pipeline", disponivel: true },
  ],
  posicoes_atuais: 806,
  historico: HISTORICO_IMPORTACAO,
};

export const PAINEL_IMPORTACAO_VAZIO: PainelImportacao = {
  ...PAINEL_IMPORTACAO,
  conclusao: { tipo: "comecar_pelos_dados_mestres", valores: { minutos_estimados: null } },
  posicoes_atuais: null,
  historico: [],
};

/** Linhas do arquivo de exemplo, como o backend leria. */
export const LINHAS_DO_ARQUIVO: Record<DatasetImportacao, number> = {
  master_data: 818,
  movements: 4312,
  pipeline: 32,
};
export const ABAS_DO_ARQUIVO = ["MARA_MARD"];

const campo = (
  id: string,
  nome: string,
  coluna: string | null,
  exemplo: string | null,
  confianca: CampoMapeado["confianca"],
  obrigatorio = false,
  detalhe: string | null = null,
): CampoMapeado => ({ campo: id, nome, obrigatorio, detalhe, coluna, exemplo, confianca });

/** Campos de app/importacao/campos.py, com um mapeamento SAP lembrado de ilustração. */
const CAMPOS_MD: CampoMapeado[] = [
  campo("code", "Código", "MATNR", "000000123456", "alta", true),
  campo("location", "Local", "WERKS", "1001", "alta", true),
  campo("short_description", "Descrição", "MAKTX", "Rolamento 6205 2RS", "alta", true),
  campo("unit", "Unidade", "MEINS", "UN", "alta"),
  campo("registered_on", "Data de cadastro", null, null, "nenhuma"),
  campo("initial_stock", "Saldo inicial", null, null, "nenhuma"),
  campo("initial_stock_date", "Data inicial do saldo", "DT_INI", "01/07/2026", "media"),
  campo(
    "opening_balance_timing",
    "Referência do saldo inicial",
    null,
    null,
    "nenhuma",
    false,
    "obrigatória quando há saldo inicial",
  ),
  campo("final_stock", "Saldo final", "LABST", "12", "alta"),
  campo("final_stock_date", "Data final do saldo", "DT_FIM", "11/11/2026", "media"),
  campo("maximum_stock", "Saldo máximo", null, null, "nenhuma"),
  campo("average_price", "Preço médio", "VERPR", "48,9", "alta"),
  campo("customer_abc", "Curva ABC do cliente", null, null, "nenhuma"),
  campo("xyz_criticality", "Criticidade (XYZ)", null, null, "nenhuma"),
  campo("purchasability", "Comprabilidade", null, null, "nenhuma"),
  campo("lead_time_days", "Lead time (dias)", "PLIFZ", "15", "alta"),
  campo("lead_time_std_dev", "Variação do prazo (σLT, dias)", null, null, "nenhuma"),
  campo("review_period_days", "Revisão (R, dias)", null, null, "nenhuma"),
];

const CAMPOS_MOV: CampoMapeado[] = [
  campo("code", "Código", "MATNR", "000000123456", "alta", true),
  campo("location", "Local", "WERKS", "1001", "alta", true),
  campo("occurred_on", "Data", "BUDAT", "04/11/2026", "alta", true, "ou Dia, Mês e Ano"),
  campo("occurred_day", "Dia", null, null, "nenhuma"),
  campo("occurred_month", "Mês", null, null, "nenhuma"),
  campo("occurred_year", "Ano", null, null, "nenhuma"),
  campo("direction", "Entrada ou saída", "SHKZG", "Saída", "media", true),
  campo("quantity", "Quantidade", "MENGE", "2", "alta", true),
  campo("external_type", "Código do tipo no ERP", "BWART", "261", "alta"),
];

const CAMPOS_PED: CampoMapeado[] = [
  campo("code", "Código", "MATNR", "000000123456", "alta", true),
  campo("location", "Local", "WERKS", "1001", "alta", true),
  campo("expected_on", "Entrega prevista", "EINDT", "20/12/2026", "media", true),
  campo("quantity", "Quantidade em aberto", "MENGE", "4", "alta", true),
  campo("reference", "Número do pedido", "EBELN", "4500012345", "media"),
  campo("supplier", "Fornecedor", "NAME1", "Fornecedor Exemplo", "media"),
  campo("supply_value", "Valor do pedido", "NETWR", "1250", "media"),
];

const colunasDoArquivo = (campos: CampoMapeado[], extras: string[]) => [
  ...campos.flatMap((c) => (c.coluna ? [c.coluna] : [])),
  ...extras,
];

export const COLUNAS_DO_ARQUIVO: Record<DatasetImportacao, ColunasDoArquivo> = {
  master_data: {
    lembrado: { erp: "sap", carga_em: iso("2026-11-04T17:58:00Z") },
    campos_ligados: CAMPOS_MD.filter((c) => c.coluna).length,
    total_campos: CAMPOS_MD.length,
    campos: CAMPOS_MD,
    colunas_do_arquivo: colunasDoArquivo(CAMPOS_MD, ["MATKL"]),
  },
  movements: {
    lembrado: { erp: "sap", carga_em: iso("2026-11-04T18:12:00Z") },
    campos_ligados: CAMPOS_MOV.filter((c) => c.coluna).length,
    total_campos: CAMPOS_MOV.length,
    campos: CAMPOS_MOV,
    colunas_do_arquivo: colunasDoArquivo(CAMPOS_MOV, ["MBLNR"]),
  },
  pipeline: {
    lembrado: null,
    campos_ligados: CAMPOS_PED.filter((c) => c.coluna).length,
    total_campos: CAMPOS_PED.length,
    campos: CAMPOS_PED,
    colunas_do_arquivo: colunasDoArquivo(CAMPOS_PED, ["EBELP"]),
  },
};

const erro = (
  linha: number,
  campo: string,
  coluna: string,
  valor: string | null,
  motivo: string,
): ErroLinhaImportacao => ({ linha, campo, coluna, valor, motivo, corrigido: false });

/** Erros com os textos do backend (app/importacao/normalizar.py). */
export const ERROS_DA_PREVIA: Record<DatasetImportacao, ErroLinhaImportacao[]> = {
  master_data: [
    erro(
      37,
      "average_price",
      "Preço médio",
      "12,50,00",
      "Número com duas vírgulas. Use 12,50 ou 1250,00.",
    ),
    erro(214, "code", "Código", null, "Código vazio. Toda posição precisa de um código."),
    erro(
      402,
      "code",
      "Código",
      "000000451180",
      "Repetido no mesmo local (já está na linha 118). Apague um dos dois.",
    ),
    erro(633, "average_price", "Preço médio", "-45,00", "Preço negativo. Confira o valor no ERP."),
    erro(790, "location", "Local", null, "Local vazio. Informe onde o material fica."),
  ],
  movements: [
    erro(
      88,
      "direction",
      "Entrada ou saída",
      "Z61",
      "Tipo Z61 sem mapeamento; use Entrada ou Saída.",
    ),
    erro(
      1204,
      "quantity",
      "Quantidade",
      "0",
      "Quantidade deve ser maior que zero. A direção diz se entrou ou saiu.",
    ),
  ],
  pipeline: [
    erro(
      17,
      "quantity",
      "Quantidade em aberto",
      "0",
      "Quantidade deve ser maior que zero. Pedido já entregue não entra.",
    ),
  ],
};

/** Resumo da carga (ResumoCarga): os locais vêm pelo código, como o backend manda. */
export const RESUMO_CARGA: Record<DatasetImportacao, Omit<ResumoCarga, "posicoes">> = {
  master_data: {
    locais: LOCAIS.length,
    nomes_locais: LOCAIS.map((l) => l.codigo),
    valor_estoque: d("2412530.40"),
    sem_preco: 12,
  },
  movements: {
    locais: LOCAIS.length,
    nomes_locais: LOCAIS.map((l) => l.codigo),
    valor_estoque: null,
    sem_preco: 12,
  },
  pipeline: {
    locais: 1,
    nomes_locais: ["1001"],
    valor_estoque: null,
    sem_preco: 0,
    valor_pedidos: d("48210.50"),
    pedidos_sem_valor: 3,
    pedidos_atrasados: 4,
  },
};
