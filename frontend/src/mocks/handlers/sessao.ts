/**
 * Sessão no mock — rotas reais do backend (backend/app/api/sessao.py e me.py):
 *   GET    /api/v1/me
 *   POST   /api/v1/sessao              aceita qualquer e-mail e senha
 *   DELETE /api/v1/sessao
 *   DELETE /api/v1/sessao/todas        sair de todos os aparelhos (no mock: igual a sair)
 *   GET    /api/v1/sessao/espacos
 *   PUT    /api/v1/sessao/espaco
 *   GET    /api/v1/sessao/opcoes      google, recuperar_senha e cadastro ligados (?opcoes=desligadas: não)
 *   POST   /api/v1/cadastro           202 com a frase neutra (?cadastro=limite: 429)
 *   POST   /api/v1/cadastro/conferir  204 (?link=vencido: 400 link_invalido)
 *   POST   /api/v1/cadastro/confirmar 200 e entra no espaço 1 (?link=vencido: 400;
 *                                     ?cadastro=existe: 409 conta_existente)
 *   POST   /api/v1/senha/esqueci      202 com a frase neutra (?senha=limite: 429)
 *   POST   /api/v1/senha/conferir     204 (?link=vencido: 400 link_invalido)
 *   POST   /api/v1/senha/redefinir    204 (?link=vencido: 400; senha < 8: 422 senha_invalida)
 *   (GET /api/v1/sessao/google/... é navegação de página, não passa pelo mock.)
 * Estados pela URL da página:
 *   ?login=erro       → POST /sessao 401 credenciais_invalidas
 *   ?login=bloqueado  → POST /sessao 429 muitas_tentativas (Retry-After)
 *   ?espacos=varios   → o usuário tem 2 espaços: login sem espaço escolhido e /me 409 até
 *                       escolher (PUT /sessao/espaco)
 *   ?papel=analista | leitura  → papel do usuário em /me (padrão: dono)
 *   ?equipe=sim       → /me com equipe: true (atalho do painel no menu; ver handlers/admin.ts)
 *   ?sessao=deslogado → começa sem sessão (/me 401) até POST /sessao
 *   ?sessao=expirada · ?plano=...   (como antes; veja cenario.ts)
 * Estado em memória: logado (começa logado, para as telas abrirem direto no dev; DELETE sai,
 * POST entra) e o espaço escolhido. reiniciarSessaoMock() volta ao início (testes).
 */
import { http, HttpResponse } from "msw";

import type { Papel, Sessao } from "@/api/tipos";

import { estadoPlano, latencia, sessaoExpirada } from "../cenario";
import { ESPACOS_VARIOS, respostaLogin, sessaoPorEstado } from "../dados/sessao";

const FRASE_PEDIDO_CADASTRO =
  "Enviamos um link para o seu e-mail. Abra para confirmar e começar a demonstração. " +
  "Ele vale 24 horas. Confira também a caixa de spam.";
const FRASE_LINK_CADASTRO = "Este link venceu ou já foi usado. Faça o cadastro de novo.";
const FRASE_PEDIDO_SENHA =
  "Se houver uma conta com este e-mail, enviamos um link para criar uma senha nova. " +
  "Ele vale 30 minutos. Confira também a caixa de spam.";
const FRASE_LINK_INVALIDO = "Este link venceu ou já foi usado. Peça um link novo.";

let escolhido: number | null = null;
let logado: boolean | null = null; // null = ainda não decidiu (lê ?sessao=deslogado)

/** Derruba a sessão do mock (ex.: a conta pediu exclusão). */
export function sairNoMock(): void {
  escolhido = null;
  logado = false;
}

export function reiniciarSessaoMock(): void {
  escolhido = null;
  logado = null;
}

function estaLogado(): boolean {
  if (logado === null) logado = pagina().get("sessao") !== "deslogado";
  return logado;
}

function pagina(): URLSearchParams {
  return new URLSearchParams(globalThis.location?.search ?? "");
}

const varios = () => pagina().get("espacos") === "varios";

function papelDaPagina(): Papel {
  const p = pagina().get("papel");
  return p === "analista" || p === "leitura" ? p : "dono";
}

const erro = (status: number, code: string, message: string, cabecalhos?: Record<string, string>) =>
  HttpResponse.json({ detail: { code, message } }, { status, headers: cabecalhos });

export const handlersSessao = [
  http.get("/api/v1/me", async () => {
    await latencia();
    if (sessaoExpirada() || !estaLogado()) {
      return erro(401, "sessao_expirada", "Sua sessão terminou. Entre de novo para continuar.");
    }
    if (varios() && escolhido === null) {
      return erro(409, "espaco_nao_escolhido", "Escolha um espaço para continuar.");
    }
    const sessao = sessaoPorEstado(estadoPlano(), {
      papel: varios()
        ? (ESPACOS_VARIOS.find((e) => e.id === escolhido)?.papel ?? "dono")
        : papelDaPagina(),
      outrosEspacos: varios(),
      equipe: pagina().get("equipe") === "sim",
    });
    if (varios()) {
      sessao.espaco.nome =
        ESPACOS_VARIOS.find((e) => e.id === escolhido)?.nome ?? sessao.espaco.nome;
    }
    return HttpResponse.json<Sessao>(sessao);
  }),

  http.post("/api/v1/sessao", async () => {
    await latencia();
    const cenario = pagina().get("login");
    if (cenario === "erro") {
      return erro(
        401,
        "credenciais_invalidas",
        "E-mail ou senha não conferem. Confira os dois e tente de novo.",
      );
    }
    if (cenario === "bloqueado") {
      return erro(
        429,
        "muitas_tentativas",
        "Muitas tentativas. Espere 15 minutos e tente de novo.",
        {
          "Retry-After": "900",
        },
      );
    }
    logado = true;
    escolhido = varios() ? null : 1;
    return HttpResponse.json(respostaLogin(varios(), escolhido));
  }),

  http.delete("/api/v1/sessao", async () => {
    await latencia();
    escolhido = null;
    logado = false;
    return new HttpResponse(null, { status: 204 });
  }),

  http.delete("/api/v1/sessao/todas", async () => {
    await latencia();
    if (sessaoExpirada() || !estaLogado()) {
      return erro(401, "sessao_expirada", "Sua sessão terminou. Entre de novo para continuar.");
    }
    escolhido = null;
    logado = false;
    return new HttpResponse(null, { status: 204 });
  }),

  http.get("/api/v1/sessao/opcoes", async () => {
    await latencia();
    const ligado = pagina().get("opcoes") !== "desligadas";
    return HttpResponse.json({
      google: ligado,
      recuperar_senha: ligado,
      cadastro: ligado,
      termos_versao: ligado ? "mock-1" : null,
    });
  }),

  http.post("/api/v1/cadastro", async () => {
    await latencia();
    if (pagina().get("cadastro") === "limite") {
      return erro(
        429,
        "muitos_pedidos",
        "Muitos cadastros deste aparelho. Espere um pouco e tente de novo.",
        { "Retry-After": "3600" },
      );
    }
    return HttpResponse.json({ message: FRASE_PEDIDO_CADASTRO }, { status: 202 });
  }),

  http.post("/api/v1/cadastro/conferir", async () => {
    await latencia();
    if (pagina().get("link") === "vencido") return erro(400, "link_invalido", FRASE_LINK_CADASTRO);
    return new HttpResponse(null, { status: 204 });
  }),

  http.post("/api/v1/cadastro/confirmar", async () => {
    await latencia();
    if (pagina().get("link") === "vencido") return erro(400, "link_invalido", FRASE_LINK_CADASTRO);
    if (pagina().get("cadastro") === "existe") {
      return erro(
        409,
        "conta_existente",
        "Já existe uma conta com este e-mail. Entre com ela ou use “Esqueci a senha”.",
      );
    }
    logado = true;
    escolhido = 1;
    return HttpResponse.json(respostaLogin(false, 1));
  }),

  http.post("/api/v1/senha/esqueci", async () => {
    await latencia();
    if (pagina().get("senha") === "limite") {
      return erro(
        429,
        "muitos_pedidos",
        "Muitos pedidos deste aparelho. Espere um pouco e tente de novo.",
        { "Retry-After": "3600" },
      );
    }
    return HttpResponse.json({ message: FRASE_PEDIDO_SENHA }, { status: 202 });
  }),

  http.post("/api/v1/senha/conferir", async () => {
    await latencia();
    if (pagina().get("link") === "vencido") return erro(400, "link_invalido", FRASE_LINK_INVALIDO);
    return new HttpResponse(null, { status: 204 });
  }),

  http.post("/api/v1/senha/redefinir", async ({ request }) => {
    await latencia();
    if (pagina().get("link") === "vencido") return erro(400, "link_invalido", FRASE_LINK_INVALIDO);
    const corpo = (await request.json().catch(() => null)) as { senha?: unknown } | null;
    if (typeof corpo?.senha !== "string" || corpo.senha.length < 8) {
      return erro(422, "senha_invalida", "A senha precisa ter de 8 a 128 caracteres.");
    }
    return new HttpResponse(null, { status: 204 });
  }),

  http.get("/api/v1/sessao/espacos", async () => {
    await latencia();
    if (sessaoExpirada() || !estaLogado()) {
      return erro(401, "sessao_expirada", "Sua sessão terminou. Entre de novo para continuar.");
    }
    return HttpResponse.json(respostaLogin(varios(), varios() ? escolhido : 1));
  }),

  http.put("/api/v1/sessao/espaco", async ({ request }) => {
    await latencia();
    const corpo = (await request.json().catch(() => null)) as { workspace_id?: unknown } | null;
    const alvo = (varios() ? ESPACOS_VARIOS : ESPACOS_VARIOS.slice(0, 1)).find(
      (e) => e.id === corpo?.workspace_id,
    );
    if (!alvo) return erro(404, "nao_encontrado", "Espaço não encontrado.");
    escolhido = alvo.id;
    return HttpResponse.json({ espaco_atual_id: alvo.id, papel: alvo.papel });
  }),
];
