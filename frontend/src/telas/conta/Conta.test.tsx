/**
 * Esqueci a senha e Redefinir senha com o mock: ?senha=limite → 429; ?link=vencido → 400.
 */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { servidorMock } from "@/mocks/servidor";

import { violacoesSerias } from "../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../tests/utils/renderizar";

import { tokenDoFragmento } from "./TelaRedefinirSenha";

const TOKEN = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcd";
const rotaAtual = () => screen.getByTestId("rota-atual").textContent;

describe("tokenDoFragmento", () => {
  it.each([
    [`#token=${TOKEN}`, TOKEN],
    ["#token=curto", null],
    ["#token=<script>alert(1)</script>xxxxxxxxxxxxxx", null],
    ["", null],
    ["#outra=1", null],
  ])("%j", (fragmento, esperado) => {
    expect(tokenDoFragmento(fragmento)).toBe(esperado);
  });
});

describe("Esqueci a senha", () => {
  beforeAll(async () => {
    await import("./TelaEsqueciSenha");
  }, 60_000);

  async function abrir(pagina = "?sessao=deslogado") {
    const r = renderizarApp("/esqueci-senha", { pagina });
    await screen.findByRole("heading", { level: 1, name: "Esqueci a senha" }, { timeout: 15_000 });
    return r;
  }

  it("envia o e-mail sem espaços e mostra a frase neutra do backend", async () => {
    let corpo: unknown = null;
    servidorMock.events.on("request:start", async ({ request }) => {
      if (request.url.endsWith("/api/v1/senha/esqueci")) corpo = await request.clone().json();
    });
    const { container } = await abrir();
    expect(await violacoesSerias(container)).toEqual([]);
    const usuario = userEvent.setup();
    await usuario.type(screen.getByLabelText("E-mail"), "  ana@exemplo.test {Enter}");
    expect(
      await screen.findByText(/Se houver uma conta com este e-mail, enviamos um link/),
    ).toBeInTheDocument();
    expect(corpo).toEqual({ email: "ana@exemplo.test" });
    expect(screen.getByRole("link", { name: "Ir para Entrar" })).toBeInTheDocument();
    servidorMock.events.removeAllListeners();
  });

  it("sem e-mail: erro no campo, sem chamar o backend", async () => {
    await abrir();
    await userEvent.setup().click(screen.getByRole("button", { name: "Enviar link" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Digite o e-mail da sua conta.");
    expect(screen.getByLabelText("E-mail")).toHaveAttribute("aria-invalid", "true");
  });

  it("429: a mensagem do backend", async () => {
    await abrir("?sessao=deslogado&senha=limite");
    await userEvent.setup().type(screen.getByLabelText("E-mail"), "ana@exemplo.test{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Muitos pedidos deste aparelho. Espere um pouco e tente de novo.",
    );
  });

  it("recurso desligado (404): explica", async () => {
    servidorMock.use(
      http.post(`${location.origin}/api/v1/senha/esqueci`, () =>
        HttpResponse.json(
          { detail: { code: "recurso_desligado", message: "Recurso indisponível." } },
          { status: 404 },
        ),
      ),
    );
    await abrir();
    await userEvent.setup().type(screen.getByLabelText("E-mail"), "ana@exemplo.test{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A recuperação de senha não está disponível agora.",
    );
  });
});

describe("Redefinir senha", () => {
  beforeAll(async () => {
    await import("./TelaRedefinirSenha");
  }, 60_000);

  async function abrir(pagina = "?sessao=deslogado", fragmento = `#token=${TOKEN}`) {
    const r = renderizarApp(`/redefinir-senha${fragmento}`, { pagina });
    return r;
  }

  it("confere o link, troca a senha e vai para Entrar com o aviso", async () => {
    const corpos: unknown[] = [];
    servidorMock.events.on("request:start", async ({ request }) => {
      if (request.url.includes("/api/v1/senha/")) corpos.push(await request.clone().json());
    });
    const { container } = await abrir();
    await screen.findByRole("heading", { name: "Criar senha nova" }, { timeout: 15_000 });
    await screen.findByLabelText("Senha nova");
    expect(await violacoesSerias(container)).toEqual([]);
    const usuario = userEvent.setup();
    await usuario.type(screen.getByLabelText("Senha nova"), "uma frase boa de senha");
    await usuario.type(
      screen.getByLabelText("Repita a senha nova"),
      "uma frase boa de senha{Enter}",
    );
    await waitFor(() => expect(rotaAtual()).toBe("/entrar?aviso=senha_alterada"));
    expect(corpos).toEqual([{ token: TOKEN }, { token: TOKEN, senha: "uma frase boa de senha" }]);
    servidorMock.events.removeAllListeners();
  });

  it("senhas diferentes ou curtas: erro colado ao campo, sem chamar o backend", async () => {
    await abrir();
    await screen.findByLabelText("Senha nova", {}, { timeout: 15_000 });
    const usuario = userEvent.setup();
    await usuario.type(screen.getByLabelText("Senha nova"), "curta");
    await usuario.click(screen.getByRole("button", { name: "Salvar senha nova" }));
    expect(screen.getByText("A senha precisa ter de 8 a 128 caracteres.")).toBeInTheDocument();
    await usuario.clear(screen.getByLabelText("Senha nova"));
    await usuario.type(screen.getByLabelText("Senha nova"), "senha-comprida-1");
    await usuario.type(screen.getByLabelText("Repita a senha nova"), "senha-comprida-2");
    await usuario.click(screen.getByRole("button", { name: "Salvar senha nova" }));
    expect(screen.getByText("As duas senhas não são iguais.")).toBeInTheDocument();
    expect(rotaAtual()).toBe("/redefinir-senha");
  });

  it("link vencido: pede um link novo", async () => {
    await abrir("?sessao=deslogado&link=vencido");
    expect(
      await screen.findByRole("heading", { name: "Este link não vale mais" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Pedir link novo" })).toHaveAttribute(
      "href",
      "/esqueci-senha",
    );
  });

  it("sem token no endereço: o mesmo aviso, sem chamar o backend", async () => {
    let chamou = false;
    servidorMock.events.on("request:start", ({ request }) => {
      if (request.url.includes("/api/v1/senha/")) chamou = true;
    });
    await abrir("?sessao=deslogado", "");
    expect(
      await screen.findByRole("heading", { name: "Este link não vale mais" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    expect(chamou).toBe(false);
    servidorMock.events.removeAllListeners();
  });
});
