/**
 * Regras puras do mock no dev, usadas pelo navegador (src/mocks/navegador.ts) e pelo
 * servidor do Vite (vite.config.ts). Sem import de msw: o vite.config também carrega isto.
 */

export const PREFIXO_API = "/api/v1";

/**
 * Rotas que JÁ existem no backend FastAPI (caminho depois de /api/v1, com as filhas).
 * No modo "misto" (padrão do dev) elas vão para o backend pelo proxy do Vite; o resto fica no
 * mock. Rota nova no backend → acrescente aqui.
 * GET /regras já existe no backend, mas salvar/restaurar cortes não: /regras fica no mock no dev
 * até a escrita existir (para ver o real: VITE_API_REAL=/regras).
 */
export const ROTAS_NO_BACKEND: readonly string[] = [
  "/sessao",
  "/senha",
  "/cadastro",
  "/me",
  "/conta",
  "/materials",
  "/importacao",
  "/visao-geral",
  "/materiais",
  "/busca",
  "/planejamento",
  "/nivel-servico",
  "/saude-dados",
  "/casos-controle",
  "/plano",
  "/academia",
  "/notificacoes",
  "/suporte",
  "/admin",
];

/**
 * Modo da API no dev (VITE_API_MODO):
 * - "misto" (padrão): ROTAS_NO_BACKEND (+ VITE_API_REAL) no backend real, o resto no mock;
 * - "mock": tudo no mock (VITE_API_REAL ainda manda rotas avulsas para o backend);
 * - "real": nada de mock; tudo para o backend.
 * VITE_API_MOCK=false continua valendo como "real" (compatibilidade).
 */
export type ModoApi = "misto" | "mock" | "real";

export function lerModo(env: { VITE_API_MODO?: string; VITE_API_MOCK?: string }): ModoApi {
  if (env.VITE_API_MOCK === "false") return "real";
  const modo = env.VITE_API_MODO?.trim();
  return modo === "mock" || modo === "real" || modo === "misto" ? modo : "misto";
}

/** Rotas que vão para o backend real com o mock ligado (misto ou mock). */
export function rotasReaisDoModo(modo: ModoApi, extras: readonly string[]): string[] {
  const base = modo === "misto" ? ROTAS_NO_BACKEND : [];
  return [...new Set([...base, ...extras])];
}

/** VITE_API_REAL="/me,/busca" → ["/me", "/busca"]. */
export function lerRotasReais(valor: string | undefined): string[] {
  return (valor ?? "")
    .split(",")
    .map((r) => r.trim())
    .filter((r) => r.startsWith("/"))
    .map((r) => r.replace(/\/+$/, ""));
}

/** caminho = parte depois de /api/v1 (ex.: "/me", "/materiais"). */
export function ehRotaReal(caminho: string, reais: readonly string[]): boolean {
  return reais.some((r) => caminho === r || caminho.startsWith(`${r}/`));
}

/** Chamada da API (qualquer coisa em /api/), pelo caminho da URL. */
export function ehChamadaDaApi(caminho: string): boolean {
  return caminho === "/api" || caminho.startsWith("/api/");
}

/**
 * O que o servidor do Vite faz com uma chamada /api que CHEGOU até ele.
 * - mock desligado: proxy para o backend (VITE_API_ALVO).
 * - mock ligado e rota em VITE_API_REAL: proxy (troca rota a rota).
 * - mock ligado e rota mockada: o service worker deveria ter respondido. Não manda para o
 *   backend (que pode nem estar no ar): responde 503 com a explicação.
 */
export function destinoNoServidorDev(
  caminhoComBusca: string,
  { mockLigado, reais }: { mockLigado: boolean; reais: readonly string[] },
): "proxy" | "mock_nao_interceptou" {
  const caminho = caminhoComBusca.split("?")[0] ?? "";
  if (!mockLigado || !ehChamadaDaApi(caminho)) return "proxy";
  if (
    caminho.startsWith(`${PREFIXO_API}/`) &&
    ehRotaReal(caminho.slice(PREFIXO_API.length), reais)
  ) {
    return "proxy";
  }
  return "mock_nao_interceptou";
}

export const MENSAGEM_MOCK_NAO_INTERCEPTOU =
  "O mock (MSW) não interceptou esta chamada: o service worker não estava ativo para esta aba. Recarregue a página.";

type Impressora = { warning: () => void; error: () => void };

/**
 * onUnhandledRequest do mock no navegador: chamada /api/* sem handler é ERRO (nunca vai para
 * a rede escondida); o resto (assets do Vite, fontes) segue direto. As rotas de VITE_API_REAL
 * têm handler (passthrough) e não caem aqui.
 */
export function aoChamarSemHandler(request: Request, imprimir: Impressora): void {
  if (ehChamadaDaApi(new URL(request.url).pathname)) imprimir.error();
}
