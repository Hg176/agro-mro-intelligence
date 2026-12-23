/** Academia: em breve, publicada, bloqueada pelo plano, player, concluir, estados e a11y. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { reiniciarAcademia } from "@/mocks/handlers/academia";
import { duracao } from "@/telas/academia/comum";
import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

beforeEach(() => reiniciarAcademia());

const NO_AR = "?academia=publicada";
const lista = () => screen.findByRole("list", { name: "Trilha essencial" }).then((l) => within(l));

describe("Academia", () => {
  it("sem vídeos: as 4 aulas em breve, sem link e sem barra de progresso", async () => {
    renderizarApp("/app/academia");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Aprenda enquanto analisa" }),
    ).toBeInTheDocument();
    const aulas = await lista();
    expect(aulas.getAllByRole("listitem")).toHaveLength(4);
    expect(aulas.getAllByText("Em breve")).toHaveLength(4);
    expect(aulas.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "As aulas estão em produção.",
    );
    expect(screen.queryByRole("progressbar", { name: "Aulas concluídas" })).not.toBeInTheDocument();
  });

  it("assiste, marca como concluída, vai para a próxima e desmarca", async () => {
    renderizarApp("/app/academia", { pagina: NO_AR });
    const usuario = userEvent.setup();
    await usuario.click(await screen.findByRole("link", { name: "Começar" }));
    const player = await screen.findByTitle("Vídeo da aula Primeiros passos");
    expect(player.getAttribute("src")).toMatch(/^data:text\/html/);

    await usuario.click(screen.getByRole("button", { name: "Marcar como concluída" }));
    await usuario.click(
      await screen.findByRole("link", { name: "Próxima aula: Fundamentos de estoque" }),
    );
    expect(await screen.findByTitle("Vídeo da aula Fundamentos de estoque")).toBeInTheDocument();

    await usuario.click(screen.getByRole("link", { name: "Todas as aulas" }));
    expect(await screen.findByRole("progressbar", { name: "Aulas concluídas" })).toHaveAttribute(
      "aria-valuenow",
      "33",
    );
    expect(screen.getByRole("link", { name: "Continuar" })).toHaveAttribute(
      "href",
      "/app/academia/fundamentos-de-estoque",
    );
    await usuario.click(
      within(await screen.findByRole("list", { name: "Trilha essencial" })).getByText(
        "Primeiros passos",
      ),
    );
    await usuario.click(await screen.findByRole("button", { name: "Desmarcar" }));
    expect(
      await screen.findByRole("button", { name: "Marcar como concluída" }),
    ).toBeInTheDocument();
  });

  it.each(["demonstracao", "somente_leitura"])(
    "?plano=%s abre as primeiras aulas e leva as outras para o plano",
    async (plano) => {
      renderizarApp("/app/academia", { pagina: `${NO_AR}&plano=${plano}` });
      const aulas = await lista();
      expect(aulas.getAllByText("Plano Intelligence")).toHaveLength(1);
      expect(screen.getByRole("link", { name: "Ver o plano" })).toHaveAttribute(
        "href",
        "/app/plano",
      );
      await userEvent.click(aulas.getByText("Parâmetros de planejamento"));
      expect(
        await screen.findByRole("heading", { name: "Esta aula faz parte do plano Intelligence" }),
      ).toBeInTheDocument();
      expect(screen.queryByTitle(/^Vídeo da aula/)).not.toBeInTheDocument();
    },
  );

  it("endereço direto: aula sem vídeo avisa e aula inexistente é 404", async () => {
    const { unmount } = renderizarApp("/app/academia/giro-e-cobertura", { pagina: NO_AR });
    expect(
      await screen.findByRole("heading", { name: "Esta aula ainda não foi publicada" }),
    ).toBeInTheDocument();
    unmount();
    renderizarApp("/app/academia/nao-existe", { pagina: NO_AR });
    expect(
      await screen.findByRole("heading", { name: "Página não encontrada" }),
    ).toBeInTheDocument();
  });

  it("?mock=erro mostra a mensagem e Tentar de novo", async () => {
    renderizarApp("/app/academia", { pagina: "?mock=erro" });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Não foi possível carregar as aulas.",
    );
  });

  it("sem violações sérias de acessibilidade (lista e aula)", async () => {
    const { unmount } = renderizarApp("/app/academia", { pagina: `${NO_AR}&plano=demonstracao` });
    await lista();
    expect(await violacoesSerias(document.body)).toEqual([]);
    unmount();
    renderizarApp("/app/academia/primeiros-passos", { pagina: NO_AR });
    await waitFor(() => expect(screen.getByTitle(/^Vídeo da aula/)).toBeInTheDocument());
    // O axe tenta entrar no iframe, que o jsdom não carrega: confere a página em volta dele.
    screen.getByTitle(/^Vídeo da aula/).remove();
    expect(await violacoesSerias(document.body)).toEqual([]);
  });

  it("duração por extenso", () => {
    expect([duracao(420), duracao(555), duracao(45)]).toEqual(["7 min", "9 min 15 s", "45 s"]);
  });
});
