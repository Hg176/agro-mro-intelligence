/**
 * Academia no mock — mesmas rotas do backend (backend/app/api/academia.py).
 * Padrão: nenhuma aula publicada (como em produção até os vídeos entrarem no Bunny Stream).
 * - ?academia=publicada → 3 das 4 aulas com vídeo (uma página de exemplo no lugar do player).
 * - ?plano=demonstracao | somente_leitura → Academia bloqueada.
 * - ?mock=carregando | erro → GET /api/v1/academia.
 */
import { http, HttpResponse } from "msw";

import type { Academia, AulaAcademia, DataHoraIso } from "@/api/tipos";

import { aplicarEstadoTela, estadoPlano, latencia } from "../cenario";

const BASE = [
  {
    slug: "primeiros-passos",
    titulo: "Primeiros passos",
    resumo: "Como organizar materiais e preparar uma análise confiável.",
    duracao_s: 420,
    video: true,
  },
  {
    slug: "fundamentos-de-estoque",
    titulo: "Fundamentos de estoque",
    resumo: "Saldo, entradas, saídas, consumo e custo médio.",
    duracao_s: 555,
    video: true,
  },
  {
    slug: "parametros-de-planejamento",
    titulo: "Parâmetros de planejamento",
    resumo: "Estoque de segurança, ponto de reposição e estoque máximo.",
    duracao_s: 610,
    video: true,
  },
  {
    slug: "giro-e-cobertura",
    titulo: "Giro e cobertura",
    resumo: "Como interpretar velocidade e autonomia do estoque.",
    duracao_s: null,
    video: false,
  },
];

const PAGINA_EXEMPLO = `data:text/html;charset=utf-8,${encodeURIComponent(
  '<body style="margin:0;display:grid;place-items:center;height:100vh;background:#0b2a20;color:#e2efe9;font:600 18px sans-serif">Vídeo de exemplo (mock)</body>',
)}`;

let feitas: Record<string, DataHoraIso> = {};

export function reiniciarAcademia() {
  feitas = {};
}

const publicada = () =>
  new URLSearchParams(globalThis.location?.search ?? "").get("academia") === "publicada";

function resposta(): Academia {
  const plano = estadoPlano();
  const acesso =
    plano === "ativo" ? "liberado" : plano === "demonstracao" ? "assinar" : "regularizar";
  const aulas = BASE.map((b, i): AulaAcademia => {
    const noAr = publicada() && b.video;
    return {
      slug: b.slug,
      numero: i + 1,
      titulo: b.titulo,
      resumo: b.resumo,
      duracao_s: noAr ? b.duracao_s : null,
      situacao: acesso !== "liberado" ? "bloqueada" : noAr ? "disponivel" : "em_breve",
      concluida_em: feitas[b.slug] ?? null,
    };
  });
  const disponiveis = aulas.filter((a) => a.situacao === "disponivel");
  const concluidas = disponiveis.filter((a) => a.concluida_em).length;
  return {
    acesso,
    trilhas: [{ nome: "Trilha essencial", aulas }],
    total: aulas.length,
    disponiveis: disponiveis.length,
    concluidas,
    percentual: disponiveis.length ? Math.floor((concluidas * 100) / disponiveis.length) : null,
    proxima: disponiveis.find((a) => !a.concluida_em)?.slug ?? null,
  };
}

function recusa(slug: string) {
  const aula = resposta().trilhas[0]?.aulas.find((a) => a.slug === slug);
  const erro = (status: number, code: string, message: string) =>
    HttpResponse.json({ detail: { code, message } }, { status });
  if (!aula) return erro(404, "aula_nao_encontrada", "Aula não encontrada.");
  if (aula.situacao === "bloqueada")
    return erro(403, "academia_bloqueada", "A Academia é só para assinantes. Veja em Seu plano.");
  if (aula.situacao === "em_breve")
    return erro(409, "aula_sem_video", "Esta aula ainda não foi publicada.");
  return null;
}

export const handlersAcademia = [
  http.get("/api/v1/academia", async () => {
    const parada = await aplicarEstadoTela();
    return parada ?? HttpResponse.json(resposta());
  }),
  http.get("/api/v1/academia/:slug/video", async ({ params }) => {
    await latencia();
    return (
      recusa(String(params.slug)) ??
      HttpResponse.json({ url: PAGINA_EXEMPLO, expira_em: "2026-12-23T14:00:00Z" })
    );
  }),
  http.put("/api/v1/academia/:slug/conclusao", async ({ params }) => {
    await latencia();
    const slug = String(params.slug);
    const parada = recusa(slug);
    if (parada) return parada;
    feitas[slug] ??= new Date().toISOString() as DataHoraIso;
    return HttpResponse.json(resposta());
  }),
  http.delete("/api/v1/academia/:slug/conclusao", async ({ params }) => {
    await latencia();
    const slug = String(params.slug);
    const parada = recusa(slug);
    if (parada) return parada;
    delete feitas[slug];
    return HttpResponse.json(resposta());
  }),
];
