/**
 * Importar dados (F1-9): fluxo de Dados mestres e de Movimentos com o mock (mesmo formato e
 * mesmas regras do backend: tudo ou nada, 409 arquivo_ja_confirmado, 422 carga_bloqueada),
 * estados, plano e acessibilidade.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { File as FileNode } from "node:buffer";

import type { ConclusaoImportacao } from "@/api/tipos";
import { fraseDaConclusao } from "@/componentes/FaixaConclusao";
import { servidorMock } from "@/mocks/servidor";
import { render } from "@testing-library/react";
import { renderizarApp } from "../../../tests/utils/renderizar";
import { violacoesSerias } from "../../../tests/utils/acessibilidade";

import { FRASES_IMPORTACAO } from "./textos";

/** Fluxos longos (vários passos e axe) sob a carga do check. */
const FLUXO_LONGO = 20_000;
type Usuario = ReturnType<typeof userEvent.setup>;

/*
 * Upload nos testes: o FormData e o File do jsdom perdem o nome do arquivo ao passar pelo
 * fetch do Node (chega "blob" no mock). Aqui usamos os do próprio Node, que é o que o
 * navegador faz de verdade. Só neste arquivo.
 */
beforeAll(async () => {
  const FormDataNode = (await new Response(new URLSearchParams("a=1")).formData())
    .constructor as typeof FormData;
  vi.stubGlobal("FormData", FormDataNode);
});
afterAll(() => {
  vi.unstubAllGlobals();
});

async function abrir(pagina = "", rota = "/app/importar") {
  const r = renderizarApp(rota, { pagina });
  await screen.findByRole("heading", { level: 1, name: "Importar dados" });
  return r;
}

async function abrirComPainel(pagina = "", rota = "/app/importar") {
  const r = await abrir(pagina, rota);
  await screen.findByRole("heading", { name: "Cargas anteriores" });
  return r;
}

const planilha = (nome = "materiais_sap_nov.xlsx", bytes = 2_202_009) =>
  new FileNode([new Uint8Array(bytes)], nome, {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  }) as unknown as File;

const campoDeArquivo = (container: HTMLElement) =>
  container.querySelector<HTMLInputElement>('input[type="file"]')!;

async function enviar(container: HTMLElement, usuario: Usuario, nome?: string) {
  await usuario.upload(campoDeArquivo(container), planilha(nome));
  await screen.findByText("✓ Arquivo lido");
}

async function ateAPrevia(
  container: HTMLElement,
  usuario: Usuario,
  titulo = "5 linhas pedem correção",
) {
  await enviar(container, usuario);
  await usuario.click(screen.getByRole("button", { name: "Continuar para as colunas" }));
  await screen.findByText(/Lembramos do seu último mapeamento/);
  await usuario.click(screen.getByRole("button", { name: "Ver prévia" }));
  await screen.findByRole("heading", { name: titulo });
}

async function corrigir(usuario: Usuario, rotulo: string, valor: string) {
  const campo = screen.getByRole("textbox", { name: rotulo });
  await usuario.clear(campo);
  await usuario.type(campo, `${valor}{Enter}`);
  await waitFor(() => expect(screen.queryByText("Conferindo a correção…")).not.toBeInTheDocument());
}

/** Corrige os 5 erros do mock dos Dados mestres. */
async function corrigirTudoMd(usuario: Usuario) {
  await corrigir(usuario, "Linha 37, Preço médio", "12,50");
  await corrigir(usuario, "Linha 214, Código", "000000999001");
  await corrigir(usuario, "Linha 402, Código", "000000451181");
  await corrigir(usuario, "Linha 633, Preço médio", "45,00");
  await corrigir(usuario, "Linha 790, Local", "1001");
  await screen.findByRole("heading", { name: "Todas as linhas foram corrigidas" });
}

describe("Importar dados: painel", () => {
  it("cabeçalho, abas (Movimentos disponível) e histórico; sem frase quando já há MD", async () => {
    await abrirComPainel();
    expect(
      screen.getByText(
        "Envie a planilha do jeito que o ERP exporta. Nada é gravado antes da sua confirmação.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Conclusão" })).not.toBeInTheDocument();
    const abas = within(screen.getByRole("tablist", { name: "Tipo de carga" })).getAllByRole("tab");
    expect(abas.map((a) => a.textContent)).toEqual([
      "1Dados mestresComece por aqui",
      "2Movimentos",
      "3Pedidos em aberto",
    ]);
    expect(screen.getByRole("list", { name: "Etapas da importação" })).toBeInTheDocument();

    const historico = screen.getByRole("region", { name: "Cargas anteriores" });
    const linhas = within(historico).getAllByRole("row").slice(1);
    expect(linhas.map((l) => l.textContent)).toEqual([
      "04/11/2026 · 14:12Movimentosmovimentos_sap_jul-out.xlsx4.312✓ ConcluídaHugo S.",
      "04/11/2026 · 13:58Dados mestresmateriais_sap_out.xlsx806✓ ConcluídaHugo S.",
      "04/11/2026 · 13:41Dados mestresmateriais_sap_out.xlsx806● Cancelada · nada gravadoHugo S.",
    ]);
    expect(await violacoesSerias(document.body)).toEqual([]);
  });

  it("Movimentos e Pedidos em aberto têm o fluxo", async () => {
    await abrirComPainel();
    const usuario = userEvent.setup();
    await usuario.click(screen.getByRole("tab", { name: /Movimentos/ }));
    expect(
      await screen.findByRole("button", { name: /Arraste a planilha de movimentos aqui/ }),
    ).toBeInTheDocument();
    await usuario.click(screen.getByRole("tab", { name: /Pedidos em aberto/ }));
    expect(
      await screen.findByRole("button", { name: /Arraste a planilha de pedidos em aberto aqui/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Pedidos não entram no saldo nem no cálculo/)).toBeInTheDocument();
  });

  it("aba que a API marca como indisponível mostra Em breve", async () => {
    servidorMock.use(
      http.get("/api/v1/importacao", () =>
        HttpResponse.json({
          conclusao: null,
          abas: [
            { dataset: "master_data", disponivel: true },
            { dataset: "movements", disponivel: true },
            { dataset: "pipeline", disponivel: false },
          ],
          posicoes_atuais: null,
          historico: [],
        }),
      ),
    );
    await abrir("", "/app/importar?aba=pipeline");
    expect(
      await screen.findByText(/A carga de pedidos em aberto ainda não está disponível/),
    ).toBeInTheDocument();
  });

  it("?aba=movements (link da Visão geral) abre na aba Movimentos", async () => {
    await abrirComPainel("", "/app/importar?aba=movements");
    expect(screen.getByRole("tab", { name: /Movimentos/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("Baixar planilha modelo baixa o arquivo pronto da API, sem depender do plano", async () => {
    const criar = vi.fn(() => "blob:modelo");
    const revogar = vi.fn();
    Object.assign(URL, { createObjectURL: criar, revokeObjectURL: revogar });
    await abrirComPainel("?plano=somente_leitura");
    const botao = screen.getByRole("button", { name: /Baixar planilha modelo/ });
    expect(botao).not.toHaveAttribute("aria-disabled");
    await userEvent.setup().click(botao);
    await waitFor(() => expect(criar).toHaveBeenCalled());
  });
});

describe("Importar dados: Dados mestres (Arquivo → Colunas → Prévia → Concluído)", () => {
  it(
    "envia, confere as colunas lembradas, corrige as linhas e só então confirma (tudo ou nada)",
    async () => {
      const { container } = await abrirComPainel();
      const usuario = userEvent.setup();

      // Passo 1: ERP e arquivo. Sem arquivo, não continua.
      expect(screen.getByRole("button", { name: "Continuar para as colunas" })).toBeDisabled();
      expect(screen.getByText(/\.xlsx, \.csv ou \.txt · até 15 MB/)).toBeInTheDocument();
      await usuario.click(screen.getByRole("button", { name: /TOTVS/ }));
      expect(screen.getByRole("button", { name: /TOTVS/ })).toHaveAttribute("aria-pressed", "true");
      await enviar(container, usuario);
      expect(screen.getByText("materiais_sap_nov.xlsx")).toBeInTheDocument();
      expect(screen.getByText("2,1 MB · 818 linhas · 1 aba (MARA_MARD)")).toBeInTheDocument();
      expect(await violacoesSerias(document.body)).toEqual([]);

      // Passo 2: colunas reconhecidas e lembradas pela API.
      await usuario.click(screen.getByRole("button", { name: "Continuar para as colunas" }));
      expect(
        (await screen.findByText(/Lembramos do seu último mapeamento/)).parentElement,
      ).toHaveTextContent(
        "Lembramos do seu último mapeamento (SAP, carga de 04/11/2026). 9 de 18 campos já estão ligados; confira os que pedem atenção.",
      );
      expect(screen.getByRole("combobox", { name: "Coluna para Código" })).toHaveValue("MATNR");
      expect(screen.getByRole("combobox", { name: "Coluna para Saldo máximo" })).toHaveDisplayValue(
        "Nenhuma coluna encontrada",
      );
      expect(screen.getAllByText("▲ Confira").length).toBeGreaterThan(0);
      expect(await violacoesSerias(document.body)).toEqual([]);

      // Passo 3: prévia com os erros do backend; sem "Substituir tudo" nos Dados mestres.
      await usuario.click(screen.getByRole("button", { name: "Ver prévia" }));
      expect(
        await screen.findByRole("heading", { name: "5 linhas pedem correção" }),
      ).toBeInTheDocument();
      expect(
        screen.getByText("Número com duas vírgulas. Use 12,50 ou 1250,00."),
      ).toBeInTheDocument();
      expect(screen.queryByRole("radio", { name: /Substituir tudo/ })).not.toBeInTheDocument();
      expect(screen.getByText(/Acrescentar e atualizar:/)).toBeInTheDocument();
      const confirmar = screen.getByRole("button", { name: "Confirmar importação de 813 linhas" });
      expect(confirmar).toBeDisabled();
      expect(screen.getByText("Corrija as linhas com erro para confirmar.")).toBeInTheDocument();
      expect(await violacoesSerias(document.body)).toEqual([]);

      // Correção que o backend não aceita continua com o motivo.
      await corrigir(usuario, "Linha 402, Código", "000000451180");
      expect(
        screen.getByText("Repetido no mesmo local (já está na linha 118). Apague um dos dois."),
      ).toBeInTheDocument();
      await corrigirTudoMd(usuario);
      expect(screen.getAllByText("Corrigida")).toHaveLength(5);

      // Confirmar: recibo e resumo grande (locais pelo código, como o backend manda).
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 818 linhas" }),
      );
      expect(
        await screen.findByRole("heading", { name: "818 posições em 3 locais" }),
      ).toBeInTheDocument();
      expect(screen.getByText("Dados mestres importados")).toBeInTheDocument();
      expect(screen.getByText("R$ 2,4 mi")).toBeInTheDocument();
      expect(screen.getByText("1001, 2001, 3001")).toBeInTheDocument();
      expect(screen.getByText("12 sem preço")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Ver minha Visão geral" })).toHaveAttribute(
        "href",
        "/app/visao-geral",
      );
      expect(await violacoesSerias(document.body)).toEqual([]);

      await usuario.click(screen.getByRole("button", { name: "Importar movimentos" }));
      expect(screen.getByRole("tab", { name: /Movimentos/ })).toHaveAttribute(
        "aria-selected",
        "true",
      );
    },
    FLUXO_LONGO,
  );

  it("formato e tamanho errados avisam antes de enviar", async () => {
    const { container } = await abrirComPainel();
    const usuario = userEvent.setup({ applyAccept: false });
    await usuario.upload(campoDeArquivo(container), planilha("materiais.xls", 10));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Formato não aceito. Envie .xlsx, .csv ou .txt.",
    );
    await usuario.upload(campoDeArquivo(container), planilha("grande.xlsx", 15 * 1024 * 1024 + 1));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "O arquivo passa do limite de 15 MB.",
    );
    expect(screen.queryByText("✓ Arquivo lido")).not.toBeInTheDocument();
  });

  it("erro do backend na leitura aparece junto da área do arquivo", async () => {
    servidorMock.use(
      http.post("/api/v1/importacao/arquivos", () =>
        HttpResponse.json(
          {
            detail: {
              code: "arquivo_recusado",
              message: 'A coluna "Código" aparece duas vezes. Deixe só uma e envie de novo.',
              arquivo_id: "00000000-0000-4000-8000-000000000099",
            },
          },
          { status: 422 },
        ),
      ),
    );
    const { container } = await abrirComPainel();
    await userEvent.setup().upload(campoDeArquivo(container), planilha());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      'A coluna "Código" aparece duas vezes. Deixe só uma e envie de novo.',
    );
  });

  it(
    "409 arquivo_ja_confirmado: mostra a carga que já existe, sem reenviar",
    async () => {
      let confirmacoes = 0;
      servidorMock.use(
        http.post("/api/v1/importacao/arquivos/:id/confirmar", () => {
          confirmacoes += 1;
          return HttpResponse.json(
            {
              detail: {
                code: "arquivo_ja_confirmado",
                message: "Este arquivo já foi confirmado. Veja a carga no histórico.",
                carga_id: "carga-existente",
              },
            },
            { status: 409 },
          );
        }),
        http.get("/api/v1/importacao/cargas/carga-existente", () =>
          HttpResponse.json({
            carga_id: "carga-existente",
            estado: "concluida",
            gravadas: 806,
            total: 806,
            percentual: "100",
            resumo: {
              posicoes: 806,
              locais: 3,
              nomes_locais: ["1001", "2001", "3001"],
              valor_estoque: null,
              sem_preco: 0,
            },
            motivo: null,
          }),
        ),
      );
      const { container } = await abrirComPainel();
      const usuario = userEvent.setup();
      await ateAPrevia(container, usuario);
      await corrigirTudoMd(usuario);
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 818 linhas" }),
      );
      expect(
        await screen.findByRole("heading", { name: "806 posições em 3 locais" }),
      ).toBeInTheDocument();
      expect(screen.getByText(/Este arquivo já tinha sido confirmado/)).toBeInTheDocument();
      expect(confirmacoes).toBe(1);
    },
    FLUXO_LONGO,
  );

  it(
    "422 carga_bloqueada: nada gravado, volta para a prévia com os erros lidos de novo da API",
    async () => {
      servidorMock.use(
        http.post("/api/v1/importacao/arquivos/:id/confirmar", () =>
          HttpResponse.json(
            {
              detail: {
                code: "carga_bloqueada",
                message:
                  "Há linhas com erro; nenhuma foi aplicada. Corrija na prévia e confirme de novo.",
                carga_id: "carga-bloqueada",
                erros: [],
              },
            },
            { status: 422 },
          ),
        ),
      );
      const { container } = await abrirComPainel();
      const usuario = userEvent.setup();
      await ateAPrevia(container, usuario);
      await corrigirTudoMd(usuario);
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 818 linhas" }),
      );
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Há linhas com erro; nenhuma foi aplicada. Corrija na prévia e confirme de novo.",
      );
      expect(screen.queryByText("Dados mestres importados")).not.toBeInTheDocument();
      expect(
        screen.getByRole("heading", { name: "Todas as linhas foram corrigidas" }),
      ).toBeInTheDocument();
    },
    FLUXO_LONGO,
  );

  it(
    "?carga=falha (500): gravação incerta, pede para conferir o histórico, nada repetido sozinho",
    async () => {
      let confirmacoes = 0;
      servidorMock.events.on("request:start", ({ request }) => {
        if (request.method === "POST" && request.url.endsWith("/confirmar")) confirmacoes += 1;
      });
      const { container } = await abrirComPainel("?carga=falha");
      const usuario = userEvent.setup();
      await ateAPrevia(container, usuario);
      await corrigirTudoMd(usuario);
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 818 linhas" }),
      );
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Não sabemos se a importação foi gravada. Confira em Cargas anteriores antes de enviar de novo.",
      );
      await new Promise((r) => setTimeout(r, 300));
      expect(confirmacoes).toBe(1);
      servidorMock.events.removeAllListeners();
    },
    FLUXO_LONGO,
  );

  it(
    "falha de rede ao confirmar não promete nada (gravação incerta)",
    async () => {
      servidorMock.use(
        http.post("/api/v1/importacao/arquivos/:id/confirmar", () => HttpResponse.error()),
      );
      const { container } = await abrirComPainel();
      const usuario = userEvent.setup();
      await ateAPrevia(container, usuario);
      await corrigirTudoMd(usuario);
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 818 linhas" }),
      );
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Não sabemos se a importação foi gravada. Confira em Cargas anteriores antes de enviar de novo.",
      );
    },
    FLUXO_LONGO,
  );
});

describe("Importar dados: depois da carga", () => {
  it(
    "a barra superior (locais) e a Visão geral leem de novo da API",
    async () => {
      const lidas: string[] = [];
      servidorMock.events.on("request:start", ({ request }) => {
        const caminho = new URL(request.url).pathname;
        if (request.method === "GET" && /\/api\/v1\/(me|visao-geral)$/.test(caminho))
          lidas.push(caminho);
      });
      const { container } = await abrirComPainel();
      const usuario = userEvent.setup();
      await ateAPrevia(container, usuario);
      await corrigirTudoMd(usuario);
      const antes = lidas.filter((c) => c.endsWith("/me")).length;
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 818 linhas" }),
      );
      await screen.findByRole("heading", { name: "818 posições em 3 locais" });
      await waitFor(() =>
        expect(lidas.filter((c) => c.endsWith("/me")).length).toBeGreaterThan(antes),
      );
      servidorMock.events.removeAllListeners();
    },
    FLUXO_LONGO,
  );
});

describe("Importar dados: Movimentos", () => {
  it(
    "fluxo de movimentos: acrescentar × substituir com o texto das posições atuais; o modo e o mapeamento vão para a API",
    async () => {
      const corpos: Record<string, unknown> = {};
      servidorMock.events.on("request:start", ({ request }) => {
        const caminho = new URL(request.url).pathname;
        if (request.method === "POST" && /previa|confirmar/.test(caminho)) {
          void request
            .clone()
            .json()
            .then((j) => (corpos[caminho.split("/").pop()!] = j));
        }
        if (request.method === "POST" && caminho.endsWith("/arquivos")) {
          void request
            .clone()
            .formData()
            .then((f) => (corpos.dataset = f.get("dataset")));
        }
      });
      const { container } = await abrirComPainel("", "/app/importar?aba=movements");
      const usuario = userEvent.setup();
      await enviar(container, usuario, "movimentos.csv");
      await usuario.click(screen.getByRole("button", { name: "Continuar para as colunas" }));
      const tipo = await screen.findByRole("combobox", {
        name: "Coluna para Código do tipo no ERP",
      });
      await usuario.selectOptions(tipo, "");
      await usuario.click(screen.getByRole("button", { name: "Ver prévia" }));
      await screen.findByRole("heading", { name: "2 linhas pedem correção" });
      expect(
        screen.getByText("Tipo Z61 sem mapeamento; use Entrada ou Saída."),
      ).toBeInTheDocument();
      expect(
        screen.getByText(
          /Todos os movimentos atuais saem e ficam só os do arquivo \(as 806 posições continuam\)/,
        ),
      ).toBeInTheDocument();
      await corrigir(usuario, "Linha 88, Entrada ou saída", "Saída");
      await corrigir(usuario, "Linha 1204, Quantidade", "1");
      await usuario.click(screen.getByRole("radio", { name: /Substituir tudo/ }));
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 4.312 linhas" }),
      );
      expect(await screen.findByText("Movimentos importados")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Importar movimentos" })).not.toBeInTheDocument();
      expect(corpos.dataset).toBe("movements");
      expect(corpos.previa).toMatchObject({ mapeamento: { code: "MATNR", external_type: null } });
      expect(corpos.confirmar).toEqual({ modo: "replace" });
      servidorMock.events.removeAllListeners();
      expect(await violacoesSerias(document.body)).toEqual([]);
    },
    FLUXO_LONGO,
  );
});

describe("Importar dados: Pedidos em aberto", () => {
  it(
    "fluxo de pedidos: substituir a lista, resumo com pedidos, valor e atrasados",
    async () => {
      const corpos: Record<string, unknown> = {};
      servidorMock.events.on("request:start", ({ request }) => {
        const caminho = new URL(request.url).pathname;
        if (request.method === "POST" && caminho.endsWith("/confirmar")) {
          void request
            .clone()
            .json()
            .then((j) => (corpos.confirmar = j));
        }
        if (request.method === "POST" && caminho.endsWith("/arquivos")) {
          void request
            .clone()
            .formData()
            .then((f) => (corpos.dataset = f.get("dataset")));
        }
      });
      const { container } = await abrirComPainel("", "/app/importar?aba=pipeline");
      const usuario = userEvent.setup();
      await enviar(container, usuario, "pedidos.xlsx");
      await usuario.click(screen.getByRole("button", { name: "Continuar para as colunas" }));
      await screen.findByRole("combobox", { name: "Coluna para Entrega prevista" });
      await usuario.click(screen.getByRole("button", { name: "Ver prévia" }));
      await screen.findByRole("heading", { name: "1 linha pede correção" });
      expect(
        screen.getByText("Quantidade deve ser maior que zero. Pedido já entregue não entra."),
      ).toBeInTheDocument();
      expect(
        screen.getByText(/os já entregues, saem\. Saldo e movimentos não mudam/),
      ).toBeInTheDocument();
      await corrigir(usuario, "Linha 17, Quantidade em aberto", "2");
      await usuario.click(screen.getByRole("radio", { name: /Substituir tudo/ }));
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 32 linhas" }),
      );
      expect(await screen.findByText("Pedidos em aberto importados")).toBeInTheDocument();
      expect(
        screen.getByRole("heading", { name: "32 pedidos em 24 posições" }),
      ).toBeInTheDocument();
      expect(screen.getByText("4 atrasados")).toBeInTheDocument();
      expect(screen.getByText(/em pedidos \(3 sem valor\)/)).toBeInTheDocument();
      expect(corpos.dataset).toBe("pipeline");
      expect(corpos.confirmar).toEqual({ modo: "replace" });
      servidorMock.events.removeAllListeners();
      expect(await violacoesSerias(document.body)).toEqual([]);
    },
    FLUXO_LONGO,
  );
});

/** Portão: segura a resposta do mock até o teste liberar. */
function portao() {
  let abrir: () => void = () => {};
  const aberto = new Promise<void>((r) => (abrir = r));
  return { abrir, aberto };
}

describe("Importar dados: feedback visual", () => {
  it(
    "envio com barra de progresso, Lendo a planilha… nas colunas e na prévia, e as etapas da confirmação",
    async () => {
      const envio = portao();
      const colunas = portao();
      const confirma = portao();
      servidorMock.use(
        http.post("/api/v1/importacao/arquivos", async () => {
          await envio.aberto;
          return undefined; // segue para o handler normal do mock
        }),
        http.get("/api/v1/importacao/arquivos/:id/colunas", async () => {
          await colunas.aberto;
          return undefined;
        }),
        http.post("/api/v1/importacao/arquivos/:id/confirmar", async () => {
          await confirma.aberto;
          return undefined;
        }),
      );
      const { container } = await abrirComPainel();
      const usuario = userEvent.setup();

      // Envio: barra com a % (o servidor ainda não respondeu).
      await usuario.upload(campoDeArquivo(container), planilha());
      expect(
        await screen.findByRole("progressbar", { name: "Envio da planilha" }),
      ).toBeInTheDocument();
      envio.abrir();
      await screen.findByText("✓ Arquivo lido");

      // Colunas: "Lendo a planilha…" enquanto a API reconhece as colunas.
      await usuario.click(screen.getByRole("button", { name: "Continuar para as colunas" }));
      expect(await screen.findByText("Lendo a planilha…")).toBeInTheDocument();
      colunas.abrir();
      await screen.findByText(/Lembramos do seu último mapeamento/);
      await usuario.click(screen.getByRole("button", { name: "Ver prévia" }));
      await screen.findByRole("heading", { name: "5 linhas pedem correção" });
      await corrigirTudoMd(usuario);

      // Confirmação: Validando → Gravando → Pronto, com o número de linhas.
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 818 linhas" }),
      );
      const lista = await screen.findByRole("list", { name: "Etapas da confirmação" });
      expect(within(lista).getAllByRole("listitem")[0]).toHaveTextContent(
        "Validando 818 linhas… (em andamento)",
      );
      await waitFor(
        () =>
          expect(within(lista).getAllByRole("listitem")[1]).toHaveTextContent(
            "Gravando 818 posições… (em andamento)",
          ),
        { timeout: 3000 },
      );
      confirma.abrir();
      expect(
        await screen.findByRole("heading", { name: "818 posições em 3 locais" }),
      ).toBeInTheDocument();
      const final = screen.getByRole("list", { name: "Etapas da confirmação" });
      expect(
        within(final)
          .getAllByRole("listitem")
          .map((l) => l.textContent),
      ).toEqual([
        "Validando 818 linhas (concluída)",
        "Gravando 818 posições (concluída)",
        "Pronto (concluída)",
      ]);
      expect(await violacoesSerias(document.body)).toEqual([]);
    },
    FLUXO_LONGO,
  );

  it(
    "422 carga_bloqueada marca a validação como não concluída",
    async () => {
      servidorMock.use(
        http.post("/api/v1/importacao/arquivos/:id/confirmar", () =>
          HttpResponse.json(
            {
              detail: {
                code: "carga_bloqueada",
                message:
                  "Há linhas com erro; nenhuma foi aplicada. Corrija na prévia e confirme de novo.",
                carga_id: "x",
                erros: [],
              },
            },
            { status: 422 },
          ),
        ),
      );
      const { container } = await abrirComPainel();
      const usuario = userEvent.setup();
      await ateAPrevia(container, usuario);
      await corrigirTudoMd(usuario);
      await usuario.click(
        screen.getByRole("button", { name: "Confirmar importação de 818 linhas" }),
      );
      const lista = await screen.findByRole("list", { name: "Etapas da confirmação" });
      await waitFor(() =>
        expect(within(lista).getAllByRole("listitem")[0]).toHaveTextContent("(não concluída)"),
      );
    },
    FLUXO_LONGO,
  );
});

describe("Importar dados: estados e plano", () => {
  it("?mock=carregando mostra skeleton com status", async () => {
    await abrir("?mock=carregando");
    expect(screen.getByRole("status", { name: "Carregando a importação" })).toBeInTheDocument();
  });

  it("?mock=erro mostra a mensagem curta e Tentar de novo", async () => {
    await abrir("?mock=erro");
    const alerta = await screen.findByRole("alert");
    expect(alerta).toHaveTextContent("Não foi possível carregar a importação.");
    expect(within(alerta).getByRole("button", { name: "Tentar de novo" })).toBeInTheDocument();
  });

  it("?mock=vazio: frase para começar pelos dados mestres e nenhuma carga", async () => {
    await abrir("?mock=vazio");
    expect(await screen.findByText("Nenhuma carga ainda.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "Comece pelos dados mestres: eles dizem quais materiais existem em cada local. Sem eles, movimentos e pedidos não têm onde se encaixar.",
    );
  });

  it("?plano=somente_leitura bloqueia enviar o arquivo, com o motivo", async () => {
    await abrirComPainel("?plano=somente_leitura");
    const area = screen.getByRole("button", { name: /Arraste a planilha de dados mestres aqui/ });
    expect(area).toHaveAttribute("aria-disabled", "true");
    expect(screen.getAllByText("Seu espaço está em somente leitura").length).toBeGreaterThan(0);
  });
});

describe("Importar dados: frase por conclusao.tipo", () => {
  it("comecar_pelos_dados_mestres com e sem minutos", () => {
    const com: ConclusaoImportacao = {
      tipo: "comecar_pelos_dados_mestres",
      valores: { minutos_estimados: 1 },
    };
    const { container, rerender } = render(<p>{fraseDaConclusao(com, FRASES_IMPORTACAO)}</p>);
    expect(container).toHaveTextContent("Leva cerca de 1 minuto.");
    rerender(
      <p>
        {fraseDaConclusao(
          { tipo: "comecar_pelos_dados_mestres", valores: { minutos_estimados: null } },
          FRASES_IMPORTACAO,
        )}
      </p>,
    );
    expect(container).not.toHaveTextContent("Leva");
  });
});
