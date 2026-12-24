import { describe, expect, it, vi } from "vitest";

import { configValida, iniciarMonitoramento } from "./iniciar";
import { limparEvento, limparMigalha, limparSpan, semQuery, seletorSemAtributos } from "./limpeza";

const DSN = "https://fedcba9876543210fedcba9876543210@o1.ingest.de.sentry.io/4500000000000002";

describe("limpeza do que vai ao Sentry", () => {
  it("tira a query string e o fragmento", () => {
    expect(semQuery("/app/materiais?busca=parafuso#topo")).toBe("/app/materiais");
    expect(semQuery("https://agromro.com.br/api/v1/busca?q=x")).toBe(
      "https://agromro.com.br/api/v1/busca",
    );
    expect(semQuery("/app/visao-geral")).toBe("/app/visao-geral");
  });

  it("tira atributos do seletor clicado", () => {
    expect(seletorSemAtributos('button.btn[aria-label="Abrir PARAFUSO 10mm"]')).toBe("button.btn");
  });

  it("descarta console e digitação, limpa urls das migalhas", () => {
    expect(limparMigalha({ category: "console", message: "dado" })).toBeNull();
    expect(limparMigalha({ category: "ui.input", message: "input" })).toBeNull();
    expect(
      limparMigalha({
        category: "fetch",
        data: { url: "/api/v1/busca?q=fulano", "http.query": "q=fulano", status_code: 200 },
      }),
    ).toEqual({ category: "fetch", data: { url: "/api/v1/busca", status_code: 200 } });
    expect(
      limparMigalha({ category: "navigation", data: { from: "/a?x=1", to: "/b?y=2" } }),
    ).toEqual({ category: "navigation", data: { from: "/a", to: "/b" } });
  });

  it("evento sai sem usuário, cabeçalhos ou query", () => {
    const evento = limparEvento({
      message: "erro",
      user: { email: "fulano@exemplo.test", ip_address: "203.0.113.9" },
      request: {
        url: "https://agromro.com.br/app?busca=fulano",
        headers: { "User-Agent": "x", Cookie: "y" },
        cookies: { a: "b" },
      },
      breadcrumbs: [
        { category: "console", message: "fulano@exemplo.test" },
        { category: "ui.click", message: 'a[title="fulano"]' },
      ],
    });
    expect(JSON.stringify(evento)).not.toMatch(/fulano|203\.0\.113|User-Agent|Cookie/);
    expect(evento.request).toEqual({ url: "https://agromro.com.br/app" });
    expect(evento.breadcrumbs).toEqual([{ category: "ui.click", message: "a" }]);
  });

  it("mensagem do erro sem e-mail nem trecho entre aspas", () => {
    const evento = limparEvento({
      message: "falhou para fulano@exemplo.test",
      exception: {
        values: [
          { type: "SyntaxError", value: `Unexpected token '<', "<html>fulano" is not valid JSON` },
        ],
      },
    });
    expect(JSON.stringify(evento)).not.toMatch(/fulano|<html>/);
    expect(evento.exception.values[0]?.type).toBe("SyntaxError");
  });

  it("span sem query string", () => {
    expect(
      limparSpan({
        name: "/app/materiais?busca=x",
        attributes: {
          "url.full": "https://a.test/b?q=1",
          "url.query": "q=1",
          "sentry.op": "pageload",
        },
      }),
    ).toEqual({
      name: "/app/materiais",
      attributes: { "url.full": "https://a.test/b", "sentry.op": "pageload" },
    });
  });
});

describe("iniciarMonitoramento", () => {
  it("aceita só a configuração completa", () => {
    expect(configValida({ sentry: null })).toBeNull();
    expect(configValida({ sentry: { dsn: "http://x@y/1" } })).toBeNull();
    expect(
      configValida({ sentry: { dsn: DSN, ambiente: "prod", amostra: 5, release: null } }),
    ).toEqual({ dsn: DSN, ambiente: "prod", amostra: 0, release: null });
  });

  it("sem Sentry no servidor não carrega nada e não quebra", async () => {
    const buscar = vi.fn(async () => new Response(JSON.stringify({ sentry: null })));
    expect(await iniciarMonitoramento(buscar as unknown as typeof fetch)).toBe(false);
    const falha = vi.fn(async () => {
      throw new TypeError("rede");
    });
    expect(await iniciarMonitoramento(falha as unknown as typeof fetch)).toBe(false);
  });
});
