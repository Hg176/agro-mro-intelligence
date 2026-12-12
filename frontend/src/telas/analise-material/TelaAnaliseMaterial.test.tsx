import { render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";

import { servidorMock } from "@/mocks/servidor";
import { AppRotas } from "@/rotas/AppRotas";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { clienteDeTeste, renderizarApp, RotaAtual } from "../../../tests/utils/renderizar";

const ROTA = "/app/materiais/1/analise";

/** Conta as chamadas à rota da análise (trocar de perfil não pode chamar). */
function contarChamadas() {
  const corpos: unknown[] = [];
  const ouvir = async ({ request }: { request: Request }) => {
    if (request.method === "POST" && request.url.includes("/analysis")) {
      corpos.push(await request.clone().json());
    }
  };
  servidorMock.events.on("request:start", ouvir);
  return corpos;
}

async function abrir(rota = ROTA, pagina = "") {
  const r = renderizarApp(rota, { pagina });
  // O primeiro teste carrega o chunk da página (lazy): espera mais.
  await screen.findByRole("heading", { level: 1, name: "Rolamento fictício" }, { timeout: 15_000 });
  return r;
}

const tabelaPerfis = () =>
  screen.getByRole("table", { name: "ES, PP, EM e situação do saldo em cada perfil" });

function linhaDoPerfil(nome: string) {
  return within(tabelaPerfis())
    .getAllByRole("row")
    .find((r) => within(r).queryByRole("rowheader")?.textContent?.startsWith(nome));
}

describe("Analisar material", () => {
  // A página é lazy e traz o Recharts: a primeira importação a frio é lenta no jsdom.
  beforeAll(async () => {
    await import("./TelaAnaliseMaterial");
  }, 60_000);

  afterEach(() => servidorMock.events.removeAllListeners());

  it(
    "mostra os 4 perfis com os números do motor (matriz PAY 83,9%)",
    { timeout: 30_000 },
    async () => {
      await abrir();
      const esperado: Record<string, string[]> = {
        "Motor Agro MRO": ["1", "7", "19"],
        Conservador: ["4", "9", "19"],
        "Maior proteção": ["5", "11", "26"],
        "Com risco": ["1", "7", "8"],
      };
      for (const [nome, valores] of Object.entries(esperado)) {
        const celulas = within(linhaDoPerfil(nome)!).getAllByRole("cell");
        expect(celulas.slice(0, 3).map((c) => c.textContent)).toEqual(valores);
      }
      expect(
        within(linhaDoPerfil("Maior proteção")!).getByText("Abaixo do PP"),
      ).toBeInTheDocument();
      expect(within(linhaDoPerfil("Com risco")!).getByText("Acima do máximo")).toBeInTheDocument();
      expect(screen.getAllByText("Matriz PAY · 83,9%").length).toBeGreaterThan(0);
      expect(screen.getByRole("region", { name: "Conclusão" })).toHaveTextContent(
        "No perfil Motor Agro MRO, o saldo de 10 UN está acima do PP de 7 UN.",
      );
    },
  );

  it("trocar de perfil não chama o backend e atualiza frase, cartões e linha marcada", async () => {
    await abrir();
    const corpos = contarChamadas();
    await userEvent.click(screen.getByRole("button", { name: "Maior proteção" }));
    expect(screen.getByRole("button", { name: "Maior proteção" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "No perfil Maior proteção, o saldo de 10 UN está abaixo do PP de 11 UN. Hora de repor.",
    );
    const cartoes = screen.getByRole("list", { name: "O que o perfil escolhido propõe" });
    expect(cartoes).toHaveTextContent("Ponto de pedido11 UN+4 UN vs. Motor");
    expect(cartoes).toHaveTextContent("Estoque máximo26 UN+7 UN vs. Motor");
    expect(linhaDoPerfil("Maior proteção")).toHaveAttribute("aria-current", "true");
    expect(screen.getByTestId("rota-atual")).toHaveTextContent(`${ROTA}?perfil=protection`);
    expect(corpos).toEqual([]);
  });

  it("chips de perfil funcionam pelo teclado", async () => {
    await abrir();
    const chip = screen.getByRole("button", { name: "Conservador" });
    chip.focus();
    await userEvent.keyboard("{Enter}");
    expect(chip).toHaveAttribute("aria-pressed", "true");
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Maior proteção" })).toHaveFocus();
    await userEvent.keyboard(" ");
    expect(screen.getByRole("button", { name: "Maior proteção" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("simular NS chama o backend com a fração e mostra os números de 95%", async () => {
    await abrir();
    const corpos = contarChamadas();
    await userEvent.click(screen.getByRole("button", { name: "Simular outro NS" }));
    const campo = screen.getByLabelText("NS simulado (%)");
    await userEvent.clear(campo);
    await userEvent.type(campo, "95");
    await userEvent.click(screen.getByRole("button", { name: "Simular" }));
    await waitFor(() =>
      expect(within(linhaDoPerfil("Motor Agro MRO")!).getAllByRole("cell")[0]).toHaveTextContent(
        "2",
      ),
    );
    expect(corpos).toContainEqual({ service_level: "0.95" });
    expect(within(linhaDoPerfil("Maior proteção")!).getAllByRole("cell")[2]).toHaveTextContent(
      "30",
    );
    expect(screen.getByRole("button", { name: "Simulado · 95%" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("NS fora do formato não chama o backend e explica no campo", async () => {
    await abrir();
    const corpos = contarChamadas();
    await userEvent.click(screen.getByRole("button", { name: "Simular outro NS" }));
    const campo = screen.getByLabelText("NS simulado (%)");
    await userEvent.clear(campo);
    await userEvent.type(campo, "40");
    await userEvent.click(screen.getByRole("button", { name: "Simular" }));
    expect(
      screen.getByText("Informe zero ou um nível de 50% a menos de 100%, com até duas casas."),
    ).toBeInTheDocument();
    // O campo é recriado no erro (a tremida recomeça): busca de novo.
    expect(screen.getByLabelText("NS simulado (%)")).toHaveAttribute("aria-invalid", "true");
    expect(corpos).toEqual([]);
  });

  it("NC e ND aparecem com motivo em 'Como o motor chegou'", async () => {
    await abrir();
    const detalhes = screen.getByText("Como o motor chegou a esses números").closest("details")!;
    expect(detalhes).not.toHaveAttribute("open");
    await userEvent.click(screen.getByText("Como o motor chegou a esses números"));
    const tabela = within(detalhes).getByRole("table");
    expect(within(tabela).getAllByText("ND").length).toBeGreaterThan(0);
    expect(within(tabela).getAllByText("ND · cliente não informou").length).toBe(3);
    expect(within(tabela).getByText("NC · falta ES do horizonte e referência")).toBeInTheDocument();
    const escolhida = within(tabela)
      .getAllByRole("row")
      .filter((r) => r.textContent?.endsWith("Escolhido"));
    expect(escolhida.map((r) => within(r).getByRole("rowheader").textContent)).toEqual([
      "Motor Estatístico Agro MRO",
      "Motor Estatístico Agro MRO",
      "Motor Estatístico Agro MRO · EM-03",
    ]);
  });

  it("sem LT: leitura só física, política NC com motivo (nunca zero)", async () => {
    await abrir(ROTA, "?analise=sem_lt");
    expect(screen.getByText(/Leitura só física/)).toHaveTextContent(
      "NC · falta o prazo de reposição (LT)",
    );
    const cartoes = screen.getByRole("list", { name: "O que o perfil escolhido propõe" });
    expect(within(cartoes).getAllByText("NC · falta o prazo de reposição (LT)")).toHaveLength(3);
    expect(cartoes).toHaveTextContent("Saldo oficial10 UN");
  });

  it("sem datas nos Dados Mestres: bloqueado com os motivos do motor", async () => {
    renderizarApp(ROTA, { pagina: "?analise=sem_md" });
    expect(
      await screen.findByRole("heading", { name: "Sem datas nos Dados Mestres" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Corrija Data inicial do saldo em Dados Mestres.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Importar Dados Mestres" })).toHaveAttribute(
      "href",
      "/app/importar",
    );
  });

  it("erro: mostra o motivo, permite tentar de novo e mantém os filtros", async () => {
    renderizarApp(`${ROTA}?perfil=risk`, { pagina: "?mock=erro" });
    const alerta = await screen.findByRole("alert");
    expect(alerta).toHaveTextContent("Não foi possível carregar a análise.");
    expect(within(alerta).getByRole("button", { name: "Tentar de novo" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Com risco" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await userEvent.click(screen.getByRole("button", { name: "Simular outro NS" }));
    await userEvent.type(screen.getByLabelText("NS simulado (%)"), "5");
    expect(screen.getByLabelText("NS simulado (%)")).toHaveValue("955");
  });

  it("carregando: esqueleto", async () => {
    renderizarApp(ROTA, { pagina: "?mock=carregando" });
    expect(await screen.findByRole("status", { name: "Carregando a análise" })).toBeInTheDocument();
  });

  it("material inexistente: 404 com caminho de volta", async () => {
    renderizarApp(ROTA, { pagina: "?analise=nao_encontrado" });
    expect(
      await screen.findByRole("heading", { name: "Material não encontrado" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir para Materiais" })).toHaveAttribute(
      "href",
      "/app/materiais",
    );
  });

  it("local: o mesmo SKU em ALMOX-02 abre com saldo negativo preservado", async () => {
    await abrir(`${ROTA}?perfil=conservative`);
    const locais = screen.getByRole("group", { name: "Local" });
    expect(within(locais).getByRole("link", { name: "ALMOX-01" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    await userEvent.click(within(locais).getByRole("link", { name: "ALMOX-02" }));
    await waitFor(() =>
      expect(screen.getByRole("region", { name: "Conclusão" })).toHaveTextContent(
        "No perfil Conservador, o saldo de -2 UN está negativo.",
      ),
    );
    expect(screen.getByTestId("rota-atual")).toHaveTextContent(
      "/app/materiais/6/analise?perfil=conservative",
    );
    expect(screen.getAllByText("Saldo negativo").length).toBeGreaterThanOrEqual(4);
  });

  it("Voltar leva para quem abriu a página, com os filtros", async () => {
    render(
      <QueryClientProvider client={clienteDeTeste()}>
        <MemoryRouter
          initialEntries={[{ pathname: ROTA, state: { de: "/app/materiais?filtro=abaixo_pp" } }]}
        >
          <AppRotas />
          <RotaAtual />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("link", { name: "Voltar" })).toHaveAttribute(
      "href",
      "/app/materiais?filtro=abaixo_pp",
    );
  });

  it("Levar o perfil para o plano manda perfil e NS e avisa; a ficha abre com volta para cá", async () => {
    const corpos: unknown[] = [];
    servidorMock.events.on("request:start", ({ request }) => {
      if (request.method === "POST" && request.url.includes("/planejamento/simulacoes")) {
        void request
          .clone()
          .json()
          .then((j) => corpos.push(j));
      }
    });
    await abrir(`${ROTA}?perfil=risk`);
    const acoes = screen.getByRole("region", { name: "Ações" });
    expect(within(acoes).getByRole("link", { name: "Abrir a ficha do material" })).toHaveAttribute(
      "href",
      "/app/materiais/1",
    );
    await userEvent.click(
      within(acoes).getByRole("button", { name: "Levar o perfil Com risco para o plano" }),
    );
    expect(await within(acoes).findByRole("status")).toHaveTextContent(
      "Proposta guardada no plano",
    );
    expect(within(acoes).getByRole("link", { name: "Abrir o plano" })).toHaveAttribute(
      "href",
      "/app/planejamento?filtro=ready",
    );
    expect(corpos).toEqual([{ material_id: 1, perfil: "risk", service_level: null }]);
    servidorMock.events.removeAllListeners();
  });

  it("em 390 px as tabelas largas rolam dentro do próprio quadro, não a página", async () => {
    await abrir();
    for (const tabela of screen.getAllByRole("table", { hidden: true })) {
      if (!/min-w-\[/.test(tabela.className)) continue;
      expect(tabela.parentElement).toHaveClass("overflow-x-auto");
    }
    expect(screen.getByRole("heading", { level: 1 }).closest(".min-w-0")).not.toBeNull();
  });

  it("acessibilidade: sem violações sérias", { timeout: 30_000 }, async () => {
    const { container } = await abrir();
    await userEvent.click(screen.getByText("Como o motor chegou a esses números"));
    expect(await violacoesSerias(container)).toEqual([]);
  });
});
