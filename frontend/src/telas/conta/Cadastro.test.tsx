/**
 * Criar conta e Confirmar cadastro com o mock: ?opcoes=desligadas → cadastro fechado;
 * ?cadastro=limite → 429; ?link=vencido → 400; ?cadastro=existe → 409.
 */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { servidorMock } from "@/mocks/servidor";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

const TOKEN = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcd";
const rotaAtual = () => screen.getByTestId("rota-atual").textContent;

describe("Criar conta", () => {
  beforeAll(async () => {
    await import("./TelaCriarConta");
  }, 60_000);

  async function abrir(pagina = "?sessao=deslogado", rota = "/criar-conta") {
    const r = renderizarApp(rota, { pagina });
    await screen.findByRole("heading", { level: 1 }, { timeout: 15_000 });
    return r;
  }

  it("envia nome, e-mail, senha e a versão dos termos e mostra a frase do backend", async () => {
    let corpo: unknown = null;
    servidorMock.events.on("request:start", async ({ request }) => {
      if (request.url.endsWith("/api/v1/cadastro")) corpo = await request.clone().json();
    });
    const { container } = await abrir();
    await screen.findByRole("heading", { name: "Criar conta grátis" });
    expect(await violacoesSerias(container)).toEqual([]);
    expect(screen.getByText(/até 10 itens do MD, sem prazo/)).toBeInTheDocument();
    const usuario = userEvent.setup();
    await usuario.type(screen.getByLabelText("Nome"), "Ana Teste");
    await usuario.type(screen.getByLabelText("E-mail"), " ana@exemplo.test ");
    await usuario.type(screen.getByLabelText("Senha"), "uma frase boa de senha");
    await usuario.click(screen.getByRole("checkbox"));
    await usuario.click(screen.getByRole("button", { name: "Criar conta" }));
    expect(await screen.findByText(/Enviamos um link para o seu e-mail/)).toBeInTheDocument();
    expect(corpo).toEqual({
      nome: "Ana Teste",
      email: "ana@exemplo.test",
      senha: "uma frase boa de senha",
      termos: "mock-1",
    });
    servidorMock.events.removeAllListeners();
  });

  it("sem aceite dos termos: erro e Google desligado", async () => {
    await abrir();
    await screen.findByRole("heading", { name: "Criar conta grátis" });
    const usuario = userEvent.setup();
    expect(screen.getByRole("button", { name: "Criar conta com Google" })).toBeDisabled();
    await usuario.type(screen.getByLabelText("Nome"), "Ana Teste");
    await usuario.type(screen.getByLabelText("E-mail"), "ana@exemplo.test");
    await usuario.type(screen.getByLabelText("Senha"), "uma frase boa de senha");
    await usuario.click(screen.getByRole("button", { name: "Criar conta" }));
    expect(screen.getByText(/aceite os termos e a política de privacidade/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("checkbox"));
    const google = screen.getByRole("link", { name: "Criar conta com Google" });
    expect(google.getAttribute("href")).toBe(
      "/api/v1/sessao/google/inicio?criar_conta=true&termos=mock-1&volta=%2Fapp%2Fvisao-geral",
    );
  });

  it("429: a mensagem do backend", async () => {
    await abrir("?sessao=deslogado&cadastro=limite");
    await screen.findByRole("heading", { name: "Criar conta grátis" });
    const usuario = userEvent.setup();
    await usuario.type(screen.getByLabelText("Nome"), "Ana Teste");
    await usuario.type(screen.getByLabelText("E-mail"), "ana@exemplo.test");
    await usuario.type(screen.getByLabelText("Senha"), "uma frase boa de senha");
    await usuario.click(screen.getByRole("checkbox"));
    await usuario.click(screen.getByRole("button", { name: "Criar conta" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Muitos cadastros deste aparelho.");
  });

  it("cadastro fechado no backend: manda para Entrar", async () => {
    await abrir("?sessao=deslogado&opcoes=desligadas");
    expect(
      await screen.findByRole("heading", { name: "Cadastro ainda fechado" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir para Entrar" })).toHaveAttribute("href", "/entrar");
  });

  it("volta do Google com termos velhos: avisa", async () => {
    await abrir("?sessao=deslogado", "/criar-conta?erro=termos_desatualizados");
    expect(await screen.findByRole("alert")).toHaveTextContent("Os termos foram atualizados.");
  });
});

describe("Confirmar cadastro", () => {
  beforeAll(async () => {
    await import("./TelaConfirmarCadastro");
  }, 60_000);

  it("confere o link, cria a conta no clique e entra na Visão geral", async () => {
    const corpos: unknown[] = [];
    servidorMock.events.on("request:start", async ({ request }) => {
      if (request.url.includes("/api/v1/cadastro/")) corpos.push(await request.clone().json());
    });
    const { container } = renderizarApp(`/confirmar-cadastro#token=${TOKEN}`, {
      pagina: "?sessao=deslogado",
    });
    await screen.findByRole("heading", { name: "E-mail confirmado" }, { timeout: 15_000 });
    expect(rotaAtual()).toBe("/confirmar-cadastro"); // o fragmento saiu da barra
    expect(await violacoesSerias(container)).toEqual([]);
    expect(corpos).toEqual([{ token: TOKEN }]); // ainda não criou: só conferiu
    await userEvent
      .setup()
      .click(screen.getByRole("button", { name: "Começar minha demonstração" }));
    await waitFor(() => expect(rotaAtual()).toBe("/app/visao-geral"));
    expect(corpos).toEqual([{ token: TOKEN }, { token: TOKEN }]);
    servidorMock.events.removeAllListeners();
  });

  it("link vencido: oferece entrar ou cadastrar de novo", async () => {
    renderizarApp(`/confirmar-cadastro#token=${TOKEN}`, {
      pagina: "?sessao=deslogado&link=vencido",
    });
    expect(
      await screen.findByRole("heading", { name: "Este link não vale mais" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Fazer o cadastro de novo" })).toHaveAttribute(
      "href",
      "/criar-conta",
    );
  });

  it("sem token: link inválido sem chamar o backend", async () => {
    renderizarApp("/confirmar-cadastro", { pagina: "?sessao=deslogado" });
    expect(
      await screen.findByRole("heading", { name: "Este link não vale mais" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
  });

  it("conta criada antes (409): manda entrar", async () => {
    renderizarApp(`/confirmar-cadastro#token=${TOKEN}`, {
      pagina: "?sessao=deslogado&cadastro=existe",
    });
    await screen.findByRole("button", { name: "Começar minha demonstração" }, { timeout: 15_000 });
    await userEvent
      .setup()
      .click(screen.getByRole("button", { name: "Começar minha demonstração" }));
    expect(
      await screen.findByRole("heading", { name: "Você já tem uma conta" }),
    ).toBeInTheDocument();
  });
});

describe("Termos e privacidade", () => {
  it.each([
    ["/termos", "Termos de uso"],
    ["/privacidade", "Política de privacidade"],
  ])("%s mostra que está em revisão", async (rota, titulo) => {
    renderizarApp(rota, { pagina: "?sessao=deslogado" });
    expect(
      await screen.findByRole("heading", { name: titulo }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    expect(screen.getByText(/em revisão jurídica/)).toBeInTheDocument();
  });
});
