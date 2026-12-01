/**
 * Tela Entrar (F1-17) com o mock da sessão: ?sessao=deslogado começa sem sessão; ?login=erro
 * responde 401; ?login=bloqueado 429; ?espacos=varios manda escolher o espaço.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { servidorMock } from "@/mocks/servidor";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

import { DESTINO_PADRAO, voltaSegura } from "./volta";

const FRASE = "E-mail ou senha não conferem. Confira os dois e tente de novo.";
const rotaAtual = () => screen.getByTestId("rota-atual").textContent;

async function abrir(rota = "/entrar", pagina = "?sessao=deslogado") {
  const r = renderizarApp(rota, { pagina });
  await screen.findByRole("heading", { level: 1, name: "Acesse seu espaço" }, { timeout: 15_000 });
  return r;
}

const email = () => screen.getByLabelText("E-mail");
const senha = () => screen.getByLabelText("Senha");
const botaoEntrar = () => screen.getByRole("button", { name: /^Entra/ });

async function preencherEEntrar(usuario = userEvent.setup()) {
  await usuario.type(email(), "  hugo@exemplo.test ");
  await usuario.type(senha(), "uma-senha-qualquer{Enter}");
  return usuario;
}

describe("voltaSegura", () => {
  it.each([
    ["/app/materiais?q=1", "/app/materiais?q=1"],
    ["/app/materiais/3/analise", "/app/materiais/3/analise"],
    [null, DESTINO_PADRAO],
    ["", DESTINO_PADRAO],
    ["/app", DESTINO_PADRAO],
    ["https://mal.exemplo.test/app/", DESTINO_PADRAO],
    ["//mal.exemplo.test/app/", DESTINO_PADRAO],
    ["/app//mal.exemplo.test", DESTINO_PADRAO],
    ["/app/\\mal.exemplo.test", DESTINO_PADRAO],
    ["/app/x\nLocation: y", DESTINO_PADRAO],
    ["javascript:alert(1)", DESTINO_PADRAO],
    ["/entrar", DESTINO_PADRAO],
  ])("%j → %j", (volta, esperado) => {
    expect(voltaSegura(volta)).toBe(esperado);
  });
});

describe("Entrar", () => {
  beforeAll(async () => {
    await import("./TelaEntrar");
  }, 60_000);

  it("desenho: campos com autocomplete, manter conectado, links escondidos e sem violações", async () => {
    const { container } = await abrir();
    expect(email()).toHaveAttribute("autocomplete", "username");
    expect(email()).toHaveAttribute("type", "email");
    expect(senha()).toHaveAttribute("autocomplete", "current-password");
    expect(
      screen.getByRole("checkbox", { name: "Manter conectado neste computador" }),
    ).not.toBeChecked();
    expect(screen.getByRole("link", { name: "Voltar ao site" })).toHaveAttribute("href", "/");
    for (const escondido of [
      "Esqueci a senha",
      "Receber link de acesso por e-mail",
      "Criar conta grátis",
      "explore a demonstração",
    ]) {
      expect(screen.queryByText(escondido)).toBeNull();
    }
    expect(
      screen.getByText("Conexão segura · seus dados ficam só no seu espaço"),
    ).toBeInTheDocument();
    expect(await violacoesSerias(container)).toEqual([]);
  });

  it("mostrar senha: o olho alterna o tipo com aria-pressed e rótulo", async () => {
    await abrir();
    const usuario = userEvent.setup();
    const olho = screen.getByRole("button", { name: "Mostrar senha" });
    expect(olho).toHaveAttribute("aria-pressed", "false");
    expect(senha()).toHaveAttribute("type", "password");
    await usuario.click(olho);
    expect(screen.getByRole("button", { name: "Ocultar senha" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(senha()).toHaveAttribute("type", "text");
  });

  it("entra, manda e-mail sem espaços e manter_conectado, e vai para a volta", async () => {
    let corpo: unknown = null;
    servidorMock.events.on("request:start", async ({ request }) => {
      if (request.method === "POST" && request.url.endsWith("/api/v1/sessao"))
        corpo = await request.clone().json();
    });
    await abrir(`/entrar?volta=${encodeURIComponent("/app/materiais?q=rolamento")}`);
    const usuario = userEvent.setup();
    await usuario.click(
      screen.getByRole("checkbox", { name: "Manter conectado neste computador" }),
    );
    await preencherEEntrar(usuario);
    await waitFor(() => expect(rotaAtual()).toBe("/app/materiais?q=rolamento"));
    expect(corpo).toEqual({
      email: "hugo@exemplo.test",
      senha: "uma-senha-qualquer",
      manter_conectado: true,
    });
    servidorMock.events.removeAllListeners();
  });

  it("volta inválida (outro site) cai na Visão geral", async () => {
    await abrir(`/entrar?volta=${encodeURIComponent("//mal.exemplo.test/app/x")}`);
    await preencherEEntrar();
    await waitFor(() => expect(rotaAtual()).toBe("/app/visao-geral"));
  });

  it("401: os dois campos com erro, a frase do design ligada por aria-describedby e foco no e-mail", async () => {
    const { container } = await abrir("/entrar", "?sessao=deslogado&login=erro");
    await preencherEEntrar();
    const alerta = await screen.findByRole("alert");
    expect(alerta).toHaveTextContent(FRASE);
    for (const campo of [email(), senha()]) {
      expect(campo).toHaveAttribute("aria-invalid", "true");
      expect(campo).toHaveAccessibleDescription(FRASE);
    }
    expect(senha()).toHaveValue("");
    await waitFor(() => expect(email()).toHaveFocus());
    expect(rotaAtual()).toBe("/entrar");
    expect(await violacoesSerias(container)).toEqual([]);
  });

  it("429: a mensagem do backend, sem marcar os campos como errados", async () => {
    await abrir("/entrar", "?sessao=deslogado&login=bloqueado");
    await preencherEEntrar();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Muitas tentativas. Espere 15 minutos e tente de novo.",
    );
    expect(email()).not.toHaveAttribute("aria-invalid");
  });

  it("falha de rede: a mensagem do cliente", async () => {
    servidorMock.use(http.post(`${location.origin}/api/v1/sessao`, () => HttpResponse.error()));
    await abrir();
    await preencherEEntrar();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Sem conexão com o servidor. Confira sua internet e tente de novo.",
    );
  });

  it("botão mostra carregando e não aceita duplo envio", async () => {
    let pedidos = 0;
    let liberar: () => void = () => {};
    servidorMock.use(
      http.post(`${location.origin}/api/v1/sessao`, async () => {
        pedidos += 1;
        await new Promise<void>((r) => (liberar = r));
        return HttpResponse.json({
          espacos: [{ id: 1, nome: "E", papel: "dono" }],
          espaco_atual_id: 1,
        });
      }),
    );
    await abrir();
    const usuario = await preencherEEntrar();
    await waitFor(() => expect(botaoEntrar()).toHaveTextContent("Entrando…"));
    expect(botaoEntrar()).toBeDisabled();
    await usuario.keyboard("{Enter}");
    await usuario.click(botaoEntrar());
    expect(pedidos).toBe(1);
    liberar();
    await waitFor(() => expect(rotaAtual()).toBe("/app/visao-geral"));
  });

  it("com vários espaços vai para /escolher-espaco levando a volta", async () => {
    await abrir(
      `/entrar?volta=${encodeURIComponent("/app/planejamento")}`,
      "?sessao=deslogado&espacos=varios",
    );
    await preencherEEntrar();
    await waitFor(() =>
      expect(rotaAtual()).toBe(`/escolher-espaco?volta=${encodeURIComponent("/app/planejamento")}`),
    );
  });

  it("já logado abrindo /entrar vai direto para a Visão geral", async () => {
    renderizarApp("/entrar", { pagina: "" });
    await waitFor(() => expect(rotaAtual()).toBe("/app/visao-geral"), { timeout: 10_000 });
    expect(screen.queryByRole("heading", { name: "Acesse seu espaço" })).toBeNull();
  });

  it("na lateral: marca, chamada e os três números do design", async () => {
    await abrir();
    const numeros = screen.getByText("indicadores essenciais").closest("dl")!;
    expect(
      within(numeros)
        .getAllByRole("definition")
        .map((d) => d.textContent),
    ).toEqual(["14", "12", "100%"]);
  });
});
