import { request } from "@/api/cliente";
import type { DataIso, ResumoPlano } from "@/api/tipos";

/** GET /api/v1/plano — estado, uso, preço, limites, assinatura e faturas da tela Seu plano. */
export function obterPlano(sinal?: AbortSignal): Promise<ResumoPlano> {
  return request<ResumoPlano>("/plano", { sinal });
}

/**
 * POST /api/v1/plano/assinatura — cria (ou retoma) a assinatura no Asaas e devolve a página da
 * fatura, onde o cliente escolhe Pix, boleto ou cartão. url null: a fatura chega por e-mail.
 */
export function assinarPlano(documento: string): Promise<{ url_pagamento: string | null }> {
  return request("/plano/assinatura", { metodo: "POST", corpo: { documento } });
}

/** POST /api/v1/plano/assinatura/cancelar — ativo_ate: até quando o plano segue ativo. */
export function cancelarAssinatura(): Promise<{ ativo_ate: DataIso | null }> {
  return request("/plano/assinatura/cancelar", { metodo: "POST" });
}
