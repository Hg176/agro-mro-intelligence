import { baixarArquivo, request, type ArquivoBaixado } from "@/api/cliente";
import type { DataHoraIso } from "@/api/tipos";

/**
 * Tela Minha conta (backend/app/api/conta.py). O workspace vem só da sessão: nenhuma rota
 * leva id de espaço. Escritas levam X-Requested-With (cliente.ts) e nunca têm retry.
 */

/** Uma sessão aberta da pessoa. nome null = navegador não se identificou. */
export type AparelhoConectado = {
  id: number;
  nome: string | null;
  atual: boolean;
  entrou_em: DataHoraIso;
  ultimo_uso_em: DataHoraIso;
};

export type DadosConta = {
  nome: string;
  email: string;
  google_ligado: boolean;
  /** Sessões abertas em outros aparelhos (esta não conta). */
  outras_sessoes: number;
  /** Este aparelho primeiro; depois do uso mais recente para o mais antigo. */
  aparelhos: AparelhoConectado[];
  /** Troca de e-mail esperando o clique no link (expira_em: instante ISO). */
  email_pendente: { email: string; expira_em: DataHoraIso } | null;
  /** O envio de e-mail está ligado no servidor (sem ele, a troca vai pelo suporte). */
  troca_email_disponivel: boolean;
  exclusao: { pode_excluir: boolean; motivo: string | null; prazo_dias: number };
  /** Contas da equipe interna com papel analista/leitura não baixam a cópia. */
  pode_exportar: boolean;
};

/** GET /api/v1/conta */
export function obterConta(sinal?: AbortSignal): Promise<DadosConta> {
  return request<DadosConta>("/conta", { sinal });
}

/** PATCH /api/v1/conta — 422 nome_invalido. */
export function alterarNome(nome: string): Promise<{ nome: string }> {
  return request<{ nome: string }>("/conta", { metodo: "PATCH", corpo: { nome } });
}

/**
 * POST /api/v1/conta/senha — 400 senha_atual_incorreta; 422 senha_invalida; 429 bloqueio.
 * As outras sessões são encerradas; esta continua.
 */
export function trocarSenha(
  senhaAtual: string,
  senhaNova: string,
): Promise<{ outras_sessoes_encerradas: number }> {
  return request("/conta/senha", {
    metodo: "POST",
    corpo: { senha_atual: senhaAtual, senha_nova: senhaNova },
  });
}

/** POST /api/v1/conta/sessoes/{id}/encerrar — 404 já saiu; 422 é este aparelho. */
export function encerrarSessao(id: number): Promise<void> {
  return request<void>(`/conta/sessoes/${id}/encerrar`, { metodo: "POST" });
}

/** POST /api/v1/conta/sessoes/encerrar-outras */
export function encerrarOutrasSessoes(): Promise<{ encerradas: number }> {
  return request("/conta/sessoes/encerrar-outras", { metodo: "POST" });
}

/** POST /api/v1/conta/email — 202 com a mesma resposta, o e-mail novo ter conta ou não. */
export function pedirTrocaDeEmail(
  email: string,
  senhaAtual: string,
): Promise<{ message: string; email: string; expira_em: DataHoraIso }> {
  return request("/conta/email", {
    metodo: "POST",
    corpo: { email, senha_atual: senhaAtual },
  });
}

/** DELETE /api/v1/conta/email — desiste da troca pendente. */
export function cancelarTrocaDeEmail(): Promise<void> {
  return request<void>("/conta/email", { metodo: "DELETE" });
}

/** POST /api/v1/conta/email/confirmar — pública (o link pode abrir em outro aparelho). */
export function confirmarTrocaDeEmail(token: string): Promise<void> {
  return request<void>("/conta/email/confirmar", {
    metodo: "POST",
    corpo: { token },
    ignorar401: true,
  });
}

/** GET /api/v1/conta/exportar — .zip com uma planilha CSV por assunto (429: espere 5 min). */
export function baixarCopiaDosDados(): Promise<ArquivoBaixado> {
  return baixarArquivo("/conta/exportar", {
    nomePadrao: "agro-mro-meus-dados.zip",
    timeoutMs: 120_000,
  });
}

/**
 * POST /api/v1/conta/excluir — bloqueia a conta na hora e encerra todas as sessões (o cookie
 * é apagado). 400 senha_atual_incorreta; 409 espaco_com_outras_pessoas; 422 confirmacao_invalida.
 */
export function excluirConta(
  senhaAtual: string,
  confirmacao: string,
): Promise<{ apagar_em: string }> {
  return request("/conta/excluir", {
    metodo: "POST",
    corpo: { senha_atual: senhaAtual, confirmacao },
  });
}
