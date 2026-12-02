import { request } from "@/api/cliente";
import type { RespostaLogin, Sessao } from "@/api/tipos";

/**
 * Sessão por cookie HttpOnly (backend/app/api/sessao.py): o front nunca vê o token.
 * As escritas levam X-Requested-With (cliente.ts).
 */

/** GET /api/v1/me — usuário, espaço, plano, papel e permissões (calculadas pelo backend). */
export function obterSessao(sinal?: AbortSignal): Promise<Sessao> {
  return request<Sessao>("/me", { sinal });
}

/**
 * POST /api/v1/sessao — entrar. 401 é resposta normal aqui (senha errada), então não derruba
 * a sessão de ninguém (ignorar401). 429 = muitas tentativas.
 */
export function entrar(
  email: string,
  senha: string,
  manterConectado: boolean,
): Promise<RespostaLogin> {
  return request<RespostaLogin>("/sessao", {
    metodo: "POST",
    corpo: { email, senha, manter_conectado: manterConectado },
    ignorar401: true,
  });
}

/** DELETE /api/v1/sessao — sair (revoga a sessão e apaga o cookie no servidor). */
export function encerrarSessao(): Promise<void> {
  return request<void>("/sessao", { metodo: "DELETE", ignorar401: true });
}

/**
 * DELETE /api/v1/sessao/todas — "sair de todos os aparelhos": encerra todas as sessões do usuário
 * (inclusive esta) e apaga o cookie. Sessão já caída (401) não é erro aqui: a tela vai para
 * /entrar do mesmo jeito.
 */
export function encerrarTodasAsSessoes(): Promise<void> {
  return request<void>("/sessao/todas", { metodo: "DELETE", ignorar401: true });
}

/** GET /api/v1/sessao/espacos — os espaços do usuário (tela Escolher espaço). */
export function listarEspacos(sinal?: AbortSignal): Promise<RespostaLogin> {
  return request<RespostaLogin>("/sessao/espacos", { sinal });
}

/** PUT /api/v1/sessao/espaco — troca o espaço da sessão. Não membro: 404. */
export function escolherEspaco(workspaceId: number): Promise<{ espaco_atual_id: number }> {
  return request<{ espaco_atual_id: number }>("/sessao/espaco", {
    metodo: "PUT",
    corpo: { workspace_id: workspaceId },
  });
}
