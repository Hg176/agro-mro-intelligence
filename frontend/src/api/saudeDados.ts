import { baixarArquivo, request, type ArquivoBaixado } from "@/api/cliente";
import type { CausaSaude, SaudeDados, VisaoGeralCalculando } from "@/api/tipos";

/**
 * GET /api/v1/saude-dados — 200 com a nota geral e as pendências por causa, ou 202
 * { estado: "calculando" } enquanto a leitura dos dados novos é calculada (mesma da Visão geral).
 */
export function obterSaudeDados(sinal?: AbortSignal): Promise<SaudeDados | VisaoGeralCalculando> {
  return request<SaudeDados | VisaoGeralCalculando>("/saude-dados", { sinal });
}

/**
 * GET /api/v1/saude-dados/planilha/{causa} — planilha no formato da importação de Dados
 * Mestres, com as posições da causa e as células a preencher em amarelo (permissão importar).
 */
export function baixarPlanilhaDeCorrecao(causa: CausaSaude): Promise<ArquivoBaixado> {
  return baixarArquivo(`/saude-dados/planilha/${causa}`, { nomePadrao: `corrigir-${causa}.xlsx` });
}
