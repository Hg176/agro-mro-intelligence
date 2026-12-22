/**
 * Seu plano no mock — mesmas rotas do backend (backend/app/api/plano.py):
 *   GET  /api/v1/plano
 *   POST /api/v1/plano/assinatura            {documento}  (CPF/CNPJ "000..." → 400)
 *   POST /api/v1/plano/assinatura/cancelar
 * O estado segue ?plano= da página (demonstracao | ativo | somente_leitura | bloqueado), como o
 * GET /me. ?cobranca=desligada → sem a chave do Asaas (assinar pelo e-mail).
 * Dados fictícios: a página de pagamento é um endereço de exemplo do sandbox.
 */
import { http, HttpResponse } from "msw";

import type { DataIso, FaturaPlano, ResumoPlano } from "@/api/tipos";

import { aplicarEstadoTela, estadoPlano } from "../cenario";
import { d } from "../dados/util";

const URL_EXEMPLO = "https://sandbox.asaas.com/i/exemplo";
const dia = (v: string) => v as DataIso;

function fatura(id: number, vencimento: string, situacao: FaturaPlano["situacao"]): FaturaPlano {
  return {
    id,
    vencimento: dia(vencimento),
    valor: d("100.00"),
    forma: situacao === "paga" ? "PIX" : null,
    situacao,
    pago_em: situacao === "paga" ? dia(vencimento) : null,
    url: situacao === "pendente" || situacao === "vencida" ? URL_EXEMPLO : null,
  };
}

function cobrancaLigada(): boolean {
  return new URLSearchParams(globalThis.location?.search ?? "").get("cobranca") !== "desligada";
}

export function planoDoMock(estado = estadoPlano(), posicoes = 812): ResumoPlano {
  const demonstracao = estado === "demonstracao";
  const analisados = 10;
  const cabe = posicoes <= 1000;
  const pago = estado !== "demonstracao";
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
    assinatura_disponivel: cobrancaLigada(),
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
    assinatura: pago
      ? {
          estado: "ativa",
          documento: "***.982.247-**",
          valor: d("100.00"),
          assinante_desde: dia("2026-09-03"),
          ativo_ate: null,
          proxima_cobranca: estado === "ativo" ? dia("2027-01-03") : null,
          pagar_url: estado === "somente_leitura" ? URL_EXEMPLO : null,
        }
      : null,
    faturas: pago
      ? [
          estado === "somente_leitura"
            ? fatura(4, "2026-12-03", "vencida")
            : fatura(4, "2027-01-03", "pendente"),
          fatura(3, "2026-11-03", "paga"),
          fatura(2, "2026-10-03", "paga"),
          fatura(1, "2026-09-03", estado === "bloqueado" ? "estornada" : "paga"),
        ]
      : [],
  };
}

export const handlersPlano = [
  http.get("/api/v1/plano", async () => {
    const parada = await aplicarEstadoTela();
    if (parada) return parada;
    return HttpResponse.json(planoDoMock());
  }),
  http.post("/api/v1/plano/assinatura", async ({ request }) => {
    const { documento } = (await request.json()) as { documento: string };
    if (/^0+$/.test(documento.replace(/\D/g, ""))) {
      return HttpResponse.json(
        {
          detail: {
            code: "documento_invalido",
            message: "Confira o CPF ou CNPJ: os dígitos não batem.",
          },
        },
        { status: 400 },
      );
    }
    return HttpResponse.json({ url_pagamento: URL_EXEMPLO });
  }),
  http.post("/api/v1/plano/assinatura/cancelar", () =>
    HttpResponse.json({ ativo_ate: "2027-01-03" }),
  ),
];
