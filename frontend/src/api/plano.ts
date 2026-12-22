import { request } from "@/api/cliente";
import type { ResumoPlano } from "@/api/tipos";

/** GET /api/v1/plano — estado, uso, preço e limites da tela Seu plano. */
export function obterPlano(sinal?: AbortSignal): Promise<ResumoPlano> {
  return request<ResumoPlano>("/plano", { sinal });
}
