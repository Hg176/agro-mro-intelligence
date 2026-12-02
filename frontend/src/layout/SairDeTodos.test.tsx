/** Menu lateral: "Sair de todos os aparelhos" chama DELETE /sessao/todas, limpa o cache e vai ao Entrar. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { servidorMock } from "@/mocks/servidor";

import { violacoesSerias } from "../../tests/utils/acessibilidade";
import { renderizarApp } from "../../tests/utils/renderizar";

describe("Sair de todos os aparelhos", () => {
  beforeAll(async () => {
    await import("@/telas/visao-geral/TelaVisaoGeral");
    await import("@/telas/entrar/TelaEntrar");
  }, 60_000);

  afterEach(() => servidorMock.events.removeAllListeners());

  it("chama a rota, limpa o cache e vai para /entrar (sem modal de confirmação)", async () => {
    const chamadas: string[] = [];
    servidorMock.events.on("request:start", ({ request }) => {
      if (request.method === "DELETE") chamadas.push(new URL(request.url).pathname);
    });
    const { cliente, container } = renderizarApp("/app/visao-geral");
    const menu = await screen.findByRole(
      "navigation",
      { name: "Menu do sistema" },
      { timeout: 10_000 },
    );
    const botao = within(menu).getByRole("button", { name: "Sair de todos os aparelhos" });
    // Fica logo abaixo do "Sair", como ação secundária.
    const sair = within(menu).getByRole("button", { name: "Sair" });
    expect(sair.compareDocumentPosition(botao) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(await violacoesSerias(container)).toEqual([]);

    cliente.setQueryData(["qualquer"], 1);
    await userEvent.setup().click(botao);
    await waitFor(() => expect(screen.getByTestId("rota-atual")).toHaveTextContent(/^\/entrar$/));
    expect(chamadas).toEqual(["/api/v1/sessao/todas"]);
    expect(cliente.getQueryData(["qualquer"])).toBeUndefined();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(
      await screen.findByRole("heading", { name: "Acesse seu espaço" }, { timeout: 10_000 }),
    ).toBeInTheDocument();
  });
});
