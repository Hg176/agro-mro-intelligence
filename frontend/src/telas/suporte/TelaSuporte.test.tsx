/** Suporte: abrir chamado, conversar, resolver, envio incerto, bloqueado, estados e a11y. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { reiniciarSuporte } from "@/mocks/handlers/suporte";
import { servidorMock } from "@/mocks/servidor";
import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

beforeEach(() => reiniciarSuporte());

const abrir = (rota = "/app/suporte", pagina = "") => renderizarApp(rota, { pagina });
const enviar = () => screen.findByRole("button", { name: "Enviar chamado" });

async function preencher(usuario: ReturnType<typeof userEvent.setup>) {
  await usuario.selectOptions(await screen.findByLabelText("Assunto"), "Números e cálculo");
  await usuario.type(screen.getByLabelText("Título"), "ES diferente");
  await usuario.type(screen.getByLabelText("Mensagem"), "Item 0130 no ALM1");
}

describe("Suporte", () => {
  it("mostra a frase, os chamados com a situação e as respostas rápidas", async () => {
    abrir();
    expect(await screen.findByRole("region", { name: "Conclusão" })).toHaveTextContent(
      "A equipe respondeu 1 chamado seu.",
    );
    expect(screen.getByRole("link", { name: "Abrir a resposta" })).toHaveAttribute(
      "href",
      "/app/suporte?chamado=12",
    );
    const lista = within(screen.getByRole("list", { name: "Seus chamados" }));
    expect(
      lista.getByRole("link", { name: /A coluna Local não foi reconhecida.*Respondido/ }),
    ).toHaveAttribute("href", "/app/suporte?chamado=12");
    expect(lista.getByText("Resolvido")).toBeInTheDocument();
    expect(screen.getByText("Por onde começo a importar?")).toBeInTheDocument();
  });

  it("abre um chamado e cai na conversa dele", async () => {
    const usuario = userEvent.setup();
    abrir();
    await preencher(usuario);
    await usuario.click(await enviar());
    expect(
      await screen.findByRole("heading", { level: 1, name: "ES diferente" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Conversa" })).toHaveTextContent("Item 0130 no ALM1");
    expect(screen.getByText("Com a equipe")).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Todos os chamados" }));
    expect(await screen.findByRole("link", { name: /ES diferente/ })).toBeInTheDocument();
  });

  it("campos vazios: diz o que falta e não envia", async () => {
    const usuario = userEvent.setup();
    abrir();
    await usuario.click(await enviar());
    expect(screen.getByLabelText("Assunto")).toBeInvalid();
    expect(screen.getByLabelText("Título")).toHaveAccessibleDescription("Escreva um título curto.");
    expect(screen.getByLabelText("Mensagem")).toHaveAccessibleDescription("Conte o que aconteceu.");
    expect(screen.getByTestId("rota-atual")).toHaveTextContent("/app/suporte");
  });

  it("envio sem resposta: avisa que é incerto, guarda o texto e não repete sozinho", async () => {
    let tentativas = 0;
    servidorMock.use(
      http.post(`${location.origin}/api/v1/suporte/chamados`, () => {
        tentativas += 1;
        return HttpResponse.error();
      }),
    );
    const usuario = userEvent.setup();
    abrir();
    await preencher(usuario);
    await usuario.click(await enviar());
    expect(await screen.findByRole("alert")).toHaveTextContent("Veja em Seus chamados");
    expect(screen.getByLabelText("Mensagem")).toHaveValue("Item 0130 no ALM1");
    expect(tentativas).toBe(1);
  });

  it("limite de envios: mostra a mensagem do servidor", async () => {
    const message = "Você enviou muitas mensagens seguidas. Espere 40 min e tente de novo.";
    servidorMock.use(
      http.post(`${location.origin}/api/v1/suporte/chamados`, () =>
        HttpResponse.json({ detail: { code: "muitas_tentativas", message } }, { status: 429 }),
      ),
    );
    const usuario = userEvent.setup();
    abrir();
    await preencher(usuario);
    await usuario.click(await enviar());
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });

  it("conversa: resolve e reabre escrevendo", async () => {
    const usuario = userEvent.setup();
    abrir("/app/suporte?chamado=12");
    const conversa = await screen.findByRole("list", { name: "Conversa" });
    expect(within(conversa).getAllByRole("listitem")).toHaveLength(2);
    expect(conversa).toHaveTextContent("Equipe Agro MRO");
    await usuario.click(screen.getByRole("button", { name: "Marcar como resolvido" }));
    expect(await screen.findByText("Resolvido")).toBeInTheDocument();
    await usuario.type(
      screen.getByLabelText("Voltou a acontecer? Escreva para reabrir"),
      "Aconteceu de novo",
    );
    await usuario.click(screen.getByRole("button", { name: "Enviar mensagem" }));
    expect(await screen.findByText("Com a equipe")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("Sua mensagem")).toHaveValue(""));
  });

  it("chamado que não é da pessoa: mensagem e volta para a lista", async () => {
    abrir("/app/suporte?chamado=999");
    expect(await screen.findByRole("alert")).toHaveTextContent("Chamado não encontrado.");
    expect(screen.getByRole("link", { name: "Todos os chamados" })).toBeInTheDocument();
  });

  it("conta bloqueada abre o suporte, só com as respostas que ela consegue seguir", async () => {
    abrir("/app/suporte", "?plano=bloqueado");
    expect(await enviar()).toBeEnabled();
    expect(screen.getByText("Por que minha conta está só para consulta?")).toBeInTheDocument();
    expect(screen.queryByText("Por onde começo a importar?")).not.toBeInTheDocument();
  });

  it("só promete 1 dia útil para quem assina", async () => {
    const { unmount } = abrir();
    expect(await screen.findByText(/em até 1 dia útil/)).toBeInTheDocument();
    unmount();
    abrir("/app/suporte", "?plano=demonstracao");
    await enviar();
    expect(screen.queryByText(/em até 1 dia útil/)).not.toBeInTheDocument();
  });

  it("vazio e erro", async () => {
    const { unmount } = abrir("/app/suporte", "?mock=vazio");
    expect(await screen.findByText(/Nenhum chamado ainda/)).toBeInTheDocument();
    unmount();
    abrir("/app/suporte", "?mock=erro");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Não foi possível carregar o suporte.",
    );
  });

  it.each(["/app/suporte", "/app/suporte?chamado=12"])(
    "sem violações sérias de acessibilidade em %s",
    async (rota) => {
      abrir(rota);
      await screen.findByRole("button", { name: /Enviar (chamado|mensagem)/ });
      expect(await violacoesSerias(document.body)).toEqual([]);
    },
  );
});
