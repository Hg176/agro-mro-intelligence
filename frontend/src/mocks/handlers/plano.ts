/**
 * Seu plano no mock — mesma rota do backend (backend/app/api/plano.py):
 *   GET /api/v1/plano
 * O estado segue ?plano= da página (demonstracao | ativo | somente_leitura), como o GET /me.
 */
import { http, HttpResponse } from "msw";

import type { ResumoPlano } from "@/api/tipos";

import { aplicarEstadoTela, estadoPlano } from "../cenario";
import { d } from "../dados/util";

export function planoDoMock(estado = estadoPlano(), posicoes = 812): ResumoPlano {
  const demonstracao = estado === "demonstracao";
  const analisados = 10;
  const cabe = posicoes <= 1000;
  return {
    estado,
    itens_em_uso: demonstracao ? 10 : posicoes,
    demonstracao: { itens_limite: 10, itens_analisados: analisados, fracao_uso: d("1") },
    intelligence: {
      preco_mensal: d("100.00"),
      itens_limite: 1000,
      cabe,
      itens_livres: Math.max(0, 1000 - posicoes),
      fracao_uso: cabe ? d(String(posicoes / 1000)) : d("1"),
    },
    posicoes_importadas: demonstracao ? 10 : posicoes,
    assinatura_disponivel: false,
    conclusao: demonstracao
      ? {
          tipo: "demonstracao",
          valores: {
            itens_analisados: analisados,
            limite_demonstracao: 10,
            preco_mensal: d("100.00"),
            limite_intelligence: 1000,
          },
        }
      : estado === "ativo"
        ? {
            tipo: cabe ? "intelligence_ativo" : "intelligence_acima_do_limite",
            valores: { itens_em_uso: posicoes, itens_limite: 1000 },
          }
        : null,
  };
}

export const handlersPlano = [
  http.get("/api/v1/plano", async () => {
    const parada = await aplicarEstadoTela();
    if (parada) return parada;
    return HttpResponse.json(planoDoMock());
  }),
];
