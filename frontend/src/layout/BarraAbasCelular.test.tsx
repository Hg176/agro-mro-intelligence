/** Abas de baixo no celular: navegam entre as telas do dia a dia e "Mais" abre o menu completo. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderizarApp } from "../../tests/utils/renderizar";

function simularCelular() {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: (consulta: string) => ({
      matches: false,
      media: consulta,
      addEventListener: () => {},
      removeEventListener: () => {},
    }),
  });
}

describe("Barra de abas no celular", () => {
  beforeAll(async () => {
    await import("@/telas/visao-geral/TelaVisaoGeral");
  }, 60_000);

  afterEach(() => {
    // @ts-expect-error volta ao jsdom sem matchMedia (layout de desktop)
    delete window.matchMedia;
  });

  it("no desktop não existe", async () => {
    renderizarApp("/app/visao-geral");
    await screen.findByRole("combobox", { name: "Buscar material ou tela" });
    expect(screen.queryByRole("navigation", { name: "Atalhos" })).toBeNull();
  });

  it("marca a aba da tela atual, troca de tela e o Mais abre o menu", async () => {
    simularCelular();
    const usuario = userEvent.setup();
    renderizarApp("/app/visao-geral");
    const abas = within(await screen.findByRole("navigation", { name: "Atalhos" }));

    expect(abas.getByRole("link", { name: "Visão geral" })).toHaveAttribute("aria-current", "page");
    expect(abas.getByRole("link", { name: "Materiais" })).not.toHaveAttribute("aria-current");

    await usuario.click(abas.getByRole("link", { name: "Materiais" }));
    await waitFor(() =>
      expect(abas.getByRole("link", { name: "Materiais" })).toHaveAttribute("aria-current", "page"),
    );

    const mais = abas.getByRole("button", { name: "Mais" });
    expect(mais).toHaveAttribute("aria-expanded", "false");
    await usuario.click(mais);
    const gaveta = await screen.findByRole("dialog", { name: "Menu" });
    expect(mais).toHaveAttribute("aria-expanded", "true");

    // A gaveta fecha sozinha ao trocar de tela.
    await usuario.click(within(gaveta).getByRole("link", { name: "Planejamento" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Menu" })).toBeNull());
    expect(screen.getByTestId("rota-atual")).toHaveTextContent(/^\/app\/planejamento$/);
    expect(abas.getByRole("link", { name: "Planejamento" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });
});
