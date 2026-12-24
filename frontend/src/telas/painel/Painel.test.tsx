/** Painel da equipe: quem entra, a confirmação pelo link, cada tela, as ações e a11y. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { fecharPainelNoMock, reiniciarPainel } from "@/mocks/handlers/admin";
import { servidorMock } from "@/mocks/servidor";
import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

beforeAll(async () => {
  await import("@/telas/painel/RotasPainel");
}, 60_000);
beforeEach(() => reiniciarPainel());

const API = `${location.origin}/api/v1/admin`;
const TOKEN = "t".repeat(43);
const abrir = (rota: string, pagina = "") => renderizarApp(rota, { pagina });
const titulo = (nome: string) => screen.findByRole("heading", { level: 1, name: nome });
const rota = () => screen.getByTestId("rota-atual");
const menu = () => within(screen.getByRole("navigation", { name: "Menu do painel" }));

describe("Acesso ao painel", () => {
  it("quem não é da equipe vê a mesma página de endereço errado", async () => {
    abrir("/admin/chamados", "?painel=cliente");
    expect(await titulo("Página não encontrada")).toBeInTheDocument();
    expect(screen.queryByText(/painel/i)).toBeNull();
  });

  it("sem sessão vai para Entrar e volta para a tela pedida", async () => {
    abrir("/admin/clientes/21", "?sessao=deslogado");
    await waitFor(() => expect(rota()).toHaveTextContent("/entrar?volta=%2Fadmin%2Fclientes%2F21"));
  });

  it("abrir /admin sem sessão volta do login para a fila", async () => {
    abrir("/admin", "?sessao=deslogado");
    await waitFor(() => expect(rota()).toHaveTextContent("/entrar?volta=%2Fadmin%2Fchamados"));
  });

  it("falta confirmar: manda o link, sem mostrar nada de cliente antes", async () => {
    const usuario = userEvent.setup();
    abrir("/admin", "?painel=fechado");
    expect(await titulo("Confirme que é você")).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Menu do painel" })).toBeNull();
    await usuario.click(screen.getByRole("button", { name: "Enviar link para h***@exemplo.test" }));
    expect(await screen.findByText(/Link enviado para/)).toHaveTextContent(
      "Link enviado para h***@exemplo.test. Ele vale 15 minutos",
    );
    expect(await violacoesSerias(document.body)).toEqual([]);
  });

  it("servidor sem envio de e-mail: explica e não oferece o botão", async () => {
    abrir("/admin/chamados", "?painel=sem-email");
    expect(await screen.findByRole("alert")).toHaveTextContent("e-mail está desligado");
    expect(screen.queryByRole("button", { name: /link/ })).toBeNull();
  });

  it("o link do e-mail é usado uma vez, some do endereço e abre na fila", async () => {
    const tokens: unknown[] = [];
    servidorMock.events.on("request:start", ({ request }) => {
      if (request.url.endsWith("/acesso/confirmar")) {
        void request
          .clone()
          .json()
          .then((c) => tokens.push(c));
      }
    });
    abrir(`/admin/confirmar#token=${TOKEN}`, "?painel=fechado");
    expect(await titulo("Chamados")).toBeInTheDocument();
    expect(rota()).toHaveTextContent(/^\/admin\/chamados$/);
    expect(tokens).toEqual([{ token: TOKEN }]);
    servidorMock.events.removeAllListeners();
  });

  it.each([
    ["da equipe", "?painel=fechado", "Confirme que é você"],
    ["comum", "?painel=cliente", "Página não encontrada"],
  ])("link que chegou cortado, conta %s: não fica em branco", async (_quem, pagina, esperado) => {
    abrir("/admin/confirmar#token=abc", pagina);
    expect(await titulo(esperado)).toBeInTheDocument();
    expect(rota()).toHaveTextContent(/^\/admin\/chamados$/);
  });

  it.each([
    ["vencido", "Não foi possível abrir", "Este link venceu"],
    ["outro", "Abra no mesmo navegador", "no mesmo navegador em que você pediu"],
  ])("link %s: explica e oferece outro", async (link, h1, texto) => {
    abrir(`/admin/confirmar#token=${TOKEN}`, `?painel=fechado&link=${link}`);
    expect(await titulo(h1)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(texto);
    expect(screen.getByRole("button", { name: "Enviar outro link" })).toBeInTheDocument();
  });

  it("venceu no meio do uso: volta a pedir a confirmação e esquece os dados", async () => {
    const usuario = userEvent.setup();
    const { cliente } = abrir("/admin/chamados");
    await titulo("Chamados");
    fecharPainelNoMock();
    await usuario.click(menu().getByRole("link", { name: /Clientes/ }));
    expect(await titulo("Confirme que é você")).toBeInTheDocument();
    await waitFor(() => expect(cliente.getQueriesData({ queryKey: ["painel"] })).toEqual([]));
  });

  it("Fechar o painel exige confirmar de novo", async () => {
    const usuario = userEvent.setup();
    abrir("/admin/chamados");
    await titulo("Chamados");
    await usuario.click(menu().getByRole("button", { name: "Fechar o painel" }));
    expect(await titulo("Confirme que é você")).toBeInTheDocument();
  });

  it("o atalho no menu do sistema só existe para a equipe", async () => {
    const { unmount } = abrir("/app/suporte");
    await titulo("Fale com a equipe");
    expect(screen.queryByRole("link", { name: "Painel da equipe" })).toBeNull();
    unmount();
    abrir("/app/suporte", "?equipe=sim");
    expect(await screen.findByRole("link", { name: "Painel da equipe" })).toHaveAttribute(
      "href",
      "/admin/chamados",
    );
  });
});

describe("Chamados", () => {
  it("a fila mostra quem espera, há quanto tempo e o que passou do prazo", async () => {
    abrir("/admin/chamados");
    const fila = within(await screen.findByRole("list", { name: "Esperando resposta" }));
    const linhas = fila.getAllByRole("link");
    expect(linhas).toHaveLength(2);
    expect(linhas[0]).toHaveTextContent("A coluna Local não foi reconhecida");
    expect(linhas[0]).toHaveTextContent("Passou de 1 dia útil");
    expect(linhas[1]).toHaveTextContent("Espera há 3 h");
    expect(linhas[1]).not.toHaveTextContent("Passou");
    expect(screen.getByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "2 chamados esperam resposta. O mais antigo está na fila há 2 dias.",
    );
    expect(screen.getByRole("link", { name: "Atender o próximo" })).toHaveAttribute(
      "href",
      "/admin/chamados/31",
    );
    expect(await menu().findByRole("link", { name: "Chamados 2" })).toBeInTheDocument();
  });

  it("troca de lista e mostra os respondidos", async () => {
    const usuario = userEvent.setup();
    abrir("/admin/chamados");
    await usuario.click(await screen.findByRole("button", { name: /^Respondidos/ }));
    const lista = await screen.findByRole("list", { name: "Respondidos" });
    await waitFor(() => expect(lista).toHaveTextContent("Boleto não chegou"));
    expect(rota()).toHaveTextContent("lista=respondido");
  });

  it("conversa com o cliente ao lado: responde, avisa e a fila anda", async () => {
    const usuario = userEvent.setup();
    abrir("/admin/chamados/31");
    await titulo("A coluna Local não foi reconhecida");
    const ficha = within(screen.getByRole("region", { name: "Marina Campos" }));
    expect(ficha.getByText("Ativo")).toBeInTheDocument();
    expect(ficha.getByText("24/12/2026 · 07:32")).toBeInTheDocument(); // último acesso
    expect(ficha.getByText("22/12/2026 · 14:05")).toBeInTheDocument(); // última importação
    await usuario.type(screen.getByLabelText("Sua resposta"), "Escolha Depósito no passo Colunas.");
    await usuario.click(screen.getByRole("button", { name: "Enviar resposta" }));
    expect(await screen.findByText(/Resposta enviada/)).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Conversa" })).toHaveTextContent(
      "Escolha Depósito no passo Colunas.",
    );
    expect(screen.getByLabelText("Sua resposta")).toHaveValue("");
    await usuario.click(screen.getAllByRole("link", { name: "Voltar à fila" })[0]!);
    const fila = within(await screen.findByRole("list", { name: "Esperando resposta" }));
    await waitFor(() => expect(fila.getAllByRole("link")).toHaveLength(1));
  });

  it("resposta vazia não sai; sem resposta do servidor não repete e guarda o texto", async () => {
    let envios = 0;
    servidorMock.use(
      http.post(`${API}/chamados/31/respostas`, () => {
        envios += 1;
        return HttpResponse.error();
      }),
    );
    const usuario = userEvent.setup();
    abrir("/admin/chamados/31");
    const enviar = await screen.findByRole("button", { name: "Enviar resposta" });
    await usuario.click(enviar);
    expect(screen.getByLabelText("Sua resposta")).toHaveAccessibleDescription(
      "Escreva a resposta antes de enviar.",
    );
    expect(envios).toBe(0);
    await usuario.type(screen.getByLabelText("Sua resposta"), "Oi");
    await usuario.click(enviar);
    expect(await screen.findByRole("alert")).toHaveTextContent("antes de enviar de novo");
    expect(envios).toBe(1);
    expect(screen.getByLabelText("Sua resposta")).toHaveValue("Oi");
  });

  it("marca como resolvido", async () => {
    const usuario = userEvent.setup();
    abrir("/admin/chamados/32");
    await usuario.click(await screen.findByRole("button", { name: "Marcar como resolvido" }));
    expect(await screen.findByText(/Chamado resolvido/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Marcar como resolvido" })).toBeNull();
  });
});

describe("Clientes", () => {
  it("lista com plano, assinatura, itens, acesso e importação; busca e filtra", async () => {
    const usuario = userEvent.setup();
    abrir("/admin/clientes");
    const tabela = await screen.findByRole("table", { name: "Clientes" });
    const otavio = within(tabela).getByRole("row", { name: /Otávio Reis/ });
    for (const texto of ["Demonstração", "Sem assinatura", "10 de 10", "Nunca importou"]) {
      expect(otavio).toHaveTextContent(texto);
    }
    await usuario.click(screen.getByRole("button", { name: "Bloqueados" }));
    await waitFor(() => expect(screen.getByText("1 cliente")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Lívia Moura" })).toBeInTheDocument();
    await usuario.type(screen.getByLabelText("Buscar por nome ou e-mail"), "marina{Enter}");
    expect(await screen.findByText("Nenhum cliente encontrado")).toBeInTheDocument();
    expect(rota()).toHaveTextContent("busca=marina&filtro=bloqueado");
  });

  it("cancela a exclusão só depois de confirmar", async () => {
    const usuario = userEvent.setup();
    abrir("/admin/clientes/25");
    await titulo("Renato Dias");
    expect(screen.getByText(/Tudo será apagado em/)).toHaveTextContent("04/01/2027");
    await usuario.click(screen.getByRole("button", { name: "Cancelar a exclusão" }));
    const pergunta = within(await screen.findByRole("alertdialog"));
    await usuario.click(pergunta.getByRole("button", { name: "Voltar" }));
    expect(screen.getByText(/Tudo será apagado em/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Cancelar a exclusão" }));
    await usuario.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Cancelar a exclusão",
      }),
    );
    expect(await screen.findByText(/Exclusão cancelada/)).toBeInTheDocument();
    expect(screen.queryByText(/Tudo será apagado em/)).toBeNull();
  });

  it("desbloqueia; conta sem pendência não oferece ação", async () => {
    const usuario = userEvent.setup();
    const { unmount } = abrir("/admin/clientes/24");
    await usuario.click(await screen.findByRole("button", { name: "Desbloquear conta" }));
    await usuario.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Desbloquear conta",
      }),
    );
    expect(await screen.findByText("Conta desbloqueada.")).toBeInTheDocument();
    unmount();
    abrir("/admin/clientes/21");
    await titulo("Marina Campos");
    expect(screen.queryByRole("region", { name: "O que fazer nesta conta" })).toBeNull();
    expect(
      within(screen.getByRole("list", { name: "Faturas" })).getAllByRole("listitem"),
    ).toHaveLength(2);
  });

  it("endereço de cliente que não existe ou inválido", async () => {
    const { unmount } = abrir("/admin/clientes/999");
    expect(await screen.findByRole("alert")).toHaveTextContent("Cliente não encontrado");
    unmount();
    abrir("/admin/clientes/abc");
    expect(await titulo("Página não encontrada")).toBeInTheDocument();
  });
});

describe("Cobrança, saúde, números, registro e novidades", () => {
  it("cobrança: vencidas, perto de vencer e o aviso de ambiente de testes", async () => {
    abrir("/admin/cobranca");
    expect(await screen.findByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "1 fatura vencida, no total de R$ 100,00. 2 assinaturas ativas.",
    );
    expect(screen.getByRole("list", { name: "Faturas vencidas" })).toHaveTextContent(
      "Venceu em 12/12/2026, há 12 dias",
    );
    const perto = screen.getByRole("list", { name: "Perto de vencer" });
    expect(perto).toHaveTextContent("Próxima fatura em 25/12/2026, amanhã");
    expect(perto).toHaveTextContent("Cancelou: o acesso pago acaba em 31/12/2026, daqui a 7 dias");
    expect(screen.getByText(/ambiente de testes do Asaas/)).toBeInTheDocument();
  });

  it("saúde: sem informação nunca aparece como em ordem", async () => {
    servidorMock.use(
      http.get(`${API}/saude`, () =>
        HttpResponse.json({
          email: {
            estado: "ok",
            frase: "Os e-mails estão saindo.",
            na_fila: 0,
            falhas_7_dias: 0,
            ultimas_falhas: [],
          },
          calculo: {
            estado: "ok",
            frase: "Os cálculos estão em dia.",
            na_fila: 0,
            calculando: 0,
            falhas: 0,
            ultimas_falhas: [],
          },
          backup: {
            estado: "sem_informacao",
            frase: "Ainda não há registro de backup para mostrar.",
            em: null,
            fora_do_servidor: null,
          },
          disco: {
            estado: "sem_informacao",
            frase: "Não foi possível ler o disco.",
            livre_gb: null,
            total_gb: null,
            fracao_usada: null,
          },
          atencao: 0,
          sem_informacao: 2,
        }),
      ),
    );
    abrir("/admin/saude");
    expect(await screen.findByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "Nada pede atenção. Falta informação de 2 partes.",
    );
    const backup = screen.getByRole("region", { name: "Backup" });
    expect(backup).toHaveTextContent("Sem informação");
    expect(backup).not.toHaveTextContent("Em ordem");
    expect(screen.getByRole("region", { name: "Disco" })).not.toHaveTextContent("GB");
  });

  it("números: percentual do período e mês a mês; sem conta nova não vira 0%", async () => {
    const { unmount } = abrir("/admin/numeros");
    expect(await screen.findByText("6 das 19 contas novas")).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "dez/2026 9 3 1" })).toBeInTheDocument();
    unmount();
    abrir("/admin/numeros", "?mock=vazio");
    expect(await screen.findByText(/Nenhuma conta nova no período/)).toBeInTheDocument();
    expect(screen.queryByText("0%")).toBeNull();
  });

  it("uso: online, ativos, telas, quem parou e o caminho até a assinatura; vazio não quebra", async () => {
    const { unmount } = abrir("/admin/uso");
    const online = await screen.findByRole("list", { name: "Pessoas online" });
    expect(online).toHaveTextContent("Marina Campos");
    expect(online).toHaveTextContent("há 2 min");
    expect(screen.getByRole("list", { name: "Telas mais usadas" })).toHaveTextContent(
      "Visão geral412 · 38%",
    );
    expect(screen.getByRole("heading", { name: "2 contas pararam de entrar" })).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Contas que pararam de entrar" })).toHaveTextContent(
      "Parado há 18 dias",
    );
    expect(screen.getByText("Visitas na página inicial").nextSibling).toHaveTextContent("486");
    unmount();
    abrir("/admin/uso", "?mock=vazio");
    expect(
      await screen.findByText(/Ninguém usou o sistema nos últimos 10 minutos/),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Ninguém parou de entrar" })).toBeInTheDocument();
    expect(screen.getByText("Nenhuma tela aberta no período.")).toBeInTheDocument();
  });

  it("registro: diz quem fez o quê e aguenta conta já apagada", async () => {
    abrir("/admin/registro");
    const lista = await screen.findByRole("list", { name: "Registro" });
    expect(lista).toHaveTextContent("Hugo dos Santos respondeu o chamado 28 de Celso Prado");
    expect(lista).toHaveTextContent("cancelou a exclusão (conta 19, já apagada)");
  });

  it("novidade: pergunta antes, publica, recusa link de fora do combinado e tira do sino", async () => {
    const usuario = userEvent.setup();
    abrir("/admin/novidades");
    const publicar = await screen.findByRole("button", { name: "Publicar novidade" });
    await usuario.click(publicar);
    expect(screen.getByLabelText("Título")).toHaveAccessibleDescription("Escreva o título.");
    await usuario.type(screen.getByLabelText("Título"), "Chegou o painel");
    await usuario.type(screen.getByLabelText("Texto"), "Tudo num lugar só.");
    await usuario.type(screen.getByLabelText("Link (opcional)"), "http://fora.exemplo.test");
    const confirmar = async () => {
      await usuario.click(publicar);
      await usuario.click(await screen.findByRole("button", { name: "Publicar para todos" }));
    };
    await confirmar();
    expect(await screen.findByRole("alert")).toHaveTextContent("O link precisa começar com");
    expect(screen.getByLabelText("Título")).toHaveValue("Chegou o painel");
    await usuario.clear(screen.getByLabelText("Link (opcional)"));
    await confirmar();
    expect(await screen.findByText("Publicada no sino.")).toBeInTheDocument();
    const tirar = await screen.findByRole("button", { name: "Tirar do sino: Chegou o painel" });
    await usuario.click(tirar);
    await usuario.click(await screen.findByRole("button", { name: "Tirar do sino" }));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Tirar do sino: Chegou o painel" })).toBeNull(),
    );
  });
});

const TELAS = [
  ["/admin/chamados", "Chamados"],
  ["/admin/chamados/31", "A coluna Local não foi reconhecida"],
  ["/admin/clientes", "Clientes"],
  ["/admin/clientes/25", "Renato Dias"],
  ["/admin/cobranca", "Cobrança"],
  ["/admin/saude", "Saúde do sistema"],
  ["/admin/numeros", "Números do negócio"],
  ["/admin/uso", "Uso do sistema"],
  ["/admin/novidades", "Novidades"],
  ["/admin/registro", "Registro"],
] as const;

describe("Estados e acessibilidade", () => {
  it.each(TELAS)("%s sem violação séria", async (caminho, h1) => {
    abrir(caminho);
    await titulo(h1);
    await waitFor(() => expect(screen.queryByRole("status", { name: /^Carregando/ })).toBeNull());
    expect(await violacoesSerias(document.body)).toEqual([]);
  });

  it.each(TELAS.filter(([c]) => !/\d$/.test(c)))(
    "%s com erro oferece tentar de novo",
    async (caminho) => {
      abrir(caminho, "?mock=erro");
      expect(await screen.findByRole("button", { name: "Tentar de novo" })).toBeInTheDocument();
    },
  );

  it("no celular: abas embaixo com os números, e Mais abre o menu inteiro", async () => {
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      writable: true,
      value: (consulta: string) => ({
        matches: false,
        media: consulta,
        addEventListener: () => {},
        removeEventListener: () => {},
      }),
    });
    try {
      const usuario = userEvent.setup();
      abrir("/admin/clientes");
      const abas = within(await screen.findByRole("navigation", { name: "Atalhos" }));
      expect(await abas.findByRole("link", { name: "Chamados (2)" })).toBeInTheDocument();
      const lista = await screen.findByRole("list", { name: "Clientes" });
      expect(within(lista).getAllByRole("listitem")).toHaveLength(5);
      await usuario.click(abas.getByRole("button", { name: "Mais" }));
      const gaveta = within(await screen.findByRole("dialog", { name: "Menu do painel" }));
      await usuario.click(gaveta.getByRole("link", { name: "Registro" }));
      expect(await titulo("Registro")).toBeInTheDocument();
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    } finally {
      // @ts-expect-error volta ao jsdom sem matchMedia (layout de desktop)
      delete window.matchMedia;
    }
  });
});
