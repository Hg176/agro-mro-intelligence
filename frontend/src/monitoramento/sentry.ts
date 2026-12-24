/**
 * Liga o Sentry no navegador. Carregado sob demanda (import dinâmico em iniciar.ts): quem não
 * tem o Sentry configurado no servidor não baixa este código.
 *
 * - tunnel: o navegador manda para /api/v1/monitoramento/sentry e a API repassa ao Sentry (o IP
 *   de quem usa não sai da VPS; o CSP continua connect-src 'self'). O cabeçalho
 *   X-Requested-With vai junto por causa da proteção CSRF da API.
 * - Sem replay de sessão, sem logs, sem dados do usuário, sem corpo, cabeçalhos, cookies ou query
 *   string (dataCollection + limpeza.ts como segunda barreira).
 * - Não grava nada no aparelho: sem cookie, localStorage ou sessionStorage (sem "BrowserSession"
 *   e com linkPreviousTrace "off"; scripts/verificar-build.mjs não confere isso, o teste sim).
 */
import * as Sentry from "@sentry/react";

import { limparEvento, limparMigalha, limparSpan } from "./limpeza";

export interface ConfigSentry {
  dsn: string;
  ambiente: string;
  amostra: number;
  release: string | null;
}

export const CAMINHO_TUNEL = "/api/v1/monitoramento/sentry";

export function ligarSentry(config: ConfigSentry): void {
  Sentry.init({
    dsn: config.dsn,
    environment: config.ambiente,
    release: config.release ?? undefined,
    tunnel: CAMINHO_TUNEL,
    transportOptions: { headers: { "X-Requested-With": "agro-mro" } },
    dataCollection: {
      userInfo: false,
      cookies: false,
      httpHeaders: false,
      httpBodies: [],
      urlQueryParams: false,
    },
    // Sem "BrowserSession" (a sessão leva o userAgent do aparelho) e sem o vínculo com o rastreio
    // anterior (gravaria no sessionStorage): a Privacidade promete um único cookie e nada mais.
    integrations: (padrao) => [
      ...padrao.filter((i) => i.name !== "BrowserSession"),
      Sentry.browserTracingIntegration({ linkPreviousTrace: "off" }),
    ],
    tracesSampleRate: config.amostra,
    // Cabeçalho de rastreio só para a nossa própria API (liga a tela ao erro do backend).
    tracePropagationTargets: [/^\/api\//],
    maxBreadcrumbs: 50,
    beforeBreadcrumb: (migalha) => limparMigalha(migalha),
    beforeSend: (evento) => limparEvento(evento),
    beforeSendSpan: (span) => limparSpan(span),
  });
}

/** Para o createRoot (React 19): erros que o React captura também vão ao Sentry. */
export const tratadorDeErroDoReact = Sentry.reactErrorHandler;
