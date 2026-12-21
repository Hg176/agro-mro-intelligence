import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

async function abrir() {
  const r = renderizarApp("/", { pagina: "?sessao=deslogado" });
  await screen.findByRole("heading", { level: 1, name: /Cansado de planejar estoques/ });
  return r;
}

describe("Landing (/)", () => {
  it("mostra o hero do Sander, a prévia ilustrativa e a Trilha do estoque", async () => {
    await abrir();
    expect(
      screen.getByText("Dados fictícios para apresentar a proposta do produto."),
    ).toBeVisible();
    expect(screen.getByRole("figure", { name: /Prévia da Visão geral/ })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "Conheça a Trilha do seu Estoque" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Métodos de estoque de segurança")).toBeInTheDocument();
    expect(screen.getByText("Cálculos matemáticos")).toBeInTheDocument();
    expect(document.title).toBe("Planejamento de estoques MRO · Agro MRO Intelligence");
  });

  it("testar leva ao cadastro e entrar leva ao login", async () => {
    await abrir();
    const nav = screen.getByRole("navigation", { name: "Principal" });
    expect(within(nav).getByRole("link", { name: "Entrar" })).toHaveAttribute("href", "/entrar");
    expect(within(nav).getByRole("link", { name: "Testar grátis" })).toHaveAttribute(
      "href",
      "/criar-conta",
    );
    expect(screen.getByRole("link", { name: /Testar com 10 itens/ })).toHaveAttribute(
      "href",
      "/criar-conta",
    );
  });

  it("abre uma dúvida por vez no acordeão", async () => {
    const usuario = userEvent.setup();
    await abrir();
    const primeira = screen.getByRole("button", { name: "Preciso mudar a planilha do meu ERP?" });
    const segunda = screen.getByRole("button", { name: "Preciso entender de estatística?" });
    expect(primeira).toHaveAttribute("aria-expanded", "true");
    expect(segunda).toHaveAttribute("aria-expanded", "false");
    await usuario.click(segunda);
    expect(primeira).toHaveAttribute("aria-expanded", "false");
    expect(segunda).toHaveAttribute("aria-expanded", "true");
  });

  it("não tem violação séria de acessibilidade", async () => {
    await abrir();
    expect(await violacoesSerias()).toEqual([]);
  });
});
