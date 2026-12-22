/**
 * Casos de controle. A ação e a observação são só texto do espaço: não mudam o cálculo. O
 * diagnóstico, a gravidade e o limite de cada alerta são do backend (regras Agro MRO).
 */
import { request } from "@/api/cliente";
import type { CasosControle } from "@/api/tipos";

/** GET /api/v1/casos-controle — os 8 alertas, a ação de cada um e as contagens. */
export function obterCasosControle(sinal?: AbortSignal): Promise<CasosControle> {
  return request<CasosControle>("/casos-controle", { sinal });
}

/** PUT /api/v1/casos-controle/{codigo} — salva a ação e a observação do espaço. */
export function salvarCasoControle(
  codigo: string,
  acao: string,
  observacao: string | null,
): Promise<CasosControle> {
  return request<CasosControle>(`/casos-controle/${encodeURIComponent(codigo)}`, {
    metodo: "PUT",
    corpo: { acao, observacao },
  });
}

/** DELETE /api/v1/casos-controle/{codigo} — volta à ação padrão Agro MRO. */
export function restaurarCasoControle(codigo: string): Promise<CasosControle> {
  return request<CasosControle>(`/casos-controle/${encodeURIComponent(codigo)}`, {
    metodo: "DELETE",
  });
}
