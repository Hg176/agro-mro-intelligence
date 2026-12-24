/**
 * Suporte: chamados da própria pessoa. A equipe responde fora desta tela; a resposta chega na
 * conversa, no sino e por e-mail (backend/app/services/suporte.py).
 */
import { request } from "@/api/cliente";
import type { Chamado, NovoChamado, Suporte } from "@/api/tipos";

/** GET /api/v1/suporte — os chamados da pessoa e os assuntos do formulário. */
export function obterSuporte(sinal?: AbortSignal): Promise<Suporte> {
  return request<Suporte>("/suporte", { sinal });
}

/** GET /api/v1/suporte/chamados/{id} — a conversa. */
export function obterChamado(id: string, sinal?: AbortSignal): Promise<Chamado> {
  return request<Chamado>(`/suporte/chamados/${id}`, { sinal });
}

/** POST /api/v1/suporte/chamados — abre um chamado. */
export function abrirChamado(novo: NovoChamado): Promise<Chamado> {
  return request<Chamado>("/suporte/chamados", { metodo: "POST", corpo: novo });
}

/** POST /api/v1/suporte/chamados/{id}/mensagens — continua a conversa (reabre o resolvido). */
export function escreverNoChamado(id: number, mensagem: string): Promise<Chamado> {
  return request<Chamado>(`/suporte/chamados/${id}/mensagens`, {
    metodo: "POST",
    corpo: { mensagem },
  });
}

/** POST /api/v1/suporte/chamados/{id}/resolvido — a pessoa diz que resolveu. */
export function resolverChamado(id: number): Promise<Chamado> {
  return request<Chamado>(`/suporte/chamados/${id}/resolvido`, { metodo: "POST" });
}
