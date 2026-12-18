/**
 * Saúde dos dados no formato de app/api/saude_dados.py.
 * - ?mock=carregando | erro | vazio → estados da tela;
 * - ?visao=calculando → 202 na 1ª leitura (como logo depois de uma carga).
 */
import { http, HttpResponse } from "msw";

import type { SaudeDados, VisaoGeralCalculando } from "@/api/tipos";

import { aplicarEstadoTela, estadoTela } from "../cenario";
import { SAUDE_DADOS, SAUDE_DADOS_VAZIA } from "../dados/saudeDados";

let leiturasCalculando = 0;

export function reiniciarSaudeDadosMock(): void {
  leiturasCalculando = 0;
}

const pediuCalculando = () =>
  new URLSearchParams(globalThis.location?.search ?? "").get("visao") === "calculando";

export const handlersSaudeDados = [
  http.get("/api/v1/saude-dados", async () => {
    const parada = await aplicarEstadoTela();
    if (parada) return parada;
    if (pediuCalculando() && leiturasCalculando === 0) {
      leiturasCalculando += 1;
      return HttpResponse.json<VisaoGeralCalculando>(
        {
          estado: "calculando",
          message: "Calculando a sua visão geral, pode levar alguns segundos.",
          etapa: "calculando",
          a_frente: 0,
          estimativa_s: 1,
          decorrido_s: null,
        },
        { status: 202 },
      );
    }
    return HttpResponse.json<SaudeDados>(
      estadoTela() === "vazio" ? SAUDE_DADOS_VAZIA : SAUDE_DADOS,
    );
  }),
  /** No mock, um CSV de exemplo; o real é .xlsx no formato da importação de Dados Mestres. */
  http.get("/api/v1/saude-dados/planilha/:causa", ({ params }) => {
    const p = SAUDE_DADOS.pendencias.find((x) => x.causa === params.causa && x.planilha);
    if (!p) {
      return HttpResponse.json(
        {
          detail: { code: "sem_planilha", message: "Esta pendência não tem planilha de correção." },
        },
        { status: 404 },
      );
    }
    const linhas = ["Código;Local", ...p.exemplos.map((e) => `${e.code};${e.location}`)];
    return new HttpResponse(`${linhas.join("\r\n")}\r\n`, {
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": `attachment; filename="corrigir-${p.causa}.csv"`,
      },
    });
  }),
];
