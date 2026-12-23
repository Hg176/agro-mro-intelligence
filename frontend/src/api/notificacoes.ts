/**
 * Sino de notificações. Quem decide o que vira aviso (posições novas num alerta, fatura,
 * vencimento, novidades do Agro MRO) é o backend; o front só lista e marca como lido.
 */
import { request } from "@/api/cliente";
import type { Notificacoes, PreferenciasNotificacao } from "@/api/tipos";

/** GET /api/v1/notificacoes — últimos avisos e quantos não foram lidos. */
export function obterNotificacoes(sinal?: AbortSignal): Promise<Notificacoes> {
  return request<Notificacoes>("/notificacoes", { sinal });
}

/** POST /api/v1/notificacoes/{id}/lida — marca um aviso como lido. */
export function marcarNotificacaoLida(id: string): Promise<Notificacoes> {
  return request<Notificacoes>(`/notificacoes/${encodeURIComponent(id)}/lida`, { metodo: "POST" });
}

/** POST /api/v1/notificacoes/lidas — marca todos como lidos. */
export function marcarTodasLidas(): Promise<Notificacoes> {
  return request<Notificacoes>("/notificacoes/lidas", { metodo: "POST" });
}

/** GET /api/v1/notificacoes/preferencias — quais alertas avisam no sino. */
export function obterPreferenciasNotificacao(
  sinal?: AbortSignal,
): Promise<PreferenciasNotificacao> {
  return request<PreferenciasNotificacao>("/notificacoes/preferencias", { sinal });
}

/** PUT /api/v1/notificacoes/preferencias — liga ou desliga alertas (só os enviados mudam). */
export function salvarPreferenciasNotificacao(
  casos: Record<string, boolean>,
): Promise<PreferenciasNotificacao> {
  return request<PreferenciasNotificacao>("/notificacoes/preferencias", {
    metodo: "PUT",
    corpo: { casos },
  });
}
