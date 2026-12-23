/**
 * Seu plano: os 4 estados (demonstração, ativo, somente leitura, bloqueado), assinar pelo Asaas
 * (CPF ou CNPJ → página da fatura), faturas, cancelar, assinar pelo e-mail sem a chave, erro e a11y.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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
  it("demonstração sem a chave do Asaas: frase, planos lado a lado e assinar pelo e-mail", async () => {
    await abrir("?plano=demonstracao&cobranca=desligada");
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
    await abrir("?plano=somente_leitura&cobranca=desligada");
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent("Sua conta está em somente leitura");
    expect(aviso).toHaveTextContent("Parado:ImportarSimular e validarBaixar ExcelAcademia");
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
    expect(screen.queryByRole("button", { name: /Assinar/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancelar assinatura" })).not.toBeInTheDocument();
  });

  it("demonstração com o Asaas: CPF ou CNPJ e ida para a página da fatura", async () => {
    await abrir("?plano=demonstracao");
    const ir = vi.fn();
    const original = window.location;
    vi.stubGlobal("location", { ...original, origin: original.origin, assign: ir });
    try {
      const usuario = userEvent.setup();
      // O campo remonta a cada erro novo (tremida): buscar de novo a cada passo.
      const campo = () => screen.getByLabelText("CPF ou CNPJ para a nota fiscal");
      const assinar = screen.getByRole("button", { name: "Assinar por R$ 100/mês" });
      await usuario.type(campo(), "123");
      await usuario.click(assinar);
      expect(await screen.findByText(/CPF \(11 números\) ou o CNPJ/)).toBeInTheDocument();
      expect(ir).not.toHaveBeenCalled();
      await usuario.clear(campo());
      await usuario.type(campo(), "000.000.000-00");
      await usuario.click(assinar);
      expect(await screen.findByText("Confira o CPF ou CNPJ: os dígitos não batem.")).toBeVisible();
      await usuario.clear(campo());
      await usuario.type(campo(), "11.222.333/0001-81");
      await usuario.click(assinar);
      await waitFor(() => expect(ir).toHaveBeenCalledWith("https://sandbox.asaas.com/i/exemplo"));
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("ativo com o Asaas: dados da assinatura, faturas e cancelar com confirmação", async () => {
    await abrir();
    const cartao = await screen.findByRole("region", { name: "Intelligence" });
    expect(cartao).toHaveTextContent("Próxima cobrança03/01/2027");
    expect(cartao).toHaveTextContent("Nota fiscal para***.982.247-**");
    expect(cartao).toHaveTextContent("Assinante desde03/09/2026");
    const faturas = screen.getByRole("region", { name: "Faturas" });
    expect(within(faturas).getAllByRole("row")).toHaveLength(5);
    expect(faturas).toHaveTextContent("Em aberto");
    expect(
      within(faturas).getByRole("link", { name: "Pagar a fatura de 03/01/2027" }),
    ).toHaveAttribute("href", "https://sandbox.asaas.com/i/exemplo");
    let cancelou = false;
    servidorMock.use(
      http.post(`${location.origin}/api/v1/plano/assinatura/cancelar`, () => {
        cancelou = true;
        return HttpResponse.json({ ativo_ate: "2027-01-03" });
      }),
    );
    const usuario = userEvent.setup();
    await usuario.click(screen.getByRole("button", { name: "Cancelar assinatura" }));
    const janela = await screen.findByRole("alertdialog");
    await usuario.click(within(janela).getByRole("button", { name: "Manter assinatura" }));
    expect(cancelou).toBe(false);
    await usuario.click(screen.getByRole("button", { name: "Cancelar assinatura" }));
    await usuario.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Cancelar assinatura",
      }),
    );
    await waitFor(() => expect(cancelou).toBe(true));
  });

  it("somente leitura com o Asaas: pagar leva à fatura vencida", async () => {
    await abrir("?plano=somente_leitura");
    await screen.findByRole("alert");
    expect(screen.getByRole("link", { name: "Pagar e liberar" })).toHaveAttribute(
      "href",
      "https://sandbox.asaas.com/i/exemplo",
    );
    expect(screen.getByRole("region", { name: "Faturas" })).toHaveTextContent("● Vencida");
  });

  it("bloqueado: aviso com o contato, sem assinar nem cancelar", async () => {
    await abrir("?plano=bloqueado");
    expect(await screen.findByRole("alert")).toHaveTextContent("Seu acesso está bloqueado");
    expect(screen.getByRole("region", { name: "Intelligence" })).toHaveTextContent("● Bloqueado");
    expect(screen.getByRole("region", { name: "Faturas" })).toHaveTextContent("Estornada");
    expect(
      screen.queryByRole("button", { name: /Assinar|Cancelar assinatura/ }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Pagar/ })).not.toBeInTheDocument();
  });

  it("bloqueado: a casca leva qualquer tela para Seu plano", async () => {
    renderizarApp("/app/materiais", { pagina: "?plano=bloqueado" });
    expect(await screen.findByRole("heading", { level: 1, name: "Seu plano" })).toBeInTheDocument();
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

  it("sem violações sérias de acessibilidade (ativo com faturas)", async () => {
    await abrir();
    await screen.findByRole("region", { name: "Faturas" });
    expect(await violacoesSerias(document.body)).toEqual([]);
  });
});
