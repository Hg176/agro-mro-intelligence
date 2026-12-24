/**
 * Limpeza do que o navegador manda ao Sentry (sem dependência do SDK: testável e leve).
 *
 * Nunca sai: query string (busca, filtros), cabeçalhos, cookies, usuário (e-mail, IP), corpo de
 * requisição, texto de campos e atributos dos elementos clicados (podem ter nome de material),
 * mensagens do console. Fica: rota (caminho), tipo e pilha do erro, cliques como "button.classe".
 */

type Dados = Record<string, unknown>;

/** Tira a query string e o fragmento de uma URL (absoluta ou relativa). */
export function semQuery(url: unknown): unknown {
  if (typeof url !== "string") return url;
  const corte = url.search(/[?#]/);
  return corte === -1 ? url : url.slice(0, corte);
}

/** Seletor CSS sem os atributos ([title="..."], [aria-label="..."]): só tag, id e classe. */
export function seletorSemAtributos(seletor: string): string {
  return seletor.replace(/\[[^\]]*\]/g, "");
}

/** Migalha (ação antes do erro): null = descartar. */
export function limparMigalha<T extends object>(migalha: T): T | null {
  const copia: Dados = { ...(migalha as Dados) };
  const categoria = typeof copia.category === "string" ? copia.category : "";
  if (categoria === "console" || categoria === "ui.input") return null;
  if (categoria.startsWith("ui.") && typeof copia.message === "string") {
    copia.message = seletorSemAtributos(copia.message);
  }
  if (copia.data && typeof copia.data === "object") {
    const dados: Dados = { ...(copia.data as Dados) };
    for (const chave of ["url", "from", "to"]) {
      if (chave in dados) dados[chave] = semQuery(dados[chave]);
    }
    delete dados["http.query"];
    delete dados["http.fragment"];
    copia.data = dados;
  }
  return copia as T;
}

const EMAIL = /[^\s@"'<>]+@[^\s@"'<>]+\.[A-Za-z]{2,}/g;
const ENTRE_ASPAS = /"[^"]*"|'[^']*'|`[^`]*`/g;

/**
 * Mensagem de erro sem dado: tira e-mails e todo trecho entre aspas (ex.: o JSON.parse do Chrome
 * cita um pedaço da resposta: Unexpected token '<', "<html>..." is not valid JSON) e corta em 200.
 */
export function mensagemSegura(texto: unknown): unknown {
  if (typeof texto !== "string") return texto;
  return texto.replace(ENTRE_ASPAS, "…").replace(EMAIL, "…").slice(0, 200);
}

/** Evento de erro pronto: segunda barreira, depois do que o SDK já não coleta. */
export function limparEvento<T extends object>(evento: T): T {
  const copia: Dados = { ...(evento as Dados) };
  delete copia.user;
  if (copia.request && typeof copia.request === "object") {
    const pedido = copia.request as Dados;
    copia.request = pedido.url ? { url: semQuery(pedido.url) } : {};
  }
  if (typeof copia.message === "string") copia.message = mensagemSegura(copia.message);
  const excecoes = (copia.exception as { values?: Dados[] } | undefined)?.values;
  if (Array.isArray(excecoes)) {
    copia.exception = {
      ...(copia.exception as Dados),
      values: excecoes.map((e) => ({ ...e, value: mensagemSegura(e.value) })),
    };
  }
  const migalhas = copia.breadcrumbs;
  if (Array.isArray(migalhas)) {
    copia.breadcrumbs = migalhas
      .map((m: unknown) => (m && typeof m === "object" ? limparMigalha(m) : null))
      .filter((m) => m !== null);
  }
  return copia as T;
}

const PROIBIDOS_NO_SPAN = new Set([
  "url.query",
  "http.query",
  "client.address",
  "user_agent.original",
]);

/** Span de desempenho (carregamento de tela): nome e atributos sem query string. */
export function limparSpan<T extends { name: string; attributes: Dados }>(span: T): T {
  const atributos: Dados = {};
  for (const [chave, valor] of Object.entries(span.attributes ?? {})) {
    if (PROIBIDOS_NO_SPAN.has(chave) || chave.startsWith("user.")) continue;
    atributos[chave] = chave.includes("url") ? semQuery(valor) : valor;
  }
  return { ...span, name: String(semQuery(span.name)), attributes: atributos };
}
