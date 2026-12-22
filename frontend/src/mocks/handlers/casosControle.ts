/**
 * Casos de controle. O mock faz o papel do backend: guarda a ação e a observação por alerta,
 * valida o tamanho e volta ao padrão. reiniciarCasosControle() limpa (os testes chamam).
 *
 * - ?mock=carregando | erro → GET /api/v1/casos-controle.
 * - ?plano=somente_leitura → escritas respondem 403.
 */
import { http, HttpResponse } from "msw";

import type { CasoControle, CasosControle, DataHoraIso } from "@/api/tipos";

import { aplicarEstadoTela, estadoPlano, latencia } from "../cenario";

type Base = Omit<CasoControle, "acao" | "observacao" | "origem" | "alterado_em">;

const BASE: Base[] = [
  {
    codigo: "AM-EST-001",
    gravidade: "critico",
    nome: "Saldo negativo",
    descricao: "As saídas superam as entradas registradas.",
    acao_padrao: "Revise o saldo inicial e as movimentações deste item.",
    sinal: "saldo_negativo",
    filtro: "saldo_negativo",
    posicoes: 3,
    motivo: null,
  },
  {
    codigo: "AM-REP-001",
    gravidade: "alto",
    nome: "Reposição indicada",
    descricao: "O saldo está abaixo do ponto de pedido calculado.",
    acao_padrao: "Avalie iniciar a reposição e confirme o prazo do fornecedor.",
    sinal: "reposicao_indicada",
    filtro: "abaixo_pp",
    posicoes: 47,
    motivo: null,
  },
  {
    codigo: "AM-EST-002",
    gravidade: "moderado",
    nome: "Estoque acima do limite",
    descricao: "O saldo supera o estoque máximo do cenário selecionado.",
    acao_padrao: "Revise compras abertas e o consumo esperado.",
    sinal: "acima_maximo",
    filtro: null,
    posicoes: 112,
    motivo: null,
  },
  {
    codigo: "AM-DAD-001",
    gravidade: "moderado",
    nome: "Histórico insuficiente",
    descricao: "O motor não conseguiu sustentar o cálculo.",
    acao_padrao: "Complete ou corrija o histórico antes de decidir.",
    sinal: "historico_insuficiente",
    filtro: "sem_calculo",
    posicoes: null,
    motivo: "Regra em definição: por enquanto este alerta não marca nenhuma posição.",
  },
  {
    codigo: "AM-DAD-002",
    gravidade: "moderado",
    nome: "Preço ausente",
    descricao: "O valor financeiro do item pode estar incompleto.",
    acao_padrao: "Informe o preço médio ou importe uma entrada valorizada.",
    sinal: "preco_ausente",
    filtro: null,
    posicoes: null,
    motivo: "Regra em definição: por enquanto este alerta não marca nenhuma posição.",
  },
  {
    codigo: "AM-COB-001",
    gravidade: "moderado",
    nome: "Cobertura elevada",
    descricao: "O saldo cobre mais de um ano do consumo observado.",
    acao_padrao: "Avalie excedente, obsolescência ou redistribuição.",
    sinal: null,
    filtro: null,
    posicoes: 64,
    motivo: null,
  },
  {
    codigo: "AM-GIR-001",
    gravidade: "baixo",
    nome: "Item sem giro",
    descricao: "Não foi identificado giro anual positivo.",
    acao_padrao: "Confirme se o item permanece necessário e ativo.",
    sinal: "sem_giro",
    filtro: "parados",
    posicoes: 0,
    motivo: null,
  },
  {
    codigo: "AM-PAR-001",
    gravidade: "informativo",
    nome: "Parâmetro definido por você",
    descricao: "Um valor declarado substitui o cálculo do motor.",
    acao_padrao: "Confirme periodicamente se o parâmetro continua válido.",
    sinal: "parametro_cliente",
    filtro: null,
    posicoes: 6,
    motivo: null,
  },
];

let proprias: Record<
  string,
  { acao: string; observacao: string | null; alterado_em: DataHoraIso }
> = {};

export function reiniciarCasosControle() {
  proprias = {};
}

function resposta(): CasosControle {
  const casos = BASE.map((b): CasoControle => {
    const p = proprias[b.codigo];
    return {
      ...b,
      acao: p?.acao ?? b.acao_padrao,
      observacao: p?.observacao ?? null,
      origem: p ? "cliente" : "padrao",
      alterado_em: p?.alterado_em ?? null,
    };
  });
  return {
    casos,
    posicoes: 812,
    casos_com_posicoes: casos.filter((c) => (c.posicoes ?? 0) > 0).length,
    personalizados: Object.keys(proprias).length,
  };
}

function bloqueio(codigo: string) {
  if (estadoPlano() === "somente_leitura") {
    return HttpResponse.json({ detail: "Seu espaço está em somente leitura." }, { status: 403 });
  }
  if (!BASE.some((b) => b.codigo === codigo)) {
    return HttpResponse.json({ detail: "Alerta não encontrado." }, { status: 404 });
  }
  return null;
}

export const handlersCasosControle = [
  http.get("/api/v1/casos-controle", async () => {
    const parada = await aplicarEstadoTela();
    if (parada) return parada;
    return HttpResponse.json(resposta());
  }),

  http.put("/api/v1/casos-controle/:codigo", async ({ params, request }) => {
    await latencia();
    const codigo = String(params.codigo);
    const parada = bloqueio(codigo);
    if (parada) return parada;
    const corpo = (await request.json()) as { acao: string; observacao: string | null };
    const acao = corpo.acao.trim();
    const observacao = corpo.observacao?.trim() || null;
    if (!acao) {
      return HttpResponse.json(
        { detail: "Escreva a ação para sua operação ou volte ao padrão Agro MRO." },
        { status: 422 },
      );
    }
    if (acao.length > 300) {
      return HttpResponse.json({ detail: "A ação pode ter até 300 caracteres." }, { status: 422 });
    }
    if (observacao && observacao.length > 500) {
      return HttpResponse.json(
        { detail: "A observação interna pode ter até 500 caracteres." },
        { status: 422 },
      );
    }
    const padrao = BASE.find((b) => b.codigo === codigo)?.acao_padrao;
    if (acao === padrao && !observacao) {
      delete proprias[codigo];
    } else {
      proprias[codigo] = { acao, observacao, alterado_em: new Date().toISOString() as DataHoraIso };
    }
    return HttpResponse.json(resposta());
  }),

  http.delete("/api/v1/casos-controle/:codigo", async ({ params }) => {
    await latencia();
    const codigo = String(params.codigo);
    const parada = bloqueio(codigo);
    if (parada) return parada;
    delete proprias[codigo];
    return HttpResponse.json(resposta());
  }),
];
