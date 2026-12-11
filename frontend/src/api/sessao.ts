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

/**
 * O que a tela Entrar mostra: "Entrar com Google", "Esqueci a senha" e "Criar conta grátis"
 * (backend decide). termos_versao: versão dos termos que o cadastro aceita (null = fechado).
 */
export type OpcoesEntrar = {
  google: boolean;
  recuperar_senha: boolean;
  cadastro: boolean;
  termos_versao: string | null;
};

/** GET /api/v1/sessao/opcoes — pública. */
export function obterOpcoesEntrar(sinal?: AbortSignal): Promise<OpcoesEntrar> {
  return request<OpcoesEntrar>("/sessao/opcoes", { sinal, ignorar401: true });
}

/**
 * Endereço do "Entrar com Google". É navegação de página inteira (não fetch): o backend
 * redireciona para o Google e, na volta, grava o cookie e manda para a volta (/app/...).
 */
export function linkEntrarComGoogle(manterConectado: boolean, volta: string): string {
  const busca = new URLSearchParams({ manter_conectado: String(manterConectado), volta });
  return `/api/v1/sessao/google/inicio?${busca.toString()}`;
}

/**
 * "Criar conta com Google": a mesma ida ao Google, com o aceite dos termos (versão publicada).
 * Sem conta com esse Google/e-mail, o backend cria a conta e o espaço de demonstração.
 */
export function linkCriarContaComGoogle(termos: string): string {
  const busca = new URLSearchParams({ criar_conta: "true", termos, volta: "/app/visao-geral" });
  return `/api/v1/sessao/google/inicio?${busca.toString()}`;
}

/** POST /api/v1/cadastro — resposta neutra (202). 422 com code por campo; 429 = limite do IP. */
export function pedirCadastro(dados: {
  nome: string;
  email: string;
  senha: string;
  termos: string;
}): Promise<{ message: string }> {
  return request<{ message: string }>("/cadastro", {
    metodo: "POST",
    corpo: dados,
    ignorar401: true,
  });
}

/** POST /api/v1/cadastro/conferir — o link de confirmação ainda vale? (400 link_invalido). */
export function conferirLinkDeCadastro(token: string): Promise<void> {
  return request<void>("/cadastro/conferir", {
    metodo: "POST",
    corpo: { token },
    ignorar401: true,
  });
}

/** POST /api/v1/cadastro/confirmar — cria a conta e a demonstração e já entra (cookie). */
export function confirmarCadastro(token: string): Promise<RespostaLogin> {
  return request<RespostaLogin>("/cadastro/confirmar", {
    metodo: "POST",
    corpo: { token },
    ignorar401: true,
  });
}

/**
 * POST /api/v1/senha/esqueci — a resposta é a mesma exista o e-mail ou não (202 com a frase).
 * 429 = muitos pedidos deste aparelho.
 */
export function pedirNovaSenha(email: string): Promise<{ message: string }> {
  return request<{ message: string }>("/senha/esqueci", {
    metodo: "POST",
    corpo: { email },
    ignorar401: true,
  });
}

/** POST /api/v1/senha/conferir — o link ainda vale? (400 link_invalido). */
export function conferirLinkDeSenha(token: string): Promise<void> {
  return request<void>("/senha/conferir", { metodo: "POST", corpo: { token }, ignorar401: true });
}

/** POST /api/v1/senha/redefinir — troca a senha e encerra todas as sessões (204). */
export function redefinirSenha(token: string, senha: string): Promise<void> {
  return request<void>("/senha/redefinir", {
    metodo: "POST",
    corpo: { token, senha },
    ignorar401: true,
  });
}
