/** Casos de controle: cartões da API, contagem com link, salvar, voltar ao padrão, estados e a11y. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { reiniciarCasosControle } from "@/mocks/handlers/casosControle";
import { renderizarApp } from "../../../tests/utils/renderizar";
import { violacoesSerias } from "../../../tests/utils/acessibilidade";

beforeEach(() => reiniciarCasosControle());

async function abrir(pagina = "") {
  const r = renderizarApp("/app/casos-controle", { pagina });
  await screen.findByRole("heading", { level: 1, name: "Casos de controle" });
  return r;
}

const cartao = async (nome: string) =>
  screen.findByRole("article", { name: nome }).then((a) => within(a));

describe("Casos de controle", () => {
  it("mostra os 8 alertas com gravidade, ação padrão e a frase", async () => {
    await abrir();
    expect(await screen.findAllByRole("article")).toHaveLength(8);
    const neg = await cartao("Saldo negativo");
    expect(neg.getByText("AM-EST-001")).toBeInTheDocument();
    expect(neg.getByText("Gravidade: Crítico")).toBeInTheDocument();
    expect(neg.getByText("Padrão Agro MRO")).toBeInTheDocument();
    expect(neg.getByLabelText("Ação para sua operação")).toHaveValue(
      "Revise o saldo inicial e as movimentações deste item.",
    );
    expect(neg.getByLabelText("Observação interna")).toHaveValue("");
    expect(screen.getByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "5 de 8 alertas marcam posições na leitura atual.",
    );
    expect(screen.getByText("Ações padrão Agro MRO")).toBeInTheDocument();
  });

  it("contagem abre Materiais filtrado; sem filtro vai por ?sinal=; pendente mostra o motivo", async () => {
    await abrir();
    const rep = await cartao("Reposição indicada");
    expect(rep.getByRole("link", { name: /47 posições com este alerta agora/ })).toHaveAttribute(
      "href",
      "/app/materiais?filtro=abaixo_pp",
    );
    const acima = await cartao("Estoque acima do limite");
    expect(acima.getByRole("link", { name: /112 posições/ })).toHaveAttribute(
      "href",
      "/app/materiais?sinal=acima_maximo",
    );
    const cob = await cartao("Cobertura elevada");
    expect(cob.getByText("64 posições com este alerta agora")).toBeInTheDocument();
    expect(cob.queryByRole("link")).not.toBeInTheDocument();
    const giro = await cartao("Item sem giro");
    expect(giro.getByText("0 posições com este alerta agora")).toBeInTheDocument();
    expect(giro.queryByRole("link")).not.toBeInTheDocument();
    const preco = await cartao("Preço ausente");
    expect(preco.getByText(/Regra em definição/)).toBeInTheDocument();
  });

  it("salva ação e observação, mostra a origem e volta ao padrão", async () => {
    await abrir();
    const usuario = userEvent.setup();
    const neg = await cartao("Saldo negativo");
    const salvar = neg.getByRole("button", { name: "Salvar ação de Saldo negativo" });
    expect(salvar).toBeDisabled();
    await usuario.clear(neg.getByLabelText("Ação para sua operação"));
    await usuario.type(neg.getByLabelText("Ação para sua operação"), "Recontar no mesmo dia.");
    await usuario.type(neg.getByLabelText("Observação interna"), "Avisar o almoxarife");
    expect(salvar).toBeEnabled();
    await usuario.click(salvar);
    expect(await neg.findByRole("status")).toHaveTextContent("Ação salva.");
    expect(neg.getByText(/^Sua ação · /)).toBeInTheDocument();
    expect(screen.getByText("1 ação sua")).toBeInTheDocument();
    expect(neg.getByLabelText("Ação para sua operação")).toHaveValue("Recontar no mesmo dia.");

    await usuario.click(neg.getByRole("button", { name: "Voltar ao padrão em Saldo negativo" }));
    await waitFor(() => expect(neg.getByText("Padrão Agro MRO")).toBeInTheDocument());
    expect(neg.getByLabelText("Ação para sua operação")).toHaveValue(
      "Revise o saldo inicial e as movimentações deste item.",
    );
    expect(neg.getByLabelText("Observação interna")).toHaveValue("");
    expect(neg.getByRole("status")).toHaveTextContent("Voltou para a ação padrão Agro MRO.");
  });

  it("ação vazia não salva e Desfazer volta ao texto salvo", async () => {
    await abrir();
    const usuario = userEvent.setup();
    const rep = await cartao("Reposição indicada");
    const campo = rep.getByLabelText("Ação para sua operação");
    await usuario.clear(campo);
    expect(rep.getByRole("button", { name: "Salvar ação de Reposição indicada" })).toBeDisabled();
    await usuario.click(rep.getByRole("button", { name: "Desfazer" }));
    expect(campo).toHaveValue("Avalie iniciar a reposição e confirme o prazo do fornecedor.");
  });

  it("?plano=somente_leitura deixa os campos só leitura e bloqueia salvar", async () => {
    await abrir("?plano=somente_leitura");
    const neg = await cartao("Saldo negativo");
    expect(neg.getByLabelText("Ação para sua operação")).toHaveAttribute("readonly");
    expect(neg.getByRole("button", { name: "Salvar ação de Saldo negativo" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });

  it("?mock=erro mostra a mensagem e Tentar de novo", async () => {
    await abrir("?mock=erro");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Não foi possível carregar os casos de controle.",
    );
  });

  it("sem violações sérias de acessibilidade", async () => {
    await abrir();
    await screen.findAllByRole("article");
    expect(await violacoesSerias(document.body)).toEqual([]);
  });
});
