/**
 * Decide se o navegador manda erros ao Sentry. Só no build de produção e só se o servidor tiver
 * SENTRY_DSN_FRONT (GET /api/v1/monitoramento/config devolve {"sentry": null} sem ele).
 * Qualquer falha aqui é silenciosa: o monitoramento nunca atrapalha a tela.
 */
import type { ConfigSentry } from "./sentry";

export const CAMINHO_CONFIG = "/api/v1/monitoramento/config";

export function configValida(valor: unknown): ConfigSentry | null {
  if (!valor || typeof valor !== "object") return null;
  const sentry = (valor as { sentry?: unknown }).sentry;
  if (!sentry || typeof sentry !== "object") return null;
  const c = sentry as Record<string, unknown>;
  if (typeof c.dsn !== "string" || !c.dsn.startsWith("https://")) return null;
  const amostra = typeof c.amostra === "number" && c.amostra >= 0 && c.amostra <= 1 ? c.amostra : 0;
  return {
    dsn: c.dsn,
    ambiente: typeof c.ambiente === "string" ? c.ambiente : "prod",
    amostra,
    release: typeof c.release === "string" ? c.release : null,
  };
}

export async function iniciarMonitoramento(buscar: typeof fetch = fetch): Promise<boolean> {
  try {
    const resposta = await buscar(CAMINHO_CONFIG, { credentials: "same-origin" });
    if (!resposta.ok) return false;
    const config = configValida(await resposta.json());
    if (!config) return false;
    const { ligarSentry, tratadorDeErroDoReact } = await import("./sentry");
    ligarSentry(config);
    definirTratadorReact(tratadorDeErroDoReact());
    return true;
  } catch {
    return false;
  }
}

type Tratador = (erro: unknown, info: { componentStack?: string }) => void;
let tratadorReact: Tratador | null = null;

/**
 * Para o createRoot: erros que o React captura (ErrorBoundary) ou recupera sozinho não chegam ao
 * window.onerror. Até o Sentry carregar (ou sem Sentry), só escreve no console, como o padrão.
 */
export function aoErroDoReact(erro: unknown, info: { componentStack?: string }): void {
  console.error(erro);
  tratadorReact?.(erro, info);
}

export function definirTratadorReact(tratador: Tratador | null): void {
  tratadorReact = tratador;
}
