import { baixarArquivo, request, type ArquivoBaixado } from "@/api/cliente";
import type { VisaoGeral, VisaoGeralCalculando } from "@/api/tipos";

/**
 * GET /api/v1/visao-geral — 200 com a Visão geral, ou 202 { estado: "calculando" } enquanto o
 * backend calcula a leitura dos dados novos (a tela consulta de novo).
 */
export function obterVisaoGeral(sinal?: AbortSignal): Promise<VisaoGeral | VisaoGeralCalculando> {
  return request<VisaoGeral | VisaoGeralCalculando>("/visao-geral", { sinal });
}

export function calculando<T extends object = VisaoGeral>(
  v: T | VisaoGeralCalculando,
): v is VisaoGeralCalculando {
  return "estado" in v && v.estado === "calculando";
}

/**
 * GET /api/v1/visao-geral/excel — planilha pronta da Visão geral (exige
 * permissoes.exportar_excel; 409 visao_calculando enquanto a leitura é calculada).
 */
export function baixarExcelVisaoGeral(): Promise<ArquivoBaixado> {
  return baixarArquivo("/visao-geral/excel", { nomePadrao: "visao-geral.xlsx" });
}
