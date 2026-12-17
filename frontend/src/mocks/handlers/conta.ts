/**
 * Minha conta no mock — mesmas rotas do backend (backend/app/api/conta.py):
 *   GET    /api/v1/conta
 *   PATCH  /api/v1/conta                     {nome}         (< 2 letras: 422 nome_invalido)
 *   POST   /api/v1/conta/senha               {senha_atual, senha_nova}
 *   POST   /api/v1/conta/sessoes/encerrar-outras
 *   POST   /api/v1/conta/sessoes/{id}/encerrar   (já saiu: 404; este aparelho: 422)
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
  aparelhos: DadosConta["aparelhos"];
  pendente: DadosConta["email_pendente"];
};

const inicial = (): Estado => ({
  nome: "Hugo dos Santos",
  email: "hugo@exemplo.test",
  aparelhos: [
    {
      id: 1,
      nome: "Chrome no Windows",
      atual: true,
      entrou_em: iso("2026-12-17T11:02:00Z"),
      ultimo_uso_em: iso("2026-12-17T16:20:00Z"),
    },
    {
      id: 2,
      nome: "Safari no iPhone",
      atual: false,
      entrou_em: iso("2026-12-15T13:40:00Z"),
      ultimo_uso_em: iso("2026-12-17T14:05:00Z"),
    },
    {
      id: 3,
      nome: null,
      atual: false,
      entrou_em: iso("2026-12-02T12:00:00Z"),
      ultimo_uso_em: iso("2026-12-09T19:30:00Z"),
    },
  ],
  pendente: null,
});

let estado = inicial();

/** Encerra todos menos este aparelho; devolve quantos saíram. */
function soEsteAparelho(): number {
  const antes = estado.aparelhos.length;
  estado.aparelhos = estado.aparelhos.filter((a) => a.atual);
  return antes - estado.aparelhos.length;
}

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
    outras_sessoes: estado.aparelhos.filter((a) => !a.atual).length,
    aparelhos: estado.aparelhos,
    email_pendente: estado.pendente,
    troca_email_disponivel: cenario() !== "sem-email",
    exclusao: {
      pode_excluir: !compartilhado,
      motivo: compartilhado
        ? "Esta conta é da equipe Agro MRO. A exclusão dela é feita pelo suporte."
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

  http.post("/api/v1/conta/senha", async ({ request }) => {
    await latencia();
    const corpo = (await request.json()) as { senha_atual: string; senha_nova: string };
    if (corpo.senha_atual === SENHA_ERRADA) return senhaAtualErrada();
    if (corpo.senha_nova.length < 8 || corpo.senha_nova.length > 128) {
      return erro(422, "senha_invalida", "A senha precisa ter de 8 a 128 caracteres.");
    }
    const encerradas = soEsteAparelho();
    return HttpResponse.json({ outras_sessoes_encerradas: encerradas });
  }),

  http.post("/api/v1/conta/sessoes/encerrar-outras", async () => {
    await latencia();
    return HttpResponse.json({ encerradas: soEsteAparelho() });
  }),

  http.post("/api/v1/conta/sessoes/:id/encerrar", async ({ params }) => {
    await latencia();
    const alvo = estado.aparelhos.find((a) => String(a.id) === params.id);
    if (alvo === undefined) return erro(404, "nao_encontrado", "Este aparelho já saiu da conta.");
    if (alvo.atual) {
      return erro(
        422,
        "sessao_atual",
        "Este é o aparelho que você está usando. Para sair dele, use Sair.",
      );
    }
    estado.aparelhos = estado.aparelhos.filter((a) => a !== alvo);
    return new HttpResponse(null, { status: 204 });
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
