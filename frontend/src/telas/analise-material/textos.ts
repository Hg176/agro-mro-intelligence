/**
 * Textos da página "Analisar material" (protótipo prototipo-analise-material.html, revisado pelo
 * Sander em 28/11/2026). Números, situação, diferenças e frase vêm prontos da API.
 */
import type { CasoPlanejamento, FamiliaPolitica, PerfilDecisao, SituacaoSaldo } from "@/api/tipos";

export const ORDEM_PERFIS: PerfilDecisao[] = ["engine", "conservative", "protection", "risk"];

export const PERFIS: Record<PerfilDecisao, { nome: string; como: string }> = {
  engine: {
    nome: "Motor Agro MRO",
    como: "Usa o método estatístico do próprio motor (quantis do histórico). É o padrão.",
  },
  conservative: {
    nome: "Conservador",
    como: "Média dos métodos calculados, arredondada para cima pela embalagem.",
  },
  protection: { nome: "Maior proteção", como: "O maior valor entre os métodos calculados." },
  risk: { nome: "Com risco", como: "O menor valor positivo entre os métodos calculados." },
};

export const ORDEM_DE_ESCOLHA =
  "Ordem: valor manual do cliente > perfil pedido > Motor > primeiro método disponível. ES é escolhido primeiro, depois PP, depois EM.";

export const FAMILIAS: { chave: FamiliaPolitica; nome: string; sigla: string }[] = [
  { chave: "safety_stock", nome: "Estoque de segurança", sigla: "ES" },
  { chave: "reorder_point", nome: "Ponto de pedido", sigla: "PP" },
  { chave: "maximum_stock", nome: "Estoque máximo", sigla: "EM" },
];

type Visual = { icone: string; texto: string; cores: string };

/** Situação do saldo: sempre cor + ícone + texto. O código vem da API (contrato 0.4 §13.3). */
export const SITUACAO: Record<SituacaoSaldo["code"], Visual> = {
  "AM-EST-001": {
    icone: "●",
    texto: "Saldo negativo",
    cores: "bg-status-ruptura-bg text-status-ruptura-texto",
  },
  "AM-REP-001": {
    icone: "▲",
    texto: "Abaixo do PP",
    cores: "bg-status-alerta-bg text-status-alerta-texto",
  },
  "AM-EST-002": {
    icone: "▲",
    texto: "Acima do máximo",
    cores: "bg-status-alerta-bg text-status-alerta-texto",
  },
  within_limits: { icone: "✓", texto: "Dentro dos limites", cores: "bg-verde-100 text-verde-700" },
  not_evaluated: {
    icone: "○",
    texto: "Não avaliado",
    cores: "border border-borda bg-creme-100 text-tinta-600",
  },
};

/** Motivos do motor em texto. ND = não informado pelo cliente; NC = não calculável. */
const MOTIVOS: Record<string, string> = {
  not_declared: "ND · cliente não informou",
  fundamental_parameters_missing: "NC · falta o prazo de reposição (LT)",
  movements_insufficient: "NC · histórico sem movimentos suficientes",
  insufficient_data: "NC · dados insuficientes",
  complete_lead_window_missing: "NC · histórico menor que o LT",
  complete_lead_or_review_window_missing: "NC · histórico menor que LT + R, ou R não informado",
  review_period_missing: "NC · falta o período de revisão (R)",
  lead_time_deviation_missing: "NC · falta o desvio do prazo (σLT)",
  tmea_or_lead_deviation_or_buffer_missing: "NC · falta TMEA ou desvio do prazo (σLT)",
  protection_horizon_or_reference_missing: "NC · falta ES do horizonte e referência",
  unit_nature_or_poisson_capacity_unavailable: "NC · Poisson não se aplica a esta unidade",
  quantity_quantum_missing: "NC · falta o múltiplo de embalagem",
  service_level_zero: "NC · nível de serviço zero",
  service_level_invalid: "NC · nível de serviço inválido",
  service_origin_unconfirmed: "NC · origem do nível de serviço não confirmada",
  service_level_unresolved: "NC · nível de serviço indisponível",
  matrix_key_missing: "NC · combinação fora da matriz de nível de serviço",
  classification_missing_or_invalid: "NC · sem classes para a matriz",
  manual_maximum_below_reorder: "Conflito · EM manual abaixo do PP",
  manual_conflict: "Conflito · EM manual abaixo do PP",
  official_stock_missing: "NC · sem saldo oficial nos Dados Mestres",
  opening_not_declared: "ND · saldo inicial não informado",
  accounting_price_or_official_stock_missing: "NC · falta preço ou saldo oficial",
  positive_consumption_missing: "NC · sem consumo no período",
  positive_average_stock_or_consumption_missing: "NC · sem estoque médio ou consumo positivo",
  stock_reference_or_daily_source_missing: "NC · sem saldo de referência",
  selected_method_unavailable: "NC · método escolhido indisponível",
  required_input_missing: "NC · falta um dado de entrada",
  required_field_unavailable: "NC · faltam dados para avaliar",
  opening_reference_missing: "NC · sem abertura qualificada",
  analysis_unavailable: "NC · sem datas nos Dados Mestres",
  temporal_projection_unavailable: "NC · período dos Dados Mestres inválido",
  source_completeness_unproven_without_eligible_movements:
    "NC · sem movimentos e sem declaração de completude",
};

export function textoDoMotivo(motivo: string | null): string {
  if (motivo === null) return "NC";
  return MOTIVOS[motivo] ?? `NC · ${motivo}`;
}

/** Sigla curta para célula de tabela: ND ou NC. */
export function siglaDoMotivo(motivo: string | null): "ND" | "NC" {
  return motivo === "not_declared" ? "ND" : "NC";
}

export const ORIGEM: Record<string, string> = {
  customer: "declarado pelo cliente",
  agro_mro_default: "padrão Agro MRO",
  planning_parameter: "parâmetro gravado",
  not_declared: "não informado",
  agro_mro_v3: "matriz V3",
  customer_matrix: "matriz do cliente",
};

export const NOTA_LINHAS =
  "ES, PP e EM são os valores de hoje no perfil escolhido, desenhados sobre o histórico para comparar. Eles não mostram os limites que valiam em cada dia do passado.";
export const NOTA_METODOS =
  "Bruto é o resultado da fórmula; aplicado é o bruto arredondado para cima pela embalagem. A linha marcada é a escolhida pelo perfil.";
export const NOTA_NC =
  "ND = não informado pelo cliente. NC = não calculável, sempre com motivo. Os quatro máximos comparativos não entram na escolha.";
export const NOTA_PLANO =
  "Levar para o plano cria uma simulação no Planejamento. Nada é aplicado no ERP.";
export const avisoLevadoAoPlano = (c: CasoPlanejamento) =>
  c.status === "ready"
    ? `Proposta guardada no plano (${c.short_description}, ${c.location_name}). Ela espera a sua validação.`
    : `Proposta guardada no plano (${c.short_description}, ${c.location_name}), mas ES, PP ou EM ficaram sem cálculo: revise antes de validar.`;
export const PLANO_INCERTO =
  "Não sabemos se a proposta foi guardada. Abra o Planejamento e confira o caso antes de tentar de novo.";
