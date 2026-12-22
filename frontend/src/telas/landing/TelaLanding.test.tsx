import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";
import { tempoDeLeitura } from "./AutoAvanco";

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

  it("troca o perfil e a leitura do saldo na mesma posição", async () => {
    const usuario = userEvent.setup();
    await abrir();
    const motor = screen.getByRole("button", { name: "Motor Agro MRO" });
    const risco = screen.getByRole("button", { name: "Com risco" });
    expect(motor).toHaveAttribute("aria-pressed", "true");
    await usuario.click(risco);
    expect(risco).toHaveAttribute("aria-pressed", "true");
    expect(motor).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText(/fica 2 acima desse limite/)).toBeInTheDocument();
  });

  it("abre a etapa da jornada e a parada do GPS escolhidas", async () => {
    const usuario = userEvent.setup();
    await abrir();
    await usuario.click(screen.getByRole("button", { name: /Corrija as pendências/ }));
    expect(
      screen.getByRole("heading", { level: 3, name: "Entenda o que impede o cálculo" }),
    ).toBeInTheDocument();
    // O GPS começa no 01 (passa sozinho até o primeiro clique).
    expect(screen.getByRole("region", { name: "Catálogo de imagens" })).toBeVisible();
    await usuario.click(screen.getByRole("button", { name: /Ficha por material/ }));
    expect(screen.getByRole("region", { name: "Ficha por material" })).toBeVisible();
  });

  it("cartão de ERP abre a dúvida sobre a planilha do ERP", async () => {
    const usuario = userEvent.setup();
    await abrir();
    const duvida = screen.getByRole("button", { name: "Preciso mudar a planilha do meu ERP?" });
    await usuario.click(duvida);
    expect(duvida).toHaveAttribute("aria-expanded", "false");
    await usuario.click(screen.getByRole("link", { name: /^TOTVS: ver a dúvida/ }));
    expect(duvida).toHaveAttribute("aria-expanded", "true");
  });

  it("tempo de leitura dos cartões fica entre 6 s e 20 s", () => {
    expect(tempoDeLeitura("")).toBe(6000);
    // 46 palavras a 230/min = 12 s + 1,5 s para olhar o exemplo.
    expect(tempoDeLeitura(Array(46).fill("palavra").join(" "))).toBe(13500);
    expect(tempoDeLeitura(Array(500).fill("palavra").join(" "))).toBe(20000);
  });

  it("barra some ao rolar para baixo, volta ao subir, e o menu do celular abre", async () => {
    const usuario = userEvent.setup();
    await abrir();
    const barra = screen.getByRole("navigation", { name: "Principal" }).parentElement!;
    const rolarPara = async (y: number) => {
      Object.defineProperty(window, "scrollY", { value: y, configurable: true });
      window.dispatchEvent(new Event("scroll"));
      await new Promise((r) => requestAnimationFrame(() => r(null)));
    };
    await rolarPara(600);
    await waitFor(() => expect(barra).toHaveClass("-translate-y-full"));
    await rolarPara(300);
    await waitFor(() => expect(barra).toHaveClass("translate-y-0"));
    await rolarPara(0);

    const botao = screen.getByRole("button", { name: "Abrir menu" });
    await usuario.click(botao);
    expect(screen.getByRole("button", { name: "Fechar menu" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it("não tem violação séria de acessibilidade", async () => {
    await abrir();
    expect(await violacoesSerias()).toEqual([]);
  });
});
