import { ApiErro } from "@/api/cliente";

/** Escrita que não sabemos se gravou (5xx, rede, tempo): nunca tentar de novo sozinho. */
export const ESCRITA_INCERTA =
  "Não sabemos se a alteração foi salva. Atualize a página e confira antes de tentar de novo.";

/** Mensagem curta do backend em erro de regra (4xx); senão, a frase de escrita incerta. */
export function mensagemDeEscrita(erro: unknown): string {
  if (erro instanceof ApiErro && erro.status >= 400 && erro.status < 500) return erro.mensagem;
  return ESCRITA_INCERTA;
}

/** detail.code do backend (ex.: "senha_atual_incorreta"), ou null. */
export function codigoDoErro(erro: unknown): string | null {
  if (!(erro instanceof ApiErro)) return null;
  const detalhe = erro.detalhe as { code?: unknown } | null;
  return typeof detalhe?.code === "string" ? detalhe.code : null;
}

export const SENHA_MINIMO = 8;
export const SENHA_MAXIMO = 128;

export const NOME_DO_PLANO = {
  demonstracao: "Demonstração",
  ativo: "Intelligence",
  somente_leitura: "Somente leitura",
} as const;

export const SECOES = [
  { id: "dados", titulo: "Dados pessoais" },
  { id: "espaco", titulo: "Espaço" },
  { id: "senha", titulo: "Senha" },
  { id: "aparelhos", titulo: "Aparelhos conectados" },
  { id: "privacidade", titulo: "Privacidade (LGPD)" },
] as const;
