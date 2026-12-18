/**
 * Ficha do material com o mock (saída do serviço real sobre a massa do Laboratório R01) e as
 * fotos em memória (material 1 começa com 2). Upload com File e FormData do Node
 * (tests/utils/upload.ts), como no Importar dados.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import type { PaginaMateriais } from "@/api/tipos";
import { servidorMock } from "@/mocks/servidor";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";
import { arquivoDeTeste, usarFormDataDoNode } from "../../../tests/utils/upload";

usarFormDataDoNode();

const JPEG = (nome = "nova.jpg", bytes = 10) => arquivoDeTeste(nome, "image/jpeg", bytes);

async function abrir(rota = "/app/materiais/1", pagina = "") {
  const r = renderizarApp(rota, { pagina });
  await screen.findByRole("heading", { level: 1, name: "Rolamento fictício" }, { timeout: 15_000 });
  return r;
}

const galeria = () => screen.getByRole("region", { name: /Fotos do material/ });
const miniaturas = () => within(galeria()).queryAllByRole("button", { name: /^Ver foto/ });
const campoDeArquivo = () => galeria().querySelector<HTMLInputElement>('input[type="file"]')!;

describe("Ficha do material", () => {
  beforeAll(async () => {
    await import("./TelaFichaMaterial");
    await import("../materiais/TelaMateriais");
  }, 60_000);

  it("mostra o que a API manda: frase, termômetro, indicadores, dados mestres com origem e ND", async () => {
    await abrir();
    expect(screen.getByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "No perfil salvo (Maior proteção), o saldo de 10 UN está abaixo do PP de 11 UN. Consumo médio de 1,2 UN/dia cobre 8,3 dias.",
    );
    const termometro = screen.getByRole("region", { name: "Onde o saldo está hoje" });
    expect(termometro).toHaveTextContent("▲Abaixo do PP");
    for (const t of ["Saldo10 UN", "ES5 UN", "PP11 UN", "EM26 UN"]) {
      expect(termometro).toHaveTextContent(t);
    }
    const indicadores = screen.getByRole("region", { name: "Indicadores do período" });
    for (const t of ["1,20 UN/dia", "1,81 UN", "2,5 dias", "20,6 UN", "8,3 dias", "21,26/ano"]) {
      expect(indicadores).toHaveTextContent(t);
    }
    const md = screen.getByRole("region", { name: "Dados mestres e parâmetros" });
    expect(md).toHaveTextContent("Saldo oficialcliente10 UN em 30/09/2026");
    expect(md).toHaveTextContent("Prazo de reposição (LT)planejamento5 dias");
    expect(md).toHaveTextContent("ND · inteiro usa 1");
    expect(screen.getByRole("region", { name: "Cadastro técnico" })).toHaveTextContent(
      "Cadastro ainda não importado",
    );
    expect(screen.getByRole("region", { name: "Pedidos em aberto" })).toHaveTextContent(
      "Nenhum pedido importado",
    );
    expect(screen.getByRole("link", { name: "Analisar e planejar" })).toHaveAttribute(
      "href",
      "/app/materiais/1/analise",
    );
    expect(screen.getByRole("button", { name: "Editar cadastro" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });

  it("pedidos em aberto: totais, lista por data e atrasado, sem mexer no saldo", async () => {
    await abrir("/app/materiais/1", "?ficha=pedidos");
    const pedidos = screen.getByRole("region", { name: "Pedidos em aberto" });
    expect(pedidos).toHaveTextContent(
      "2 pedidos somando 8 UN e R$ 1.250,00 (1 sem valor). 1 está atrasado.",
    );
    const linhas = within(pedidos).getAllByRole("row").slice(1);
    expect(linhas.map((l) => l.textContent)).toEqual([
      "02/11/2026Atrasado5 UN4500012345Fornecedor ExemploR$ 1.250,00",
      "10/01/20273 UN———",
    ]);
    expect(pedidos).toHaveTextContent("Pedidos não entram no saldo nem no cálculo");
    expect(screen.getByRole("region", { name: "Onde o saldo está hoje" })).toHaveTextContent(
      "Saldo10 UN",
    );
  });

  it("galeria: capa anunciada, foto grande com alt e troca de foto aberta", async () => {
    await abrir();
    expect(miniaturas().map((b) => b.getAttribute("aria-label"))).toEqual([
      "Ver foto 1, capa",
      "Ver foto 2",
    ]);
    expect(
      await within(galeria()).findByRole("img", { name: "Rolamento fictício, foto 1 de 2 (capa)" }),
    ).toHaveAttribute("src");
    await userEvent.click(miniaturas()[1]!);
    expect(miniaturas()[1]).toHaveAttribute("aria-pressed", "true");
    expect(
      await within(galeria()).findByRole("img", { name: "Rolamento fictício, foto 2 de 2" }),
    ).toBeInTheDocument();
  });

  it("adiciona até 3 e o botão some; a quarta é recusada", async () => {
    await abrir("/app/materiais/2");
    const usuario = userEvent.setup();
    for (const nome of ["a.jpg", "b.jpg", "c.jpg"]) {
      expect(within(galeria()).getByRole("button", { name: "Adicionar foto" })).toBeEnabled();
      await usuario.upload(campoDeArquivo(), JPEG(nome));
      await within(galeria()).findByRole("status");
      await waitFor(() =>
        expect(miniaturas().length).toBe(["a.jpg", "b.jpg", "c.jpg"].indexOf(nome) + 1),
      );
    }
    expect(within(galeria()).queryByRole("button", { name: "Adicionar foto" })).toBeNull();
    await usuario.upload(campoDeArquivo(), JPEG("quarta.jpg"));
    expect(await within(galeria()).findByRole("alert")).toHaveTextContent(
      "Este material já tem 3 fotos. Remova ou troque uma delas.",
    );
    expect(miniaturas()).toHaveLength(3);
  });

  it("erro de tamanho e de tipo aparecem em texto humano (front e backend)", async () => {
    await abrir("/app/materiais/2");
    const usuario = userEvent.setup({ applyAccept: false });
    await usuario.upload(campoDeArquivo(), JPEG("grande.jpg", 5 * 1024 * 1024 + 1));
    expect(await within(galeria()).findByRole("alert")).toHaveTextContent(
      "A imagem tem mais de 5 MB. Reduza o tamanho e envie de novo.",
    );
    await usuario.upload(campoDeArquivo(), arquivoDeTeste("nota.txt", "text/plain"));
    expect(within(galeria()).getByRole("alert")).toHaveTextContent(
      "Esse arquivo não é uma imagem JPG, PNG ou WebP. Escolha outra imagem.",
    );
    // O tipo declarado passou, mas o backend leu o conteúdo e recusou (415).
    servidorMock.use(
      http.post("/api/v1/materials/:id/images", () =>
        HttpResponse.json(
          {
            detail: {
              code: "image_type_not_supported",
              message: "Esse arquivo não é uma imagem JPG, PNG ou WebP. Escolha outra imagem.",
            },
          },
          { status: 415 },
        ),
      ),
    );
    await usuario.upload(campoDeArquivo(), JPEG("disfarcado.jpg"));
    await waitFor(() =>
      expect(within(galeria()).getByRole("alert")).toHaveTextContent(
        "Esse arquivo não é uma imagem JPG, PNG ou WebP.",
      ),
    );
    expect(miniaturas()).toHaveLength(0);
  });

  it("espaço abaixo de 80%: nenhum aviso de armazenamento", async () => {
    await abrir();
    await within(galeria()).findByRole("img", { name: /foto 1 de 2/ });
    expect(within(galeria()).queryByText(/Seu espaço/)).toBeNull();
  });

  it("espaço em 80% ou mais: aviso com o uso que o backend mandou", async () => {
    await abrir("/app/materiais/1", "?armazenamento=aviso");
    expect(await within(galeria()).findByText(/Seu espaço está em 84%/)).toHaveTextContent(
      "Seu espaço está em 84% (8,4 GB de 10 GB). Remova fotos que não usa para não travar os próximos envios.",
    );
  });

  it("espaço cheio: aviso e o envio recusado mostra a mensagem do backend", async () => {
    await abrir("/app/materiais/2", "?armazenamento=cheio");
    expect(await within(galeria()).findByText(/chegou ao limite \(10 GB de 10 GB\)/)).toBeVisible();
    const usuario = userEvent.setup();
    await usuario.upload(campoDeArquivo(), JPEG("mais.jpg"));
    expect(await within(galeria()).findByRole("alert")).toHaveTextContent(
      "Seu espaço chegou ao limite de 10 GB (fotos e planilhas guardadas).",
    );
    expect(miniaturas()).toHaveLength(0);
  });

  it("foto que não carrega: a reserva aparece no lugar", async () => {
    await abrir();
    const foto = await within(galeria()).findByRole("img", { name: /foto 1 de 2/ });
    fireEvent.error(foto);
    expect(await within(galeria()).findByText("Não foi possível mostrar a foto.")).toBeVisible();
  });

  it("Usar como capa reordena e o cartão em Materiais passa a mostrar a nova capa", async () => {
    const { cliente } = renderizarApp("/app/materiais?q=000000123456");
    const usuario = userEvent.setup();
    const cartao = await screen.findByRole(
      "link",
      { name: "Rolamento 6205 2RS, Almox. central: abrir a ficha" },
      { timeout: 15_000 },
    );
    const capaNaLista = () =>
      cliente
        .getQueriesData<PaginaMateriais>({ queryKey: ["materiais"] })
        .flatMap(([, d]) => d?.itens ?? [])[0]?.capa?.image_id;
    expect(capaNaLista()).toBe(1);

    // Clique no cartão abre a ficha, com volta para a lista filtrada.
    await usuario.click(cartao);
    await screen.findByRole(
      "heading",
      { level: 1, name: "Rolamento fictício" },
      { timeout: 15_000 },
    );
    expect(screen.getByRole("link", { name: "Voltar" })).toHaveAttribute(
      "href",
      "/app/materiais?q=000000123456",
    );

    await usuario.click(miniaturas()[1]!);
    await usuario.click(within(galeria()).getByRole("button", { name: "Usar como capa" }));
    expect(await within(galeria()).findByRole("status")).toHaveTextContent(
      "Capa trocada. O cartão em Materiais já mostra a nova miniatura.",
    );
    expect(miniaturas()[0]).toHaveAccessibleName("Ver foto 1, capa");

    await usuario.click(screen.getByRole("link", { name: "Voltar" }));
    await waitFor(() => expect(capaNaLista()).toBe(2));
    const novoCartao = await screen.findByRole("link", {
      name: "Rolamento 6205 2RS, Almox. central: abrir a ficha",
    });
    await waitFor(() => expect(novoCartao.querySelector("img")).not.toBeNull());
  });

  it("remover pede confirmação, recompacta e devolve o foco à galeria", async () => {
    await abrir();
    const usuario = userEvent.setup();
    await usuario.click(within(galeria()).getByRole("button", { name: "Remover" }));
    const dialogo = await screen.findByRole("alertdialog", { name: "Remover a foto 1?" });
    expect(dialogo).toHaveTextContent("Ela é a capa: a próxima foto passa a ser a capa");
    await usuario.click(within(dialogo).getByRole("button", { name: "Cancelar" }));
    expect(miniaturas()).toHaveLength(2);

    await usuario.click(within(galeria()).getByRole("button", { name: "Remover" }));
    await usuario.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Remover foto" }),
    );
    expect(await within(galeria()).findByText("Foto removida.")).toBeInTheDocument();
    await waitFor(() => expect(miniaturas()).toHaveLength(1));
    expect(miniaturas()[0]).toHaveAccessibleName("Ver foto 1, capa");
    await waitFor(() => expect(document.activeElement).toBe(miniaturas()[0]));
  });

  it("sem datas no MD: parte calculada NC com motivo; galeria e dados mestres continuam", async () => {
    await abrir("/app/materiais/1", "?ficha=sem_md");
    expect(
      screen.getByRole("heading", { name: "Sem datas nos Dados Mestres" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Corrija Data inicial do saldo em Dados Mestres.")).toBeInTheDocument();
    const indicadores = screen.getByRole("region", { name: "Indicadores do período" });
    expect(within(indicadores).getAllByText(/NC · sem datas nos Dados Mestres/)).toHaveLength(6);
    expect(indicadores).not.toHaveTextContent(/\b0 UN/);
    expect(screen.getByRole("region", { name: "Dados mestres e parâmetros" })).toHaveTextContent(
      "Saldo oficialcliente10 UN",
    );
    expect(within(galeria()).getByRole("button", { name: "Trocar foto" })).toBeInTheDocument();
  });

  it("termômetro parcial diz o que falta (sem LT)", async () => {
    await abrir("/app/materiais/1", "?ficha=sem_lt");
    const termometro = screen.getByRole("region", { name: "Onde o saldo está hoje" });
    expect(termometro).toHaveTextContent("Termômetro parcial: faltam ES, PP, EM.");
    expect(termometro).toHaveTextContent("Saldo10 UN");
    expect(termometro).toHaveTextContent("NC · falta o prazo de reposição (LT)");
  });

  it("NC com o porquê: o balão diz o que falta nos dados e leva à Saúde dos dados", async () => {
    const usuario = userEvent.setup();
    await abrir("/app/materiais/1", "?ficha=sem_lt");
    const termometro = screen.getByRole("region", { name: "Onde o saldo está hoje" });
    await usuario.click(
      within(termometro).getByRole("button", { name: "Por que PP está sem cálculo?" }),
    );
    const balao = await screen.findByRole("dialog");
    expect(balao).toHaveTextContent("Falta o lead time (prazo de reposição).");
    expect(within(balao).getByRole("link", { name: "Ver em Saúde dos dados" })).toHaveAttribute(
      "href",
      "/app/saude-dados",
    );
  });

  it("sem pendência nos dados, o NC não ganha o porquê", async () => {
    await abrir("/app/materiais/1");
    expect(screen.queryByRole("button", { name: /está sem cálculo\?/ })).not.toBeInTheDocument();
  });

  it("material que não existe no espaço: estado vazio com volta a Materiais", async () => {
    renderizarApp("/app/materiais/9999");
    expect(
      await screen.findByRole("heading", { name: "Material não encontrado" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir para Materiais" })).toHaveAttribute(
      "href",
      "/app/materiais",
    );
  });

  it("acessibilidade: sem violações sérias", { timeout: 30_000 }, async () => {
    const { container } = await abrir();
    await within(galeria()).findByRole("img", { name: /foto 1 de 2/ });
    expect(await violacoesSerias(container)).toEqual([]);
  });
});
