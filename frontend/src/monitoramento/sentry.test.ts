/* eslint-disable no-restricted-globals -- o teste só confere que o Sentry NÃO grava nada aqui */
import * as Sentry from "@sentry/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ligarSentry } from "./sentry";

const DSN = "https://fedcba9876543210fedcba9876543210@o1.ingest.de.sentry.io/4500000000000002";

describe("ligarSentry", () => {
  afterEach(async () => {
    await Sentry.close(0);
    vi.restoreAllMocks();
  });

  it("manda pelo túnel da API, sem BrowserSession e sem gravar nada no aparelho", async () => {
    const buscar = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response("", { status: 202 }));
    sessionStorage.clear();
    localStorage.clear();
    ligarSentry({ dsn: DSN, ambiente: "test", amostra: 1, release: null });
    const cliente = Sentry.getClient();
    expect(cliente?.getIntegrationByName("BrowserSession")).toBeUndefined();
    expect(cliente?.getIntegrationByName("BrowserTracing")).toBeDefined();
    Sentry.captureException(new Error("teste fulano@exemplo.test"));
    await Sentry.flush(2000);
    expect(sessionStorage.length).toBe(0);
    expect(localStorage.length).toBe(0);
    expect(document.cookie).toBe("");
    const chamadas = buscar.mock.calls.filter(([url]) => String(url).includes("monitoramento"));
    expect(chamadas.length).toBeGreaterThan(0);
    const [url, opcoes] = chamadas[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/monitoramento/sentry");
    expect(new Headers(opcoes.headers).get("X-Requested-With")).toBe("agro-mro");
    const corpo =
      opcoes.body instanceof Uint8Array
        ? new TextDecoder().decode(opcoes.body)
        : String(opcoes.body);
    expect(corpo).toContain('"type":"event"');
    expect(corpo).not.toContain("fulano@exemplo.test");
  });
});
