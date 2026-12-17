/**
 * Visão geral no mesmo formato de app/api/visao_geral.py.
 * - ?mock=carregando | erro | vazio → estados da tela;
 * - ?visao=calculando → 202 { estado: "calculando" } na 1ª leitura (como logo depois de uma
 *   carga) e a Visão geral nas seguintes;
 * - ?visao=fila → 202 na fila (1 cálculo na frente), depois calculando, depois a Visão geral;
 * - ?visao=lento → 202 calculando sempre, estimativa de 24 s (para ver a trilha andar).
 */
import { http, HttpResponse } from "msw";

import type { VisaoGeral, VisaoGeralCalculando } from "@/api/tipos";

import { aplicarEstadoTela, estadoTela } from "../cenario";
import { VISAO_GERAL, VISAO_GERAL_VAZIA } from "../dados/visaoGeral";

const MENSAGEM = "Calculando a sua visão geral, pode levar alguns segundos.";
let leiturasCalculando = 0;

const cenarioVisao = () => new URLSearchParams(globalThis.location?.search ?? "").get("visao");
const pediuCalculando = () => cenarioVisao() === "calculando";

const FILA: VisaoGeralCalculando = {
  estado: "calculando",
  message:
    "Sua visão geral está na fila do cálculo, com 1 cálculo na frente. Depois, leva cerca de 2 minutos.",
  etapa: "fila",
  a_frente: 1,
  estimativa_s: 99,
  decorrido_s: null,
};
const CALCULANDO_GRANDE: VisaoGeralCalculando = {
  estado: "calculando",
  message: "Calculando a sua visão geral, leva cerca de 2 minutos.",
  etapa: "calculando",
  a_frente: 0,
  estimativa_s: 99,
  decorrido_s: 0,
};

export function reiniciarVisaoGeralMock(): void {
  leiturasCalculando = 0;
}

export const handlersVisaoGeral = [
  http.get("/api/v1/visao-geral", async () => {
    const parada = await aplicarEstadoTela();
    if (parada) return parada;
    if (pediuCalculando() && leiturasCalculando === 0) {
      leiturasCalculando += 1;
      return HttpResponse.json<VisaoGeralCalculando>(
        {
          estado: "calculando",
          message: MENSAGEM,
          etapa: "calculando",
          a_frente: 0,
          estimativa_s: 1,
          decorrido_s: null,
        },
        { status: 202 },
      );
    }
    if (cenarioVisao() === "lento") {
      return HttpResponse.json<VisaoGeralCalculando>(
        {
          ...CALCULANDO_GRANDE,
          message: "Calculando a sua visão geral, leva cerca de 25 segundos.",
          estimativa_s: 24,
        },
        { status: 202 },
      );
    }
    if (cenarioVisao() === "fila" && leiturasCalculando < 2) {
      leiturasCalculando += 1;
      return HttpResponse.json<VisaoGeralCalculando>(
        leiturasCalculando === 1 ? FILA : CALCULANDO_GRANDE,
        { status: 202 },
      );
    }
    if (estadoTela() === "vazio") return HttpResponse.json<VisaoGeral>(VISAO_GERAL_VAZIA);
    return HttpResponse.json<VisaoGeral>(VISAO_GERAL);
  }),
  /** Excel da Visão geral. No mock, um CSV de exemplo; o real é .xlsx (abas Posições e Leitura). */
  http.get("/api/v1/visao-geral/excel", async () => {
    const parada = await aplicarEstadoTela();
    if (parada) return parada;
    const linhas = [
      "codigo;local;descricao;situacao",
      ...VISAO_GERAL.prioridades.itens.map(
        (p) => `${p.code};${p.location};${p.short_description ?? ""};${p.situacao}`,
      ),
    ];
    return new HttpResponse(`${linhas.join("\r\n")}\r\n`, {
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": 'attachment; filename="visao-geral-exemplo.csv"',
      },
    });
  }),
];
