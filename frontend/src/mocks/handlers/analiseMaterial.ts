/**
 * POST /api/v1/materials/{id}/analysis — rota real do backend (backend/app/api/materials.py).
 *
 * As respostas são a saída do SERVIÇO REAL sobre a massa sintética do Laboratório R01, gravada
 * por tools/mock_analise_material.py: mesma forma e mesmos números da API. O mock só escolhe
 * qual resposta devolver:
 *   - o id tem de existir no catálogo de Materiais (posicoes.ts, os mesmos ids da busca e do
 *     Planejamento); id fora do catálogo → 404, como no backend;
 *   - material 6 → 000100 · ALMOX-02 (saldo negativo); qualquer outro → 000100 · ALMOX-01
 *     (no mock toda posição abre o "Rolamento fictício" do laboratório);
 *   - service_level "0.95" → NS simulado de 95%; outro valor válido → 422 do mock (só 95% foi
 *     gravado); sem NS → matriz.
 *   - recorte: filtra os dias já gravados (no backend quem recorta é o motor).
 * Estados forçados pela URL da página:
 *   ?mock=carregando | erro          (como nas outras telas)
 *   ?analise=sem_md                  → 422 sem datas nos Dados Mestres
 *   ?analise=sem_lt                  → leitura só física (política NC)
 *   ?analise=nao_encontrado          → 404
 */
import { http, HttpResponse } from "msw";

import type { AnaliseMaterial } from "@/api/tipos";
import { aplicarEstadoTela } from "@/mocks/cenario";
import gravado from "@/mocks/dados/analiseMaterial.json";
import { POSICOES } from "@/mocks/dados/posicoes";

type Gravado = Record<
  "almox01_matriz" | "almox01_ns95" | "almox02_matriz" | "almox02_ns95" | "almox01_sem_lt",
  AnaliseMaterial
>;
const RESPOSTAS = gravado as unknown as Gravado;

function cenarioDaPagina(): string | null {
  return new URLSearchParams(globalThis.location?.search ?? "").get("analise");
}

const SEM_MD = {
  detail: {
    code: "analysis_unavailable",
    message: null,
    issues: [
      {
        code: "missing_date",
        field: "initial_stock_date",
        message: "Corrija Data inicial do saldo em Dados Mestres.",
      },
      {
        code: "missing_date",
        field: "final_stock_date",
        message: "Corrija Data final do saldo em Dados Mestres.",
      },
    ],
  },
};

type Corpo = { service_level?: unknown; visual_start?: unknown; visual_end?: unknown };

export const handlersAnaliseMaterial = [
  http.post("/api/v1/materials/:id/analysis", async ({ params, request }) => {
    const pronto = await aplicarEstadoTela();
    if (pronto) return pronto;
    const cenario = cenarioDaPagina();
    const id = String(params.id);
    const noCatalogo = POSICOES.some((p) => String(p.material_id) === id);
    if (cenario === "nao_encontrado" || !noCatalogo) {
      return HttpResponse.json(
        { detail: { code: "material_not_found", message: "Material não encontrado." } },
        { status: 404 },
      );
    }
    if (cenario === "sem_md") return HttpResponse.json(SEM_MD, { status: 422 });

    const corpo = ((await request.json().catch(() => ({}))) ?? {}) as Corpo;
    const ns = corpo.service_level ?? null;
    if (ns !== null && ns !== "0.95") {
      return HttpResponse.json(
        { detail: "No mock só o NS de 95% foi gravado (tools/mock_analise_material.py)." },
        { status: 422 },
      );
    }
    const almox02 = id === "6";
    const chave =
      cenario === "sem_lt"
        ? "almox01_sem_lt"
        : `${almox02 ? "almox02" : "almox01"}_${ns === null ? "matriz" : "ns95"}`;
    const base = structuredClone(RESPOSTAS[chave as keyof Gravado]);
    if (!almox02 && id !== "1") {
      base.identity.id = Number(id); // guarda-ok: id da URL do mock, não é Decimal
      base.identity.locations = base.identity.locations.map((l) =>
        l.location === "ALMOX-01" ? { ...l, material_id: base.identity.id } : l,
      );
    }
    const inicio = typeof corpo.visual_start === "string" ? corpo.visual_start : null;
    const fim = typeof corpo.visual_end === "string" ? corpo.visual_end : null;
    if (inicio !== null || fim !== null) {
      const de = inicio ?? base.trail.period.start;
      const ate = fim ?? base.trail.period.end;
      if (de < base.trail.period.start || ate > base.trail.period.end || de > ate) {
        return HttpResponse.json(
          {
            detail: {
              code: "temporal_projection_unavailable",
              message: "Visual period must be inside the inclusive MD period",
              issues: [],
            },
          },
          { status: 422 },
        );
      }
      base.trail.daily = base.trail.daily.filter((d) => d.date >= de && d.date <= ate);
      base.trail.visual_period = {
        ...base.trail.visual_period,
        start: base.trail.daily[0]?.date ?? base.trail.visual_period.start,
        end: base.trail.daily.at(-1)?.date ?? base.trail.visual_period.end,
        days: base.trail.daily.length,
      };
    }
    return HttpResponse.json(base);
  }),
];
