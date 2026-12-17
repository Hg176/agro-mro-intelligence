/**
 * Minha conta com o mock: dados, barra de salvar, senha, e-mail, aparelhos, cópia, exclusão,
 * papéis e acessibilidade. Senha atual "errada" (exatamente) faz o mock responder 400.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { servidorMock } from "@/mocks/servidor";

import { violacoesSerias } from "../../../../tests/utils/acessibilidade";
import { renderizarApp } from "../../../../tests/utils/renderizar";

const rotaAtual = () => screen.getByTestId("rota-atual").textContent;
const secao = (nome: string) => screen.getByRole("region", { name: nome });

async function abrir(pagina = "") {
  const r = renderizarApp("/app/conta", { pagina });
  await screen.findByRole("heading", { level: 1, name: "Minha conta" }, { timeout: 15_000 });
  await screen.findByRole("heading", { level: 2, name: "Dados pessoais" });
  return r;
}

beforeAll(async () => {
  await import("./TelaConta");
}, 60_000);

describe("Minha conta", () => {
  it("mostra os dados, o espaço, o plano e as partes da tela", async () => {
    await abrir();
    expect(screen.getByLabelText("Nome completo")).toHaveValue("Hugo dos Santos");
    expect(within(secao("Dados pessoais")).getByText("hugo@exemplo.test")).toBeInTheDocument();
    expect(screen.getByLabelText("Nome do espaço")).toHaveValue("Espaço de Hugo");
    expect(within(secao("Espaço")).getByText("Intelligence")).toBeInTheDocument();
    expect(
      within(secao("Aparelhos conectados")).getByText(
        "Este aparelho e mais 2 outros estão conectados.",
      ),
    ).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Partes da conta" });
    expect(
      within(nav)
        .getAllByRole("link")
        .map((l) => l.textContent),
    ).toEqual(["Dados pessoais", "Espaço", "Senha", "Aparelhos conectados", "Privacidade (LGPD)"]);
    // Sem mudança, sem barra de salvar.
    expect(screen.queryByRole("region", { name: "Alterações não salvas" })).toBeNull();
  });

  it("barra de salvar só aparece com mudança; salva nome e espaço", async () => {
    const usuario = userEvent.setup();
    await abrir();
    const nome = screen.getByLabelText("Nome completo");
    await usuario.clear(nome);
    await usuario.type(nome, "Hugo S. Ferreira");
    const espaco = screen.getByLabelText("Nome do espaço");
    await usuario.clear(espaco);
    await usuario.type(espaco, "Almoxarifado Central");
    const barra = screen.getByRole("region", { name: "Alterações não salvas" });
    expect(barra).toHaveTextContent("2 alterações sem salvar.");
    await usuario.click(within(barra).getByRole("button", { name: "Salvar alterações" }));
    expect(await screen.findByText("Alterações salvas.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Alterações não salvas" })).toBeNull();
    expect(screen.getByLabelText("Nome completo")).toHaveValue("Hugo S. Ferreira");
    expect(screen.getByLabelText("Nome do espaço")).toHaveValue("Almoxarifado Central");
  });

  it("descartar volta ao que está gravado; nome curto mostra erro colado ao campo", async () => {
    const usuario = userEvent.setup();
    await abrir();
    const nome = screen.getByLabelText("Nome completo");
    await usuario.clear(nome);
    await usuario.type(nome, "H");
    await usuario.click(screen.getByRole("button", { name: "Salvar alterações" }));
    expect(
      await screen.findByText("Escreva seu nome, com pelo menos 2 letras."),
    ).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Descartar" }));
    expect(screen.getByLabelText("Nome completo")).toHaveValue("Hugo dos Santos");
    expect(screen.queryByText("Escreva seu nome, com pelo menos 2 letras.")).toBeNull();
  });

  it("erro de servidor ao salvar avisa que não sabemos se gravou (sem nova tentativa)", async () => {
    const usuario = userEvent.setup();
    let chamadas = 0;
    servidorMock.use(
      http.patch("/api/v1/conta", () => {
        chamadas += 1;
        return HttpResponse.json({ detail: "x" }, { status: 500 });
      }),
    );
    await abrir();
    const nome = screen.getByLabelText("Nome completo");
    await usuario.clear(nome);
    await usuario.type(nome, "Outro Nome");
    await usuario.click(screen.getByRole("button", { name: "Salvar alterações" }));
    expect(await screen.findByText(/Não sabemos se a alteração foi salva/)).toBeInTheDocument();
    expect(chamadas).toBe(1);
  });

  it("alterar senha: regras visíveis, senha atual errada e sucesso", async () => {
    const usuario = userEvent.setup();
    await abrir();
    const s = secao("Senha");
    await usuario.click(within(s).getByRole("button", { name: "Alterar senha" }));
    const regras = within(s).getByRole("list", { name: "Regras da senha nova" });
    expect(regras).toHaveTextContent("(falta)");
    await usuario.type(within(s).getByLabelText("Senha atual"), "errada");
    await usuario.type(within(s).getByLabelText("Nova senha"), "uma frase boa");
    await usuario.type(within(s).getByLabelText("Repita a nova senha"), "uma frase boa");
    expect(regras).not.toHaveTextContent("(falta)");
    await usuario.click(within(s).getByRole("button", { name: "Salvar nova senha" }));
    expect(await within(s).findByText("A senha atual não confere.")).toBeInTheDocument();

    const atual = within(s).getByLabelText("Senha atual");
    await usuario.clear(atual);
    await usuario.type(atual, "minha senha antiga");
    await usuario.click(within(s).getByRole("button", { name: "Salvar nova senha" }));
    expect(
      await within(s).findByText("Senha alterada. Os outros 2 aparelhos saíram da conta."),
    ).toBeInTheDocument();
  });

  it("trocar e-mail: pede senha, mostra a troca pendente e permite desistir", async () => {
    const usuario = userEvent.setup();
    await abrir();
    const s = secao("Dados pessoais");
    await usuario.click(within(s).getByRole("button", { name: "Trocar e-mail" }));
    const form = within(s).getByRole("form", { name: "Trocar e-mail" });
    await usuario.type(within(form).getByLabelText("E-mail novo"), "sem-arroba");
    await usuario.click(within(form).getByRole("button", { name: "Enviar link de confirmação" }));
    expect(await within(form).findByText(/falta o @ ou o domínio/)).toBeInTheDocument();
    expect(within(form).getByText("Digite a sua senha atual.")).toBeInTheDocument();

    const email = within(form).getByLabelText("E-mail novo");
    await usuario.clear(email);
    await usuario.type(email, "novo@exemplo.test");
    await usuario.type(within(form).getByLabelText("Sua senha atual"), "minha senha");
    await usuario.click(within(form).getByRole("button", { name: "Enviar link de confirmação" }));
    expect(await within(s).findByText("novo@exemplo.test")).toBeInTheDocument();
    expect(within(s).getByText(/continue entrando com hugo@exemplo.test/)).toBeInTheDocument();
    await usuario.click(within(s).getByRole("button", { name: "Desistir da troca" }));
    await waitFor(() => expect(within(s).queryByText("novo@exemplo.test")).toBeNull());
  });

  it("sem envio de e-mail no servidor, a troca vai pelo suporte", async () => {
    await abrir("?conta=sem-email");
    const s = secao("Dados pessoais");
    expect(within(s).queryByRole("button", { name: "Trocar e-mail" })).toBeNull();
    expect(within(s).getByText(/fale com o suporte/)).toBeInTheDocument();
  });

  it("sair dos outros aparelhos", async () => {
    const usuario = userEvent.setup();
    await abrir();
    const s = secao("Aparelhos conectados");
    await usuario.click(within(s).getByRole("button", { name: "Sair dos outros aparelhos" }));
    expect(await within(s).findByText("Só este aparelho está conectado.")).toBeInTheDocument();
    expect(within(s).getByRole("button", { name: "Sair dos outros aparelhos" })).toBeDisabled();
  });

  it("baixar a cópia dos dados", async () => {
    const usuario = userEvent.setup();
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:teste"), revokeObjectURL: vi.fn() });
    const cliques = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await abrir();
    await usuario.click(screen.getByRole("button", { name: "Baixar cópia" }));
    await vi.waitFor(() => expect(cliques).toHaveBeenCalledTimes(1));
    const link = cliques.mock.contexts[0] as HTMLAnchorElement;
    expect(link.download).toBe("agro-mro-meus-dados-mock.zip");
    cliques.mockRestore();
  });

  it("analista não renomeia o espaço nem baixa a cópia", async () => {
    await abrir("?papel=analista");
    expect(screen.queryByLabelText("Nome do espaço")).toBeNull();
    expect(screen.getByText("Só a pessoa dona do espaço muda o nome.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Baixar cópia" })).toBeNull();
  });

  it("excluir conta: só libera com senha e EXCLUIR e leva para Entrar com o aviso", async () => {
    const usuario = userEvent.setup();
    await abrir();
    await usuario.click(screen.getByRole("button", { name: "Excluir conta" }));
    const janela = await screen.findByRole("dialog", { name: "Excluir conta e espaço" });
    const botao = within(janela).getByRole("button", { name: "Excluir definitivamente" });
    expect(botao).toBeDisabled();
    await usuario.type(within(janela).getByLabelText("Sua senha atual"), "errada");
    await usuario.type(within(janela).getByLabelText("Para confirmar, escreva EXCLUIR"), "excluir");
    expect(botao).toBeDisabled();
    const palavra = within(janela).getByLabelText("Para confirmar, escreva EXCLUIR");
    await usuario.clear(palavra);
    await usuario.type(palavra, "EXCLUIR");
    await usuario.click(botao);
    expect(await within(janela).findByText("A senha atual não confere.")).toBeInTheDocument();

    const senha = within(janela).getByLabelText("Sua senha atual");
    await usuario.clear(senha);
    await usuario.type(senha, "minha senha");
    await usuario.click(botao);
    await waitFor(() => expect(rotaAtual()).toBe("/entrar?aviso=conta_excluida"));
    expect(
      await screen.findByText(/sua conta foi bloqueada e será apagada em 15 dias/),
    ).toBeInTheDocument();
  });

  it("dono de espaço com outras pessoas vê o motivo no lugar do botão de excluir", async () => {
    await abrir("?conta=compartilhado");
    expect(screen.queryByRole("button", { name: "Excluir conta" })).toBeNull();
    expect(screen.getByText(/a exclusão dessa conta é feita pelo suporte/)).toBeInTheDocument();
  });

  it("erro ao carregar mostra Tentar de novo", async () => {
    renderizarApp("/app/conta", { pagina: "?mock=erro" });
    expect(
      await screen.findByText("Não foi possível carregar a sua conta.", {}, { timeout: 15_000 }),
    ).toBeInTheDocument();
  });

  it("sem violações sérias de acessibilidade", async () => {
    const { container } = await abrir();
    expect(await violacoesSerias(container)).toEqual([]);
  });
});

describe("Confirmar e-mail novo", () => {
  beforeAll(async () => {
    await import("../TelaConfirmarEmail");
  }, 60_000);

  const TOKEN = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcd";

  it("confirma sozinha ao abrir e some com o token da barra", async () => {
    renderizarApp(`/confirmar-email#token=${TOKEN}`, { pagina: "?sessao=deslogado" });
    expect(
      await screen.findByRole("heading", { level: 1, name: "E-mail trocado" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    expect(rotaAtual()).toBe("/confirmar-email");
  });

  it("link vencido ou sem token: pede a troca de novo", async () => {
    renderizarApp(`/confirmar-email#token=${TOKEN}`, { pagina: "?link=vencido" });
    expect(
      await screen.findByRole(
        "heading",
        { level: 1, name: "Este link não vale mais" },
        { timeout: 15_000 },
      ),
    ).toBeInTheDocument();
  });
});
