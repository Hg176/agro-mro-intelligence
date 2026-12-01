import { delay, http, HttpResponse } from "msw";

import { aoExpirarSessao, ApiErro, request } from "@/api/cliente";
import { servidorMock } from "@/mocks/servidor";

const rota = (caminho: string) => `${location.origin}/api/v1${caminho}`;

describe("request()", () => {
  it("chama /api/v1 com credentials include e devolve o JSON", async () => {
    let credenciais: string | undefined;
    servidorMock.use(
      http.get(rota("/teste"), ({ request: req }) => {
        credenciais = req.credentials;
        return HttpResponse.json({ ok: true });
      }),
    );
    await expect(request<{ ok: boolean }>("/teste")).resolves.toEqual({ ok: true });
    expect(credenciais).toBe("include");
  });

  it("monta parâmetros e deixa de fora os vazios", async () => {
    let busca = "";
    servidorMock.use(
      http.get(rota("/teste"), ({ request: req }) => {
        busca = new URL(req.url).search;
        return HttpResponse.json({});
      }),
    );
    await request("/teste", { parametros: { q: "rolamento", filtro: null, vazio: "", pagina: 2 } });
    expect(busca).toBe("?q=rolamento&pagina=2");
  });

  it("manda JSON no corpo com Content-Type", async () => {
    let corpo: unknown;
    let tipo: string | null = null;
    servidorMock.use(
      http.post(rota("/teste"), async ({ request: req }) => {
        tipo = req.headers.get("content-type");
        corpo = await req.json();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await expect(
      request("/teste", { metodo: "POST", corpo: { saldo: "12.50" } }),
    ).resolves.toBeUndefined();
    expect(tipo).toBe("application/json");
    expect(corpo).toEqual({ saldo: "12.50" });
  });

  it("escritas levam X-Requested-With: agro-mro (CSRF); GET não", async () => {
    const vistos: Record<string, string | null> = {};
    const ouvir = ({ request: req }: { request: Request }) => {
      vistos[req.method] = req.headers.get("x-requested-with");
      return new HttpResponse(null, { status: 204 });
    };
    servidorMock.use(
      http.get(rota("/teste"), ouvir),
      http.post(rota("/teste"), ouvir),
      http.put(rota("/teste"), ouvir),
      http.patch(rota("/teste"), ouvir),
      http.delete(rota("/teste"), ouvir),
    );
    await request("/teste");
    for (const metodo of ["POST", "PUT", "PATCH", "DELETE"] as const) {
      await request("/teste", { metodo, corpo: {} });
    }
    await request("/teste", { metodo: "POST", corpo: new FormData() });
    expect(vistos).toEqual({
      GET: null,
      POST: "agro-mro",
      PUT: "agro-mro",
      PATCH: "agro-mro",
      DELETE: "agro-mro",
    });
  });

  it("429 vira muitas_tentativas com a mensagem do backend", async () => {
    servidorMock.use(
      http.post(rota("/teste"), () =>
        HttpResponse.json(
          {
            detail: {
              code: "muitas_tentativas",
              message: "Muitas tentativas. Espere 15 minutos e tente de novo.",
            },
          },
          { status: 429, headers: { "Retry-After": "900" } },
        ),
      ),
    );
    const erro = await request("/teste", { metodo: "POST", corpo: {} }).catch((e: unknown) => e);
    expect(erro).toBeInstanceOf(ApiErro);
    expect((erro as ApiErro).codigo).toBe("muitas_tentativas");
    expect((erro as ApiErro).mensagem).toBe(
      "Muitas tentativas. Espere 15 minutos e tente de novo.",
    );
  });

  it("401 de regra no login (ignorar401) guarda o código e a mensagem; 401 comum não", async () => {
    const corpo = {
      detail: {
        code: "credenciais_invalidas",
        message: "E-mail ou senha não conferem. Confira os dois e tente de novo.",
      },
    };
    servidorMock.use(http.post(rota("/teste"), () => HttpResponse.json(corpo, { status: 401 })));
    const login = (await request("/teste", { metodo: "POST", corpo: {}, ignorar401: true }).catch(
      (e: unknown) => e,
    )) as ApiErro;
    expect([login.codigo, login.mensagem]).toEqual(["credenciais_invalidas", corpo.detail.message]);
    const comum = (await request("/teste", { metodo: "POST", corpo: {} }).catch(
      (e: unknown) => e,
    )) as ApiErro;
    expect([comum.codigo, comum.detalhe]).toEqual(["sessao_expirada", null]);
  });

  it("409 espaco_nao_escolhido tem código próprio; outro 409 continua conflito", async () => {
    servidorMock.use(
      http.get(rota("/sem-espaco"), () =>
        HttpResponse.json(
          {
            detail: { code: "espaco_nao_escolhido", message: "Escolha um espaço para continuar." },
          },
          { status: 409 },
        ),
      ),
      http.get(rota("/conflito"), () =>
        HttpResponse.json({ detail: { code: "outra_coisa", message: "Mudou." } }, { status: 409 }),
      ),
    );
    const semEspaco = (await request("/sem-espaco").catch((e: unknown) => e)) as ApiErro;
    expect(semEspaco.codigo).toBe("espaco_nao_escolhido");
    expect(semEspaco.espacoNaoEscolhido).toBe(true);
    const conflito = (await request("/conflito").catch((e: unknown) => e)) as ApiErro;
    expect(conflito.codigo).toBe("conflito");
    expect(conflito.espacoNaoEscolhido).toBe(false);
  });

  it("401 vira ApiErro sessao_expirada e avisa quem ouve", async () => {
    servidorMock.use(http.get(rota("/teste"), () => HttpResponse.json({}, { status: 401 })));
    const ouvinte = vi.fn();
    const cancelar = aoExpirarSessao(ouvinte);
    const erro = await request("/teste").catch((e: unknown) => e);
    cancelar();
    expect(erro).toBeInstanceOf(ApiErro);
    expect((erro as ApiErro).codigo).toBe("sessao_expirada");
    expect((erro as ApiErro).status).toBe(401);
    expect(ouvinte).toHaveBeenCalledTimes(1);
  });

  it("401 com ignorar401 não derruba a sessão", async () => {
    servidorMock.use(http.post(rota("/sessao"), () => HttpResponse.json({}, { status: 401 })));
    const ouvinte = vi.fn();
    const cancelar = aoExpirarSessao(ouvinte);
    await request("/sessao", { metodo: "POST", ignorar401: true }).catch(() => undefined);
    cancelar();
    expect(ouvinte).not.toHaveBeenCalled();
  });

  it("403 vira sem_permissao, distinto de 401, e usa a mensagem curta do backend", async () => {
    servidorMock.use(
      http.post(rota("/teste"), () =>
        HttpResponse.json({ detail: "Seu plano está em somente leitura." }, { status: 403 }),
      ),
    );
    const erro = (await request("/teste", { metodo: "POST" }).catch((e: unknown) => e)) as ApiErro;
    expect(erro.codigo).toBe("sem_permissao");
    expect(erro.semPermissao).toBe(true);
    expect(erro.sessaoExpirada).toBe(false);
    expect(erro.mensagem).toBe("Seu plano está em somente leitura.");
  });

  it("aceita detail no formato { message } do FastAPI", async () => {
    servidorMock.use(
      http.get(rota("/teste"), () =>
        HttpResponse.json({ detail: { message: "A base mudou." } }, { status: 409 }),
      ),
    );
    const erro = (await request("/teste").catch((e: unknown) => e)) as ApiErro;
    expect(erro.codigo).toBe("conflito");
    expect(erro.mensagem).toBe("A base mudou.");
  });

  it("5xx nunca mostra a resposta crua do servidor", async () => {
    servidorMock.use(
      http.get(rota("/teste"), () =>
        HttpResponse.json(
          { detail: "Traceback (most recent call last): psycopg.OperationalError ..." },
          { status: 500 },
        ),
      ),
    );
    const erro = (await request("/teste").catch((e: unknown) => e)) as ApiErro;
    expect(erro.codigo).toBe("servidor");
    expect(erro.mensagem).not.toMatch(/Traceback|psycopg/);
    expect(erro.message).toBe(erro.mensagem);
    expect(erro.detalhe).toBeNull();
  });

  it("4xx de regra guarda o detail para a tela (ex.: motivos do 422)", async () => {
    const detail = { code: "analysis_unavailable", issues: [{ code: "missing_date" }] };
    servidorMock.use(
      http.post(rota("/teste"), () => HttpResponse.json({ detail }, { status: 422 })),
    );
    const erro = (await request("/teste", { metodo: "POST", corpo: {} }).catch(
      (e: unknown) => e,
    )) as ApiErro;
    expect(erro.codigo).toBe("validacao");
    expect(erro.detalhe).toEqual(detail);
  });

  it("falha de rede vira ApiErro rede", async () => {
    servidorMock.use(http.get(rota("/teste"), () => HttpResponse.error()));
    const erro = (await request("/teste").catch((e: unknown) => e)) as ApiErro;
    expect(erro.codigo).toBe("rede");
    expect(erro.status).toBe(0);
  });

  it("tempo esgotado vira ApiErro tempo_esgotado", async () => {
    servidorMock.use(
      http.get(rota("/teste"), async () => {
        await delay(500);
        return HttpResponse.json({});
      }),
    );
    const erro = (await request("/teste", { timeoutMs: 30 }).catch((e: unknown) => e)) as ApiErro;
    expect(erro.codigo).toBe("tempo_esgotado");
  });

  it("resposta que não é JSON vira resposta_invalida", async () => {
    servidorMock.use(http.get(rota("/teste"), () => new HttpResponse("<html>", { status: 200 })));
    const erro = (await request("/teste").catch((e: unknown) => e)) as ApiErro;
    expect(erro.codigo).toBe("resposta_invalida");
  });
});
