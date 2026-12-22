/** Saúde dos dados: nota geral, pendências por causa em ordem de impacto, planilha, estados e a11y. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { reiniciarSaudeDadosMock } from "@/mocks/handlers/saudeDados";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

beforeEach(() => reiniciarSaudeDadosMock());

async function abrir(pagina = "") {
  const r = renderizarApp("/app/saude-dados", { pagina });
  await screen.findByRole("heading", { level: 1, name: "Saúde dos dados" });
  return r;
}

const cartoes = () => screen.getAllByRole("article");

describe("Saúde dos dados", () => {
  it("frase com a nota geral e a causa que mais trava", async () => {
    await abrir();
    const faixa = await screen.findByRole("region", { name: "Conclusão" });
    expect(faixa).toHaveTextContent(
      "80,7% das posições com cálculo completo (655 de 812). O que mais trava: preço vazio ou zero.",
    );
    expect(screen.getByText(/812 posições \(material \+ local\)/)).toBeInTheDocument();
  });

  it("pendências em ordem de impacto; a informativa vai por último e sem planilha", async () => {
    await abrir();
    await screen.findByRole("region", { name: "Conclusão" });
    // Sem preço: 6 posições + 64 travadas = 70; sem unidade 41; sem LT 23; sem MD 9.
    expect(cartoes().map((c) => within(c).getByRole("heading").textContent)).toEqual([
      "Preço vazio ou zero",
      "Sem unidade de medida",
      "Sem lead time",
      "Movimento sem Dados Mestres",
      "Nível de serviço 0%",
    ]);
    const preco = cartoes()[0]!;
    expect(preco).toHaveTextContent("6 posições");
    expect(preco).toHaveTextContent("Também trava a ABC de 64 outras posições do mesmo período");
    expect(preco).toHaveTextContent("Fica sem cálculo");
    expect(preco).toHaveTextContent("Como resolver");
    expect(within(preco).getByRole("link", { name: "000000000010045 · 1001" })).toHaveAttribute(
      "href",
      "/app/materiais/3",
    );
    expect(preco).toHaveTextContent("e mais 3");
    expect(
      within(preco).getByRole("button", { name: /Baixar planilha para corrigir/ }),
    ).toBeInTheDocument();
    const ns = cartoes()[4]!;
    expect(ns).toHaveTextContent("Não é erro");
    expect(within(ns).queryByRole("button", { name: /Baixar planilha/ })).not.toBeInTheDocument();
    expect(within(ns).getByRole("link", { name: /Abrir Nível de serviço/ })).toBeInTheDocument();
  });

  it("baixa a planilha da causa", async () => {
    const criar = vi.fn(() => "blob:teste");
    Object.assign(URL, { createObjectURL: criar, revokeObjectURL: vi.fn() });
    const cliques = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await abrir();
    await screen.findByRole("region", { name: "Conclusão" });
    await userEvent
      .setup()
      .click(within(cartoes()[1]!).getByRole("button", { name: /Baixar planilha para corrigir/ }));
    await vi.waitFor(() => expect(cliques).toHaveBeenCalledTimes(1));
    expect((cliques.mock.contexts[0] as HTMLAnchorElement).download).toBe(
      "corrigir-sem_unidade.csv",
    );
    cliques.mockRestore();
  });

  it("somente leitura: a planilha fica bloqueada com o motivo", async () => {
    await abrir("?plano=somente_leitura");
    await screen.findByRole("region", { name: "Conclusão" });
    expect(
      within(cartoes()[0]!).getByRole("button", { name: /Baixar planilha para corrigir/ }),
    ).toHaveAttribute("aria-disabled", "true");
  });

  it("sem dados: estado vazio com o caminho para importar", async () => {
    await abrir("?mock=vazio");
    expect(await screen.findByText("Nenhum dado importado ainda")).toBeInTheDocument();
    const principal = screen.getByRole("main");
    expect(within(principal).getByRole("link", { name: /Importar dados/ })).toHaveAttribute(
      "href",
      "/app/importar",
    );
  });

  it("logo depois de uma carga: aviso de cálculo e a tela chega sozinha", async () => {
    await abrir("?visao=calculando");
    expect(await screen.findByText(/Conferindo os dados importados/)).toBeInTheDocument();
    expect(
      await screen.findByRole("region", { name: "Conclusão" }, { timeout: 8000 }),
    ).toBeInTheDocument();
  });

  it("erro da API: mensagem com tentar de novo", async () => {
    await abrir("?mock=erro");
    expect(
      await screen.findByText("Não foi possível carregar a Saúde dos dados."),
    ).toBeInTheDocument();
  });

  it("acessibilidade: sem violações sérias", { timeout: 30_000 }, async () => {
    await abrir();
    await screen.findByRole("region", { name: "Conclusão" });
    expect(await violacoesSerias(document.body)).toEqual([]);
  });
});
