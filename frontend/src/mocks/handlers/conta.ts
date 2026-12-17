/**
 * Minha conta no mock — mesmas rotas do backend (backend/app/api/conta.py):
 *   GET    /api/v1/conta
 *   PATCH  /api/v1/conta                     {nome}         (< 2 letras: 422 nome_invalido)
 *   PATCH  /api/v1/conta/espaco              {nome}         (papel ≠ dono: 403)
 *   POST   /api/v1/conta/senha               {senha_atual, senha_nova}
 *   POST   /api/v1/conta/sessoes/encerrar-outras
 *   POST   /api/v1/conta/email               {email, senha_atual}  (202)
 *   DELETE /api/v1/conta/email
 *   POST   /api/v1/conta/email/confirmar     {token}        (?link=vencido: 400 link_invalido)
 *   GET    /api/v1/conta/exportar            (.zip de mentira)
 *   POST   /api/v1/conta/excluir             {senha_atual, confirmacao}
 * Senha atual "errada" (exatamente) responde 400 senha_atual_incorreta.
 * Estados pela URL da página:
 *   ?conta=google        → google_ligado
 *   ?conta=sem-email     → troca de e-mail indisponível (envio de e-mail desligado)
 *   ?conta=compartilhado → espaço com outras pessoas: exclusão só pelo suporte
 *   ?papel=analista      → não renomeia o espaço nem exporta
 * Estado em memória (nome, espaço, troca pendente); reiniciarContaMock() volta ao início.
 */
import { http, HttpResponse } from "msw";

import type { DadosConta } from "@/api/conta";

import { aplicarEstadoTela, latencia } from "../cenario";
import { iso } from "../dados/util";
import { sairNoMock } from "./sessao";

const SENHA_ERRADA = "errada";

type Estado = {
  nome: string;
  email: string;
  espaco: string;
  outras: number;
  pendente: DadosConta["email_pendente"];
};

const inicial = (): Estado => ({
  nome: "Hugo dos Santos",
  email: "hugo@exemplo.test",
  espaco: "Espaço de Hugo",
  outras: 2,
  pendente: null,
});

let estado = inicial();

export function reiniciarContaMock(): void {
  estado = inicial();
}

function pagina(): URLSearchParams {
  return new URLSearchParams(globalThis.location?.search ?? "");
}

const cenario = () => pagina().get("conta");
const dono = () => {
  const p = pagina().get("papel");
  return p !== "analista" && p !== "leitura";
};

const erro = (status: number, code: string, message: string) =>
  HttpResponse.json({ detail: { code, message } }, { status });

const senhaAtualErrada = () => erro(400, "senha_atual_incorreta", "A senha atual não confere.");

function dados(): DadosConta {
  const compartilhado = cenario() === "compartilhado";
  return {
    nome: estado.nome,
    email: estado.email,
    google_ligado: cenario() === "google",
    outras_sessoes: estado.outras,
    email_pendente: estado.pendente,
    troca_email_disponivel: cenario() !== "sem-email",
    espaco: { nome: estado.espaco, pode_renomear: dono() },
    exclusao: {
      pode_excluir: !compartilhado,
      motivo: compartilhado
        ? "Seu espaço tem outras pessoas. Para não apagar o trabalho delas, a exclusão dessa conta é feita pelo suporte."
        : null,
      prazo_dias: 15,
    },
    pode_exportar: dono(),
  };
}

const nomeValido = (n: unknown) =>
  typeof n === "string" && n.trim().replace(/\s+/g, " ").length >= 2;

export const handlersConta = [
  http.get("/api/v1/conta", async () => {
    const pronta = await aplicarEstadoTela();
    if (pronta) return pronta;
    return HttpResponse.json<DadosConta>(dados());
  }),

  http.patch("/api/v1/conta", async ({ request }) => {
    await latencia();
    const { nome } = (await request.json()) as { nome?: unknown };
    if (!nomeValido(nome)) {
      return erro(422, "nome_invalido", "Escreva seu nome, com de 2 a 120 letras.");
    }
    estado.nome = (nome as string).trim().replace(/\s+/g, " ");
    return HttpResponse.json({ nome: estado.nome });
  }),

  http.patch("/api/v1/conta/espaco", async ({ request }) => {
    await latencia();
    if (!dono()) return erro(403, "sem_permissao", "Seu papel ou seu plano não permite esta ação.");
    const { nome } = (await request.json()) as { nome?: unknown };
    if (!nomeValido(nome)) {
      return erro(422, "nome_espaco_invalido", "Escreva o nome do espaço, com de 2 a 120 letras.");
    }
    estado.espaco = (nome as string).trim().replace(/\s+/g, " ");
    return HttpResponse.json({ nome: estado.espaco });
  }),

  http.post("/api/v1/conta/senha", async ({ request }) => {
    await latencia();
    const corpo = (await request.json()) as { senha_atual: string; senha_nova: string };
    if (corpo.senha_atual === SENHA_ERRADA) return senhaAtualErrada();
    if (corpo.senha_nova.length < 8 || corpo.senha_nova.length > 128) {
      return erro(422, "senha_invalida", "A senha precisa ter de 8 a 128 caracteres.");
    }
    const encerradas = estado.outras;
    estado.outras = 0;
    return HttpResponse.json({ outras_sessoes_encerradas: encerradas });
  }),

  http.post("/api/v1/conta/sessoes/encerrar-outras", async () => {
    await latencia();
    const encerradas = estado.outras;
    estado.outras = 0;
    return HttpResponse.json({ encerradas });
  }),

  http.post("/api/v1/conta/email", async ({ request }) => {
    await latencia();
    if (cenario() === "sem-email") return erro(404, "recurso_desligado", "Recurso indisponível.");
    const corpo = (await request.json()) as { email: string; senha_atual: string };
    const email = corpo.email.trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
      return erro(
        422,
        "email_invalido",
        "Confira o e-mail: falta o @ ou o domínio (ex.: voce@empresa.com).",
      );
    }
    if (email.toLowerCase() === estado.email.toLowerCase()) {
      return erro(422, "email_igual", "Este já é o seu e-mail de acesso.");
    }
    if (corpo.senha_atual === SENHA_ERRADA) return senhaAtualErrada();
    const expira = iso(new Date(Date.now() + 24 * 3600_000).toISOString());
    estado.pendente = { email, expira_em: expira };
    return HttpResponse.json(
      {
        message:
          "Enviamos um link para o e-mail novo. Até você clicar nele, continue entrando com o e-mail atual.",
        email,
        expira_em: expira,
      },
      { status: 202 },
    );
  }),

  http.delete("/api/v1/conta/email", async () => {
    await latencia();
    estado.pendente = null;
    return new HttpResponse(null, { status: 204 });
  }),

  http.post("/api/v1/conta/email/confirmar", async () => {
    await latencia();
    if (pagina().get("link") === "vencido") {
      return erro(
        400,
        "link_invalido",
        "Este link venceu ou já foi usado. Peça a troca de novo na tela Minha conta.",
      );
    }
    if (estado.pendente) estado.email = estado.pendente.email;
    estado.pendente = null;
    return new HttpResponse(null, { status: 204 });
  }),

  http.get("/api/v1/conta/exportar", async () => {
    await latencia();
    if (!dono()) {
      return erro(
        403,
        "sem_permissao",
        "Só a pessoa dona do espaço pode baixar a cópia dos dados.",
      );
    }
    return new HttpResponse("arquivo .zip de exemplo do mock", {
      headers: {
        "Content-Type": "application/zip",
        "Content-Disposition": 'attachment; filename="agro-mro-meus-dados-mock.zip"',
      },
    });
  }),

  http.post("/api/v1/conta/excluir", async ({ request }) => {
    await latencia();
    const corpo = (await request.json()) as { senha_atual: string; confirmacao: string };
    if (corpo.confirmacao.trim() !== "EXCLUIR") {
      return erro(422, "confirmacao_invalida", "Para confirmar, escreva EXCLUIR.");
    }
    if (corpo.senha_atual === SENHA_ERRADA) return senhaAtualErrada();
    if (cenario() === "compartilhado") {
      return erro(409, "espaco_com_outras_pessoas", dados().exclusao.motivo as string);
    }
    // A conta fica bloqueada e todas as sessões caem (como no backend).
    sairNoMock();
    return HttpResponse.json({
      apagar_em: new Date(Date.now() + 15 * 24 * 3600_000).toISOString(),
    });
  }),
];
