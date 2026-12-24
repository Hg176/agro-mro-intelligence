/**
 * Painel da equipe no mock — mesmas rotas do backend (backend/app/api/admin.py), dados fictícios.
 * reiniciarPainel() volta ao padrão (os testes chamam). Estados pela URL da página:
 *   ?painel=fechado | cliente → falta confirmar o acesso (403) | não é da equipe (404)
 *   ?painel=sem-email         → falta confirmar e o servidor não envia e-mail
 *   ?link=vencido | outro     → POST /admin/acesso/confirmar 400 | 409 outro_navegador
 *   ?mock=carregando | erro | vazio → as leituras das telas.
 * Token do link em dev: /admin/confirmar#token=qualquer (abre o painel fechado).
 */
import { http, HttpResponse, type HttpResponseResolver } from "msw";

import type {
  AcaoEquipe,
  ChamadoDaEquipe,
  CobrancaPainel,
  ContaCliente,
  DetalheCliente,
  NovaNovidade,
  NovidadePublicada,
  NumerosPainel,
  PaginaRegistro,
  SaudePainel,
  UsoPainel,
} from "@/api/admin";
import type { EstadoChamado } from "@/api/tipos";

import { aplicarEstadoTela, estadoTela, latencia, sessaoExpirada } from "../cenario";
import { d, dia, iso } from "../dados/util";

const pagina = () => new URLSearchParams(globalThis.location?.search ?? "");

const erro = (status: number, code: string, message: string) =>
  HttpResponse.json({ detail: { code, message } }, { status });

function conta(id: number, nome: string, mais: Partial<ContaCliente> = {}): ContaCliente {
  return {
    id,
    nome,
    email: `${nome.toLowerCase().split(" ")[0]}@exemplo.test`,
    plano: "ativo",
    assinatura: "em_dia",
    itens_usados: 612,
    itens_limite: 1000,
    ultimo_acesso: iso("2026-12-24T11:32:00Z"),
    ultima_importacao: iso("2026-12-22T18:05:00Z"),
    criada_em: iso("2026-10-05T13:00:00Z"),
    exclusao_em: null,
    da_equipe: false,
    ...mais,
  };
}

const CLIENTES: ContaCliente[] = [
  conta(21, "Marina Campos"),
  conta(22, "Otávio Reis", {
    plano: "demonstracao",
    assinatura: "sem_assinatura",
    itens_usados: 10,
    itens_limite: 10,
    ultimo_acesso: iso("2026-12-24T09:10:00Z"),
    ultima_importacao: null,
    criada_em: iso("2026-12-20T12:00:00Z"),
  }),
  conta(23, "Celso Prado", {
    plano: "somente_leitura",
    assinatura: "vencida",
    itens_usados: 940,
    ultimo_acesso: iso("2026-12-18T20:00:00Z"),
  }),
  conta(24, "Lívia Moura", {
    plano: "bloqueado",
    assinatura: "cancelada",
    itens_usados: 318,
    ultimo_acesso: iso("2026-12-11T13:40:00Z"),
  }),
  conta(25, "Renato Dias", {
    plano: "demonstracao",
    assinatura: "sem_assinatura",
    itens_usados: 4,
    itens_limite: 10,
    ultimo_acesso: iso("2026-12-20T15:00:00Z"),
    ultima_importacao: iso("2026-12-19T15:00:00Z"),
    exclusao_em: iso("2027-01-04T15:00:00Z"),
  }),
];

function chamado(
  id: number,
  contaId: number,
  titulo: string,
  assunto: string,
  estado: EstadoChamado,
  espera: string | null,
  texto: string,
): ChamadoDaEquipe {
  const c = CLIENTES.find((x) => x.id === contaId) as ContaCliente;
  const em = iso("2026-12-22T13:10:00Z");
  return {
    id,
    titulo,
    assunto,
    estado,
    conta_id: contaId,
    pessoa: c.nome,
    plano: c.plano,
    esperando_desde: espera ? em : null,
    espera,
    fora_do_prazo: espera === "2 dias" && c.plano === "ativo",
    criado_em: em,
    atualizado_em: em,
    email_da_pessoa: c.email ?? "",
    pessoa_ativa: true,
    conta: c,
    mensagens: [{ id: id * 10, autor: "cliente", texto, criada_em: em }],
  };
}

const novosChamados = () => [
  chamado(
    31,
    21,
    "A coluna Local não foi reconhecida",
    "Importação de dados",
    "aberto",
    "2 dias",
    "Enviei a planilha de Dados mestres e o sistema não reconheceu a coluna Local.\nNo meu arquivo ela se chama Depósito.",
  ),
  chamado(
    32,
    22,
    "Dá para testar com mais itens?",
    "Plano e pagamento",
    "aberto",
    "3 h",
    "Tenho uns 600 itens. Como faço para ver todos?",
  ),
  chamado(
    28,
    23,
    "Boleto não chegou",
    "Plano e pagamento",
    "respondido",
    null,
    "O boleto de dezembro não chegou no meu e-mail.",
  ),
  chamado(
    20,
    21,
    "Filtrar por fornecedor",
    "Sugestão",
    "resolvido",
    null,
    "Seria útil filtrar por fornecedor.",
  ),
];

const novasNovidades = (): NovidadePublicada[] => [
  {
    id: 3,
    titulo: "Chegou a tela de Suporte",
    texto: "Agora você abre um chamado e acompanha a resposta por aqui.",
    link: "/app/suporte",
    publicada_em: iso("2026-12-24T12:30:00Z"),
  },
];

let aberto: boolean | null = null;
let clientes: ContaCliente[] = [];
let chamados: ChamadoDaEquipe[] = [];
let novidades: NovidadePublicada[] = [];

export function reiniciarPainel() {
  aberto = null;
  clientes = structuredClone(CLIENTES);
  chamados = novosChamados();
  novidades = novasNovidades();
}
reiniciarPainel();

function painelAberto(): boolean {
  if (aberto === null) aberto = !["fechado", "sem-email"].includes(pagina().get("painel") ?? "");
  return aberto;
}

const semEntrada = () =>
  sessaoExpirada() || pagina().get("sessao") === "deslogado"
    ? erro(401, "sessao_expirada", "Sua sessão terminou.")
    : pagina().get("painel") === "cliente"
      ? HttpResponse.json({ detail: "Not Found" }, { status: 404 })
      : null;

/** Fecha o painel no meio do uso, como acontece depois de 12 h (testes). */
export function fecharPainelNoMock() {
  aberto = false;
}

type Params = Record<string, string | readonly string[]>;

/** 401 sem sessão, 404 fora da equipe e 403 sem confirmar, antes de cada rota. */
const protegida =
  (resolver: HttpResponseResolver<Params>, leitura = false): HttpResponseResolver<Params> =>
  async (info) => {
    const fora = semEntrada();
    if (fora) return fora;
    if (!painelAberto()) return erro(403, "confirmar_acesso", "Confirme o acesso ao painel.");
    const parada = leitura ? await aplicarEstadoTela() : await latencia().then(() => null);
    return parada ?? (await resolver(info));
  };

const vazio = () => estadoTela() === "vazio";
const agora = () => iso(new Date().toISOString());
const naoAchei = (oQue: string) => erro(404, "nao_encontrado", `${oQue} não encontrado.`);
const acharChamado = (id: unknown) => chamados.find((c) => String(c.id) === id);
const acharCliente = (id: unknown) => clientes.find((c) => String(c.id) === id);

function detalhe(c: ContaCliente): DetalheCliente {
  const assina = c.assinatura !== "sem_assinatura";
  return {
    ...c,
    assinatura_detalhe: assina
      ? {
          valor: d("100.00"),
          desde: dia("2026-10-12"),
          cancelada_em: c.assinatura === "cancelada" ? iso("2026-12-10T12:00:00Z") : null,
          ativa_ate: c.assinatura === "cancelada" ? dia("2027-01-12") : null,
        }
      : null,
    faturas: assina
      ? [
          {
            id: 902,
            valor: d("100.00"),
            vencimento: dia("2026-12-12"),
            situacao: c.assinatura === "vencida" ? "vencida" : "paga",
            paga_em: c.assinatura === "vencida" ? null : dia("2026-12-11"),
          },
          {
            id: 871,
            valor: d("100.00"),
            vencimento: dia("2026-11-12"),
            situacao: "paga",
            paga_em: dia("2026-11-12"),
          },
        ]
      : [],
    chamados: chamados
      .filter((t) => t.conta_id === c.id)
      .map(({ id, titulo, estado, atualizado_em }) => ({ id, titulo, estado, atualizado_em })),
    acoes: { desbloquear: c.plano === "bloqueado", cancelar_exclusao: c.exclusao_em !== null },
  };
}

function cobranca(): CobrancaPainel {
  const linha = (c: ContaCliente, em: string, dias: string) => ({
    conta_id: c.id,
    nome: c.nome,
    email: c.email,
    valor: d("100.00"),
    em: dia(em),
    dias,
  });
  const [marina, , celso, livia] = clientes as [
    ContaCliente,
    ContaCliente,
    ContaCliente,
    ContaCliente,
  ];
  return {
    vencidas: vazio() ? [] : [{ ...linha(celso, "2026-12-12", "12 dias"), fatura_id: 902 }],
    total_vencido: vazio() ? d("0") : d("100.00"),
    perto_de_vencer: vazio()
      ? []
      : [
          { ...linha(marina, "2026-12-25", "1 dia"), tipo: "renovacao" },
          { ...linha(livia, "2026-12-31", "7 dias"), tipo: "fim_do_periodo" },
        ],
    janela_dias: 7,
    assinaturas_ativas: vazio() ? 0 : 2,
    ligada: true,
    de_teste: true,
  };
}

const SAUDE: SaudePainel = {
  email: {
    estado: "atencao",
    frase: "1 e-mail não saiu nos últimos 7 dias.",
    na_fila: 0,
    falhas_7_dias: 1,
    ultimas_falhas: [
      {
        id: 77,
        tipo: "Resposta do suporte",
        em: iso("2026-12-23T14:20:00Z"),
        erro: "550 caixa de entrada não existe",
      },
    ],
  },
  calculo: {
    estado: "ok",
    frase: "Os cálculos estão em dia.",
    na_fila: 0,
    calculando: 1,
    falhas: 0,
    ultimas_falhas: [],
  },
  backup: {
    estado: "ok",
    frase: "O backup está em dia, com cópia fora do servidor.",
    em: iso("2026-12-24T06:16:00Z"),
    fora_do_servidor: true,
  },
  disco: {
    estado: "ok",
    frase: "O disco tem folga.",
    livre_gb: d("71.4"),
    total_gb: d("96.0"),
    fracao_usada: d("0.256"),
  },
  atencao: 1,
  sem_informacao: 0,
};

const TUDO_BEM: SaudePainel = {
  ...SAUDE,
  email: {
    estado: "ok",
    frase: "Os e-mails estão saindo.",
    na_fila: 0,
    falhas_7_dias: 0,
    ultimas_falhas: [],
  },
  atencao: 0,
};

const NUMEROS: NumerosPainel = {
  meses: [
    { mes: "2026-12", contas_novas: 9, viraram_assinatura: 3, cancelamentos: 1 },
    { mes: "2026-11", contas_novas: 6, viraram_assinatura: 2, cancelamentos: 0 },
    { mes: "2026-10", contas_novas: 4, viraram_assinatura: 1, cancelamentos: 0 },
    { mes: "2026-09", contas_novas: 0, viraram_assinatura: 0, cancelamentos: 0 },
    { mes: "2026-08", contas_novas: 0, viraram_assinatura: 0, cancelamentos: 0 },
    { mes: "2026-07", contas_novas: 0, viraram_assinatura: 0, cancelamentos: 0 },
  ],
  periodo: { contas_novas: 19, viraram_assinatura: 6, percentual: d("32"), cancelamentos: 1 },
  hoje: {
    contas: 18,
    demonstracao: 12,
    ativo: 4,
    somente_leitura: 1,
    bloqueado: 1,
    assinaturas_ativas: 5,
    valor_mensal: d("500.00"),
  },
};

const SEM_NUMEROS: NumerosPainel = {
  meses: NUMEROS.meses.map(({ mes }) => ({
    mes,
    contas_novas: 0,
    viraram_assinatura: 0,
    cancelamentos: 0,
  })),
  periodo: { contas_novas: 0, viraram_assinatura: 0, percentual: null, cancelamentos: 0 },
  hoje: {
    contas: 0,
    demonstracao: 0,
    ativo: 0,
    somente_leitura: 0,
    bloqueado: 0,
    assinaturas_ativas: 0,
    valor_mensal: d("0"),
  },
};

const ATIVOS_POR_DIA = [
  2, 3, 1, 4, 5, 3, 0, 2, 4, 6, 5, 3, 1, 2, 5, 7, 6, 4, 2, 3, 6, 8, 7, 5, 3, 4, 7, 9, 8, 6,
];

const USO: UsoPainel = {
  online: {
    total: 2,
    minutos: 10,
    pessoas: [
      {
        conta_id: 21,
        nome: "Marina Campos",
        plano: "ativo",
        visto_em: iso("2026-12-24T11:30:00Z"),
        visto_ha: "2 min",
      },
      {
        conta_id: 22,
        nome: "Otávio Reis",
        plano: "demonstracao",
        visto_em: iso("2026-12-24T11:25:00Z"),
        visto_ha: "7 min",
      },
    ],
  },
  ativos: { hoje: 6, dias_7: 11, dias_30: 17 },
  por_dia: ATIVOS_POR_DIA.map((ativos, n) => ({
    dia: dia(`2026-${n < 6 ? "11" : "12"}-${String(n < 6 ? 25 + n : n - 5).padStart(2, "0")}`),
    ativos,
  })),
  telas: [
    { tela: "visao_geral", nome: "Visão geral", aberturas: 412, fracao: d("0.380") },
    { tela: "materiais", nome: "Materiais", aberturas: 251, fracao: d("0.232") },
    { tela: "ficha_material", nome: "Ficha do material", aberturas: 198, fracao: d("0.183") },
    { tela: "planejamento", nome: "Planejamento", aberturas: 121, fracao: d("0.112") },
    { tela: "importar", nome: "Importar dados", aberturas: 64, fracao: d("0.059") },
    { tela: "suporte", nome: "Suporte", aberturas: 37, fracao: d("0.034") },
  ],
  pararam: {
    total: 2,
    dias: 14,
    itens: [
      {
        conta_id: 24,
        nome: "Paulo Nunes",
        email: "paulo@exemplo.test",
        plano: "demonstracao",
        ultimo_acesso: iso("2026-12-05T14:00:00Z"),
        parado_ha: "18 dias",
      },
      {
        conta_id: 25,
        nome: "Rita Lopes",
        email: "rita@exemplo.test",
        plano: "ativo",
        ultimo_acesso: iso("2026-11-20T10:00:00Z"),
        parado_ha: "34 dias",
      },
    ],
  },
  funil: { visitas_landing: 486, visitas_criar_conta: 73, contas_novas: 9, assinaram: 2 },
  janela_dias: 30,
  desde: dia("2026-11-25"),
};

const SEM_USO: UsoPainel = {
  ...USO,
  online: { total: 0, minutos: 10, pessoas: [] },
  ativos: { hoje: 0, dias_7: 0, dias_30: 0 },
  por_dia: USO.por_dia.map(({ dia: d0 }) => ({ dia: d0, ativos: 0 })),
  telas: [],
  pararam: { total: 0, dias: 14, itens: [] },
  funil: { visitas_landing: 0, visitas_criar_conta: 0, contas_novas: 0, assinaram: 0 },
};

const acao = (
  id: number,
  nomeDaAcao: AcaoEquipe,
  em: string,
  contaId: number | null = null,
  item: number | null = null,
): PaginaRegistro["itens"][number] => ({
  id,
  quem: "Hugo dos Santos",
  acao: nomeDaAcao,
  conta_id: contaId,
  conta_nome: CLIENTES.find((c) => c.id === contaId)?.nome ?? null,
  item_id: item,
  em: iso(em),
});

const REGISTRO = [
  acao(8, "respondeu_chamado", "2026-12-24T13:22:00Z", 23, 28),
  acao(7, "viu_chamado", "2026-12-24T13:20:00Z", 23, 28),
  acao(6, "cancelou_exclusao", "2026-12-24T13:11:00Z", 19),
  acao(5, "publicou_novidade", "2026-12-24T12:30:00Z", null, 3),
  acao(4, "viu_clientes", "2026-12-24T12:26:00Z"),
  acao(3, "entrou", "2026-12-24T12:25:00Z"),
];

const BASE = "/api/v1/admin";

export const handlersAdmin = [
  http.get(`${BASE}/acesso`, async () => {
    await latencia();
    return (
      semEntrada() ??
      HttpResponse.json({
        confirmado: painelAberto(),
        vale_ate: painelAberto() ? iso("2026-12-25T00:25:00Z") : null,
        nome: "Hugo dos Santos",
        email: "h***@exemplo.test",
        email_ligado: pagina().get("painel") !== "sem-email",
      })
    );
  }),
  http.post(`${BASE}/acesso/link`, async () => {
    await latencia();
    return (
      semEntrada() ??
      HttpResponse.json({ email: "h***@exemplo.test", minutos: 15 }, { status: 202 })
    );
  }),
  http.post(`${BASE}/acesso/confirmar`, async () => {
    await latencia();
    const fora = semEntrada();
    if (fora) return fora;
    const link = pagina().get("link");
    if (link === "vencido") {
      return erro(
        400,
        "link_invalido",
        "Este link venceu, já foi usado ou foi trocado por um mais novo. Peça outro.",
      );
    }
    if (link === "outro") {
      return erro(
        409,
        "outro_navegador",
        "Abra o link no mesmo navegador em que você pediu, ou peça um novo aqui.",
      );
    }
    aberto = true;
    return HttpResponse.json({ confirmado: true, vale_ate: iso("2026-12-25T00:25:00Z") });
  }),
  http.delete(`${BASE}/acesso`, async () => {
    await latencia();
    aberto = false;
    return semEntrada() ?? new HttpResponse(null, { status: 204 });
  }),

  http.get(
    `${BASE}/contadores`,
    protegida(() =>
      HttpResponse.json(
        vazio()
          ? { chamados: 0, clientes: 0, cobranca: 0, saude: 0 }
          : {
              chamados: chamados.filter((c) => c.estado === "aberto").length,
              clientes: clientes.filter((c) => c.plano === "bloqueado").length,
              cobranca: 1,
              saude: 1,
            },
      ),
    ),
  ),

  http.get(
    `${BASE}/chamados`,
    protegida(({ request }) => {
      const estado = new URL(request.url).searchParams.get("estado");
      const lista = vazio() ? [] : chamados;
      const quantos = (e: EstadoChamado) => lista.filter((c) => c.estado === e).length;
      return HttpResponse.json({
        itens: lista
          .filter((c) => c.estado === estado)
          .map(({ mensagens: _m, conta: _c, email_da_pessoa: _e, pessoa_ativa: _p, ...c }) => c),
        totais: {
          aberto: quantos("aberto"),
          respondido: quantos("respondido"),
          resolvido: quantos("resolvido"),
        },
        pagina: 1,
        paginas: 1,
      });
    }, true),
  ),
  http.get(
    `${BASE}/chamados/:id`,
    protegida(({ params }) => {
      const c = acharChamado(params.id);
      return c ? HttpResponse.json(c) : naoAchei("Chamado");
    }),
  ),
  http.post(
    `${BASE}/chamados/:id/respostas`,
    protegida(async ({ params, request }) => {
      const c = acharChamado(params.id);
      if (!c) return naoAchei("Chamado");
      const { mensagem } = (await request.json()) as { mensagem: string };
      const id = Math.max(...chamados.flatMap((x) => x.mensagens.map((m) => m.id))) + 1;
      c.mensagens.push({ id, autor: "equipe", texto: mensagem.trim(), criada_em: agora() });
      Object.assign(c, {
        estado: "respondido",
        esperando_desde: null,
        espera: null,
        fora_do_prazo: false,
        atualizado_em: agora(),
      });
      return HttpResponse.json(c);
    }),
  ),
  http.post(
    `${BASE}/chamados/:id/resolvido`,
    protegida(({ params }) => {
      const c = acharChamado(params.id);
      if (!c) return naoAchei("Chamado");
      Object.assign(c, {
        estado: "resolvido",
        esperando_desde: null,
        espera: null,
        fora_do_prazo: false,
        atualizado_em: agora(),
      });
      return HttpResponse.json(c);
    }),
  ),

  http.get(
    `${BASE}/clientes`,
    protegida(({ request }) => {
      const p = new URL(request.url).searchParams;
      const busca = (p.get("busca") ?? "").toLowerCase();
      const filtro = p.get("filtro") ?? "todos";
      const itens = (vazio() ? [] : clientes)
        .filter((c) => `${c.nome} ${c.email ?? ""}`.toLowerCase().includes(busca))
        .filter((c) =>
          filtro === "todos"
            ? true
            : filtro === "exclusao_pedida"
              ? c.exclusao_em !== null
              : c.plano === filtro,
        );
      return HttpResponse.json({ itens, total: itens.length, pagina: 1, paginas: 1 });
    }, true),
  ),
  http.get(
    `${BASE}/clientes/:id`,
    protegida(({ params }) => {
      const c = acharCliente(params.id);
      return c ? HttpResponse.json(detalhe(c)) : naoAchei("Cliente");
    }),
  ),
  http.post(
    `${BASE}/clientes/:id/desbloquear`,
    protegida(({ params }) => {
      const c = acharCliente(params.id);
      if (!c) return naoAchei("Cliente");
      if (c.plano !== "bloqueado") {
        return erro(409, "nao_bloqueada", "Esta conta não está bloqueada.");
      }
      c.plano = "ativo";
      return HttpResponse.json(detalhe(c));
    }),
  ),
  http.post(
    `${BASE}/clientes/:id/cancelar-exclusao`,
    protegida(({ params }) => {
      const c = acharCliente(params.id);
      if (!c) return naoAchei("Cliente");
      if (!c.exclusao_em) return erro(409, "sem_exclusao", "Esta conta não tem exclusão pedida.");
      c.exclusao_em = null;
      return HttpResponse.json(detalhe(c));
    }),
  ),

  http.get(
    `${BASE}/cobranca`,
    protegida(() => HttpResponse.json(cobranca()), true),
  ),
  http.get(
    `${BASE}/saude`,
    protegida(() => HttpResponse.json(vazio() ? TUDO_BEM : SAUDE), true),
  ),
  http.get(
    `${BASE}/numeros`,
    protegida(() => HttpResponse.json(vazio() ? SEM_NUMEROS : NUMEROS), true),
  ),
  http.get(
    `${BASE}/uso`,
    protegida(() => HttpResponse.json(vazio() ? SEM_USO : USO), true),
  ),
  http.get(
    `${BASE}/registro`,
    protegida(() => {
      const itens = vazio() ? [] : REGISTRO;
      return HttpResponse.json({ itens, total: itens.length, pagina: 1, paginas: 1 });
    }, true),
  ),

  http.get(
    `${BASE}/novidades`,
    protegida(() => HttpResponse.json({ itens: vazio() ? [] : novidades }), true),
  ),
  http.post(
    `${BASE}/novidades`,
    protegida(async ({ request }) => {
      const nova = (await request.json()) as NovaNovidade;
      if (nova.link && !/^(?:\/app\/|https:\/\/)/.test(nova.link)) {
        return erro(
          422,
          "validacao",
          "O link precisa começar com /app/ (tela do sistema) ou https://.",
        );
      }
      const criada = {
        ...nova,
        id: Math.max(0, ...novidades.map((n) => n.id)) + 1,
        publicada_em: agora(),
      };
      novidades.unshift(criada);
      return HttpResponse.json(criada, { status: 201 });
    }),
  ),
  http.delete(
    `${BASE}/novidades/:id`,
    protegida(({ params }) => {
      novidades = novidades.filter((n) => String(n.id) !== params.id);
      return new HttpResponse(null, { status: 204 });
    }),
  ),
];
