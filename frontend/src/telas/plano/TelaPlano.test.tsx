/** Seu plano: os 3 estados (demonstração, ativo, somente leitura), quem vê o assinar, erro e a11y. */
import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";

import { servidorMock } from "@/mocks/servidor";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

async function abrir(pagina = "") {
  const r = renderizarApp("/app/plano", { pagina });
  await screen.findByRole("heading", { level: 1, name: "Seu plano" });
  return r;
}

describe("Seu plano", () => {
  it("demonstração: frase, planos lado a lado e assinar pelo e-mail", async () => {
    await abrir("?plano=demonstracao");
    const faixa = await screen.findByRole("region", { name: "Conclusão" });
    expect(faixa).toHaveTextContent(
      "A demonstração analisa até 10 itens e você está usando 10. Com o Intelligence, até 1.000 itens entram na conta por R$ 100/mês.",
    );
    const comparar = screen.getByRole("region", { name: "Compare os planos" });
    expect(comparar).toHaveTextContent("10 de 10 itens analisados");
    expect(comparar).toHaveTextContent("▲ No limite");
    expect(comparar).toHaveTextContent("Sem exportação para o ERP");
    expect(
      within(comparar).getByRole("progressbar", { name: "Itens da demonstração em uso" }),
    ).toHaveAttribute("aria-valuenow", "10");
    const assinar = screen.getByRole("link", { name: "Assinar por R$ 100/mês" });
    expect(assinar.getAttribute("href")).toMatch(/^mailto:comercial@agromro\.com\?subject=/);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("ativo: uso do plano, sem botão de assinar", async () => {
    await abrir();
    expect(await screen.findByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "Plano Intelligence ativo, com 812 de 1.000 itens em uso.",
    );
    const cartao = screen.getByRole("region", { name: "Intelligence" });
    expect(cartao).toHaveTextContent("✓ Ativo");
    expect(cartao).toHaveTextContent("812 de 1.000 itens");
    expect(cartao).toHaveTextContent("188 livres");
    expect(screen.queryByRole("link", { name: /Assinar/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Compare os planos" })).not.toBeInTheDocument();
  });

  it("somente leitura: aviso da tela (sem repetir o da casca) e pagar", async () => {
    await abrir("?plano=somente_leitura");
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent("Sua conta está em somente leitura");
    expect(aviso).toHaveTextContent("Parado:ImportarSimular e validarBaixar Excel");
    expect(screen.getAllByText("Sua conta está em somente leitura")).toHaveLength(1);
    expect(screen.queryByRole("region", { name: "Conclusão" })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Intelligence" })).toHaveTextContent(
      "● Somente leitura",
    );
    expect(screen.getByRole("link", { name: "Pagar e liberar" })).toHaveAttribute(
      "href",
      expect.stringMatching(/^mailto:/),
    );
    expect(screen.queryByText(/espaço/i)).not.toBeInTheDocument();
  });

  it("quem não é dono não vê o assinar", async () => {
    await abrir("?plano=demonstracao&papel=analista");
    await screen.findByRole("region", { name: "Compare os planos" });
    expect(screen.queryByRole("link", { name: /Assinar/ })).not.toBeInTheDocument();
  });

  it("erro da API mostra a mensagem com tentar de novo", async () => {
    servidorMock.use(
      http.get(`${location.origin}/api/v1/plano`, () => HttpResponse.json({}, { status: 500 })),
    );
    await abrir();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Não foi possível carregar o seu plano.",
    );
  });

  it("sem violações sérias de acessibilidade (demonstração)", async () => {
    await abrir("?plano=demonstracao");
    await screen.findByRole("region", { name: "Compare os planos" });
    expect(await violacoesSerias(document.body)).toEqual([]);
  });
});
