/**
 * Escolher espaço, RotaProtegida (409 → escolher) e casca (Trocar de espaço, Sair), com o mock
 * da sessão: ?espacos=varios dá dois espaços (dono e leitura) e /me 409 até escolher.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { servidorMock } from "@/mocks/servidor";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

const rotaAtual = () => screen.getByTestId("rota-atual").textContent;

describe("Escolher espaço e casca", () => {
  beforeAll(async () => {
    await import("./TelaEscolherEspaco");
    await import("../entrar/TelaEntrar");
    await import("../visao-geral/TelaVisaoGeral");
  }, 60_000);

  it("área /app sem espaço escolhido (409) vai para /escolher-espaco levando a rota", async () => {
    renderizarApp("/app/materiais?q=rolamento", { pagina: "?espacos=varios" });
    await waitFor(
      () =>
        expect(rotaAtual()).toBe(
          `/escolher-espaco?volta=${encodeURIComponent("/app/materiais?q=rolamento")}`,
        ),
      { timeout: 10_000 },
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: "Escolha um espaço" }),
    ).toBeInTheDocument();
  });

  it("lista os espaços com papel, escolhe, limpa o cache e volta", async () => {
    const { container, cliente } = renderizarApp(
      `/escolher-espaco?volta=${encodeURIComponent("/app/visao-geral")}`,
      { pagina: "?espacos=varios" },
    );
    const lista = await screen.findByRole("list", { name: "Seus espaços" }, { timeout: 10_000 });
    const botoes = within(lista).getAllByRole("button");
    expect(botoes.map((b) => b.textContent)).toEqual([
      "Espaço de HugoDono",
      "Usina Fictícia NorteSomente leitura",
    ]);
    expect(screen.getByText(/Você tem acesso a 2 espaços/)).toBeInTheDocument();
    expect(await violacoesSerias(container)).toEqual([]);
    cliente.setQueryData(["materiais", "do-espaco-anterior"], { itens: [1] });

    await userEvent.setup().click(botoes[1]!);
    await waitFor(() => expect(rotaAtual()).toBe("/app/visao-geral"));
    expect(cliente.getQueryData(["materiais", "do-espaco-anterior"])).toBeUndefined();
    // /me agora responde com o espaço escolhido (papel leitura) e a casca oferece a troca.
    expect(
      await screen.findByRole("link", { name: "Trocar de espaço" }, { timeout: 10_000 }),
    ).toHaveAttribute("href", `/escolher-espaco?volta=${encodeURIComponent("/app/visao-geral")}`);
  });

  it("volta inválida cai na Visão geral; o espaço atual vem marcado", async () => {
    renderizarApp(`/escolher-espaco?volta=${encodeURIComponent("https://mal.exemplo.test")}`, {
      pagina: "",
    });
    const lista = await screen.findByRole("list", { name: "Seus espaços" }, { timeout: 10_000 });
    const [atual] = within(lista).getAllByRole("button");
    expect(atual).toHaveAttribute("aria-current", "true");
    expect(atual).toHaveTextContent("espaço atual");
    await userEvent.setup().click(atual!);
    await waitFor(() => expect(rotaAtual()).toBe("/app/visao-geral"));
  });

  it("espaço que sumiu (404) mostra o motivo e não sai da tela", async () => {
    servidorMock.use(
      http.put(`${location.origin}/api/v1/sessao/espaco`, () =>
        HttpResponse.json(
          { detail: { code: "nao_encontrado", message: "Espaço não encontrado." } },
          { status: 404 },
        ),
      ),
    );
    renderizarApp("/escolher-espaco", { pagina: "?espacos=varios" });
    const lista = await screen.findByRole("list", { name: "Seus espaços" }, { timeout: 10_000 });
    await userEvent.setup().click(within(lista).getAllByRole("button")[1]!);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Você não tem mais acesso a esse espaço. Escolha outro.",
    );
    expect(rotaAtual()).toBe("/escolher-espaco");
  });

  it("sem sessão (401) vai para /entrar com a volta", async () => {
    renderizarApp(`/escolher-espaco?volta=${encodeURIComponent("/app/planejamento")}`, {
      pagina: "?sessao=deslogado",
    });
    await waitFor(
      () => expect(rotaAtual()).toBe(`/entrar?volta=${encodeURIComponent("/app/planejamento")}`),
      { timeout: 10_000 },
    );
  });

  it("com um espaço só, a casca não mostra Trocar de espaço", async () => {
    renderizarApp("/app/visao-geral");
    await screen.findByRole("navigation", { name: "Menu do sistema" }, { timeout: 10_000 });
    expect(screen.queryByRole("link", { name: "Trocar de espaço" })).toBeNull();
  });

  it("Sair chama DELETE /sessao, limpa o cache e vai para /entrar (que fica no formulário)", async () => {
    let saiu = false;
    servidorMock.events.on("request:start", ({ request }) => {
      if (request.method === "DELETE" && request.url.endsWith("/api/v1/sessao")) saiu = true;
    });
    const { cliente } = renderizarApp("/app/visao-geral");
    const menu = await screen.findByRole(
      "navigation",
      { name: "Menu do sistema" },
      { timeout: 10_000 },
    );
    cliente.setQueryData(["qualquer"], 1);
    await userEvent.setup().click(within(menu).getByRole("button", { name: "Sair" }));
    await waitFor(() => expect(rotaAtual()).toBe("/entrar"));
    expect(saiu).toBe(true);
    expect(cliente.getQueryData(["qualquer"])).toBeUndefined();
    expect(
      await screen.findByRole("heading", { name: "Acesse seu espaço" }, { timeout: 10_000 }),
    ).toBeInTheDocument();
    servidorMock.events.removeAllListeners();
  });
});
