/**
 * Sino de notificações no mock — mesmas rotas do backend (backend/app/api/notificacoes.py).
 * Padrão: 2 avisos de Casos de controle, 1 de plano e 1 novidade, 3 não lidos.
 * - ?sino=vazio → nenhum aviso; ?sino=erro → GET responde 500.
 * Não usa ?mock=: esse parâmetro é da tela aberta, e o sino aparece em todas.
 * reiniciarNotificacoes() volta ao padrão (os testes chamam).
 */
import { http, HttpResponse } from "msw";

import type { DataHoraIso, Notificacao, Notificacoes, PreferenciasNotificacao } from "@/api/tipos";

import { latencia } from "../cenario";

const BASE: Notificacao[] = [
  {
    id: "a3",
    tipo: "casos",
    titulo: "Saldo negativo: 12 posições novas",
    texto:
      "12 posições entraram neste alerta na última atualização dos dados. Agora são 472. Entre elas: 0000246 (ALM1), 0001020 (ALM1), 0003310 (ALM2).",
    link: "/app/materiais?filtro=saldo_negativo",
    criada_em: "2026-12-23T12:40:00Z" as DataHoraIso,
    lida: false,
  },
  {
    id: "n1",
    tipo: "novidade",
    titulo: "Agora o Agro MRO avisa você",
    texto:
      "O sino mostra quando um caso de controle ganha posições novas e quando a assinatura está perto de vencer.",
    link: "/app/casos-controle",
    criada_em: "2026-12-23T11:00:00Z" as DataHoraIso,
    lida: false,
  },
  {
    id: "a2",
    tipo: "casos",
    titulo: "Reposição indicada: 3 posições novas",
    texto:
      "3 posições entraram neste alerta na última atualização dos dados. Agora são 58. Entre elas: 0000101 (ALM1), 0000102 (ALM1), 0000310 (ALM2).",
    link: "/app/materiais?filtro=abaixo_pp",
    criada_em: "2026-12-23T12:40:00Z" as DataHoraIso,
    lida: false,
  },
  {
    id: "a1",
    tipo: "plano",
    titulo: "Pagamento confirmado",
    texto: "Recebemos o pagamento da fatura de R$ 100,00 com vencimento em 22/12/2026. Obrigado!",
    link: "/app/plano",
    criada_em: "2026-12-22T15:00:00Z" as DataHoraIso,
    lida: true,
  },
];

const CASOS = [
  ["AM-EST-001", "Saldo negativo"],
  ["AM-REP-001", "Reposição indicada"],
  ["AM-EST-002", "Estoque acima do limite"],
  ["AM-COB-001", "Cobertura elevada"],
  ["AM-GIR-001", "Item sem giro"],
  ["AM-PAR-001", "Parâmetro definido por você"],
] as const;

let itens: Notificacao[] = [];
let desligados = new Set<string>();

export function reiniciarNotificacoes() {
  itens = BASE.map((i) => ({ ...i }));
  desligados = new Set();
}
reiniciarNotificacoes();

const modo = () => new URLSearchParams(globalThis.location?.search ?? "").get("sino");

function lista(): Notificacoes {
  const visiveis = modo() === "vazio" ? [] : [...itens];
  visiveis.sort((a, b) => b.criada_em.localeCompare(a.criada_em));
  return { itens: visiveis, nao_lidas: visiveis.filter((i) => !i.lida).length };
}

function preferencias(): PreferenciasNotificacao {
  return {
    casos: CASOS.map(([codigo, nome]) => ({ codigo, nome, ligado: !desligados.has(codigo) })),
  };
}

export const handlersNotificacoes = [
  http.get("/api/v1/notificacoes", async () => {
    await latencia();
    if (modo() === "erro") {
      return HttpResponse.json(
        { detail: "Falha simulada pelo mock (?sino=erro)." },
        { status: 500 },
      );
    }
    return HttpResponse.json(lista());
  }),

  http.post("/api/v1/notificacoes/lidas", async () => {
    await latencia();
    itens = itens.map((i) => ({ ...i, lida: true }));
    return HttpResponse.json(lista());
  }),

  http.post("/api/v1/notificacoes/:id/lida", async ({ params }) => {
    await latencia();
    const alvo = itens.find((i) => i.id === params.id);
    if (!alvo) {
      return HttpResponse.json(
        { detail: { code: "notificacao_nao_encontrada", message: "Notificação não encontrada." } },
        { status: 404 },
      );
    }
    alvo.lida = true;
    return HttpResponse.json(lista());
  }),

  http.get("/api/v1/notificacoes/preferencias", async () => {
    await latencia();
    return HttpResponse.json(preferencias());
  }),

  http.put("/api/v1/notificacoes/preferencias", async ({ request }) => {
    await latencia();
    const corpo = (await request.json()) as { casos?: Record<string, boolean> };
    for (const [codigo, ligado] of Object.entries(corpo.casos ?? {})) {
      if (!CASOS.some(([c]) => c === codigo)) {
        return HttpResponse.json(
          {
            detail: { code: "notificacao_nao_encontrada", message: "Notificação não encontrada." },
          },
          { status: 404 },
        );
      }
      if (ligado) desligados.delete(codigo);
      else desligados.add(codigo);
    }
    return HttpResponse.json(preferencias());
  }),
];
