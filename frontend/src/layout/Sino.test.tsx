/**
 * Sino de notificações com o mock: número de não lidas, painel, abrir um aviso (vai para a tela
 * e conta como lido), marcar todas, vazio, erro, preferências em Minha conta e acessibilidade.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { reiniciarNotificacoes } from "@/mocks/handlers/notificacoes";

import { violacoesSerias } from "../../tests/utils/acessibilidade";
import { renderizarApp } from "../../tests/utils/renderizar";

const rotaAtual = () => screen.getByTestId("rota-atual").textContent;

/** Há dois sinos (barra superior e barra verde do celular); o jsdom não esconde nenhum. */
async function sino(nome: string | RegExp) {
  const [primeiro] = await screen.findAllByRole("button", { name: nome }, { timeout: 15_000 });
  if (!primeiro) throw new Error("sino não encontrado");
  return primeiro;
}

async function abrirPainel(pagina = "", nome: string | RegExp = /^Notificações/) {
  const r = renderizarApp("/app/visao-geral", { pagina });
  await userEvent.setup().click(await sino(nome));
  const painel = await screen.findByRole("dialog", { name: "Notificações" });
  return { ...r, painel };
}

beforeAll(async () => {
  await import("@/telas/visao-geral/TelaVisaoGeral");
  await import("@/telas/materiais/TelaMateriais");
  await import("@/telas/conta/minha-conta/TelaConta");
}, 60_000);

beforeEach(() => reiniciarNotificacoes());

describe("Sino de notificações", () => {
  it("mostra quantas não lidas e lista os avisos, mais novo primeiro", async () => {
    const { painel, container } = await abrirPainel("", "Notificações, 3 não lidas");
    const itens = within(within(painel).getByRole("list", { name: "Notificações" })).getAllByRole(
      "listitem",
    );
    const titulos = [
      "Saldo negativo: 12 posições novas",
      "Reposição indicada: 3 posições novas",
      "Agora o Agro MRO avisa você",
      "Pagamento confirmado",
    ];
    expect(itens).toHaveLength(4);
    expect(itens.map((li, i) => li.textContent?.startsWith(titulos[i] ?? "-"))).toEqual([
      true,
      true,
      true,
      true,
    ]);
    expect(within(painel).getByText("3 não lidas")).toBeInTheDocument();
    const [primeiro, , , ultimo] = itens;
    if (!primeiro || !ultimo) throw new Error("lista incompleta");
    expect(within(primeiro).getByText("Não lida")).toBeInTheDocument();
    expect(within(ultimo).queryByText("Não lida")).toBeNull();
    expect(
      within(painel).getByRole("link", { name: "Escolher quais alertas avisam" }),
    ).toHaveAttribute("href", "/app/conta#avisos");
    expect(await violacoesSerias(container)).toEqual([]);
  });

  it("abrir um aviso leva à tela do link e conta como lido", async () => {
    const { painel } = await abrirPainel();
    await userEvent
      .setup()
      .click(within(painel).getByRole("button", { name: /Saldo negativo: 12 posições novas/ }));
    await waitFor(() => expect(rotaAtual()).toBe("/app/materiais?filtro=saldo_negativo"));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Notificações" })).toBeNull());
    expect(await sino("Notificações, 2 não lidas")).toBeInTheDocument();
  });

  it("marcar todas como lidas zera o número", async () => {
    const { painel } = await abrirPainel();
    await userEvent
      .setup()
      .click(within(painel).getByRole("button", { name: "Marcar todas como lidas" }));
    expect(await within(painel).findByText("Tudo em dia")).toBeInTheDocument();
    expect(within(painel).queryByText("Não lida")).toBeNull();
    expect(within(painel).queryByRole("button", { name: "Marcar todas como lidas" })).toBeNull();
    expect(
      screen.getAllByRole("button", { name: "Notificações", hidden: true }).length,
    ).toBeGreaterThan(0);
  });

  it("sem avisos mostra o que vai aparecer ali", async () => {
    const { painel } = await abrirPainel("?sino=vazio");
    expect(await within(painel).findByText("Nenhum aviso por enquanto")).toBeInTheDocument();
  });

  it("falha ao carregar mostra o erro com tentar de novo", async () => {
    const { painel } = await abrirPainel("?sino=erro");
    const alerta = await within(painel).findByRole("alert");
    expect(alerta).toHaveTextContent("Não foi possível carregar as notificações.");
    expect(within(alerta).getByRole("button", { name: "Tentar de novo" })).toBeInTheDocument();
  });
});

describe("Minha conta › Avisos no sino", () => {
  it("lista os alertas ligados e grava cada caixa na hora", async () => {
    renderizarApp("/app/conta#avisos");
    const secao = await screen.findByRole(
      "region",
      { name: "Avisos no sino" },
      { timeout: 15_000 },
    );
    const caixa = await within(secao).findByRole("checkbox", { name: "Saldo negativo" });
    expect(within(secao).getAllByRole("checkbox")).toHaveLength(6);
    expect(caixa).toBeChecked();
    await userEvent.setup().click(caixa);
    await waitFor(() => expect(caixa).not.toBeChecked());
    expect(within(secao).getByRole("checkbox", { name: "Reposição indicada" })).toBeChecked();
  });
});
