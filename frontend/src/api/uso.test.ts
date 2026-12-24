/** Contagem de uso: qual tela cada caminho conta e que falhar nunca atrapalha. */
import { http, HttpResponse } from "msw";

import { contarTela, contarVisita, telaDoCaminho } from "@/api/uso";
import { servidorMock } from "@/mocks/servidor";

describe("telaDoCaminho", () => {
  it.each([
    ["/app/visao-geral", "visao_geral"],
    ["/app/materiais", "materiais"],
    ["/app/materiais/", "materiais"],
    ["/app/materiais/12", "ficha_material"],
    ["/app/materiais/12/analise", "analise_material"],
    ["/app/academia", "academia"],
    ["/app/academia/primeira-aula", "aula"],
    ["/app/plano", "plano"],
    ["/app/conta", "conta"],
  ])("%s → %s", (caminho, tela) => {
    expect(telaDoCaminho(caminho)).toBe(tela);
  });

  it.each(["/app", "/app/nao-existe", "/app/materiais/12/outra", "/app/plano/x", "/admin/uso"])(
    "%s não conta",
    (caminho) => {
      expect(telaDoCaminho(caminho)).toBeNull();
    },
  );
});

describe("envio", () => {
  it("manda só a chave da tela e da página, com o cabeçalho de CSRF", async () => {
    const corpos: unknown[] = [];
    servidorMock.use(
      http.post("*/api/v1/uso/:tipo", async ({ request }) => {
        expect(request.headers.get("X-Requested-With")).toBe("agro-mro");
        corpos.push(await request.json());
        return new HttpResponse(null, { status: 204 });
      }),
    );
    contarTela("materiais");
    contarVisita("landing");
    await vi.waitFor(() => expect(corpos).toEqual([{ tela: "materiais" }, { pagina: "landing" }]));
  });

  it("erro ou sessão vencida não sobe como erro", async () => {
    servidorMock.use(http.post("*/api/v1/uso/:tipo", () => HttpResponse.json({}, { status: 500 })));
    expect(() => contarTela("materiais")).not.toThrow();
    expect(() => contarVisita("criar_conta")).not.toThrow();
    await new Promise((r) => setTimeout(r, 20));
  });
});
