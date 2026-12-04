/**
 * Visão geral no mesmo formato de app/api/visao_geral.py.
 * - ?mock=carregando | erro | vazio → estados da tela;
 * - ?visao=calculando → 202 { estado: "calculando" } na 1ª leitura (como logo depois de uma
 *   carga) e a Visão geral nas seguintes.
 */
import { http, HttpResponse } from "msw";

import type { VisaoGeral, VisaoGeralCalculando } from "@/api/tipos";

import { aplicarEstadoTela, estadoTela } from "../cenario";
import { VISAO_GERAL, VISAO_GERAL_VAZIA } from "../dados/visaoGeral";

const MENSAGEM = "Calculando a leitura com os dados mais recentes. Isso leva alguns segundos.";
let leiturasCalculando = 0;

const pediuCalculando = () =>
  new URLSearchParams(globalThis.location?.search ?? "").get("visao") === "calculando";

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
        { estado: "calculando", message: MENSAGEM },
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
