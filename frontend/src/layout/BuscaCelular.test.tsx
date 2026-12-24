/** Busca geral no celular: some da barra superior e abre pela lupa da barra verde. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderizarApp } from "../../tests/utils/renderizar";

function simularTela(larga: boolean) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: (consulta: string) => ({
      matches: larga,
      media: consulta,
      addEventListener: () => {},
      removeEventListener: () => {},
    }),
  });
}

describe("Busca geral no celular", () => {
  beforeAll(async () => {
    await import("@/telas/visao-geral/TelaVisaoGeral");
  }, 60_000);

  afterEach(() => {
    // @ts-expect-error volta ao jsdom sem matchMedia (layout de desktop)
    delete window.matchMedia;
  });

  it("no desktop a busca fica na barra superior e não há lupa", async () => {
    renderizarApp("/app/visao-geral");
    expect(await screen.findByRole("combobox", { name: "Buscar material ou tela" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Abrir busca" })).toBeNull();
  });

  it("no celular a lupa abre a busca com foco no campo; Esc e X fecham", async () => {
    simularTela(false);
    const usuario = userEvent.setup();
    renderizarApp("/app/visao-geral");
    const lupa = await screen.findByRole("button", { name: "Abrir busca" });
    expect(lupa).toHaveAttribute("aria-expanded", "false");
    // Uma busca geral só na página.
    expect(screen.getAllByRole("combobox", { hidden: true })).toHaveLength(1);

    await usuario.click(lupa);
    expect(lupa).toHaveAttribute("aria-expanded", "true");
    const campo = screen.getByRole("combobox", { name: "Buscar material ou tela" });
    await waitFor(() => expect(campo).toHaveFocus());

    await usuario.keyboard("{Escape}");
    expect(lupa).toHaveAttribute("aria-expanded", "false");
    expect(lupa).toHaveFocus();

    await usuario.click(lupa);
    await usuario.click(screen.getByRole("button", { name: "Fechar busca" }));
    expect(lupa).toHaveAttribute("aria-expanded", "false");
  });

  // Bug visto pelo Hugo no celular (24/12/2026): o sino aparecia sobre o campo e abria as
  // notificações. O jsdom não desenha camadas, então o teste confere quem fica por cima: o sino é
  // posicionado e vem depois no HTML, logo o painel da busca precisa de z-index próprio.
  it("a busca aberta fica por cima do sino", async () => {
    simularTela(false);
    const usuario = userEvent.setup();
    renderizarApp("/app/visao-geral");
    await usuario.click(await screen.findByRole("button", { name: "Abrir busca" }));

    const painel = screen.getByRole("search", { name: "Busca geral" });
    const barra = painel.parentElement!;
    const sino = within(barra).getByRole("button", { name: /^Notificações/ });
    expect(painel).toHaveClass("absolute", "z-10");
    expect(sino.className).not.toMatch(/(^|\s)z-/);
  });
});
