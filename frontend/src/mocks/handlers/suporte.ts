/**
 * Suporte no mock — mesmas rotas do backend (backend/app/api/suporte.py). Padrão: um chamado
 * respondido e um resolvido. reiniciarSuporte() volta ao padrão (os testes chamam).
 * - ?mock=carregando | erro | vazio → GET /api/v1/suporte.
 */
import { http, HttpResponse } from "msw";

import type { Chamado, DataHoraIso, MensagemChamado, NovoChamado, Suporte } from "@/api/tipos";

import { aplicarEstadoTela, estadoTela, latencia } from "../cenario";

const ASSUNTOS: Suporte["assuntos"] = [
  { codigo: "importacao", rotulo: "Importação de dados" },
  { codigo: "calculo", rotulo: "Números e cálculo" },
  { codigo: "cobranca", rotulo: "Plano e pagamento" },
  { codigo: "acesso", rotulo: "Conta e acesso" },
  { codigo: "sugestao", rotulo: "Sugestão" },
  { codigo: "outro", rotulo: "Outro assunto" },
];

const em = (iso: string) => iso as DataHoraIso;

const BASE: Chamado[] = [
  {
    id: 12,
    assunto: "importacao",
    assunto_rotulo: "Importação de dados",
    titulo: "A coluna Local não foi reconhecida",
    estado: "respondido",
    criado_em: em("2026-12-23T13:10:00Z"),
    atualizado_em: em("2026-12-23T18:42:00Z"),
    mensagens: [
      {
        id: 31,
        autor: "cliente",
        texto:
          "Enviei a planilha de Dados mestres e o sistema não reconheceu a coluna Local.\nNo meu arquivo ela se chama Depósito.",
        criada_em: em("2026-12-23T13:10:00Z"),
      },
      {
        id: 32,
        autor: "equipe",
        texto:
          "Olá! No passo Colunas, escolha Depósito no campo Local. O sistema guarda essa escolha para as próximas importações.",
        criada_em: em("2026-12-23T18:42:00Z"),
      },
    ],
  },
  {
    id: 9,
    assunto: "sugestao",
    assunto_rotulo: "Sugestão",
    titulo: "Filtrar materiais por fornecedor",
    estado: "resolvido",
    criado_em: em("2026-12-18T12:00:00Z"),
    atualizado_em: em("2026-12-19T14:20:00Z"),
    mensagens: [
      {
        id: 20,
        autor: "cliente",
        texto: "Seria útil filtrar por fornecedor.",
        criada_em: em("2026-12-18T12:00:00Z"),
      },
    ],
  },
];

let chamados: Chamado[] = [];

export function reiniciarSuporte() {
  chamados = structuredClone(BASE);
}
reiniciarSuporte();

const agora = () => em(new Date().toISOString());
const proximoId = (ids: number[]) => Math.max(0, ...ids) + 1;

function mensagem(texto: string): MensagemChamado {
  const ids = chamados.flatMap((c) => c.mensagens.map((m) => m.id));
  return { id: proximoId(ids), autor: "cliente", texto: texto.trim(), criada_em: agora() };
}

function painel(): Suporte {
  const lista = estadoTela() === "vazio" ? [] : chamados;
  return {
    chamados: lista
      .map(({ mensagens: _, ...resumo }) => resumo)
      .sort((a, b) => b.atualizado_em.localeCompare(a.atualizado_em)),
    abertos: lista.filter((c) => c.estado === "aberto").length,
    respondidos: lista.filter((c) => c.estado === "respondido").length,
    assuntos: ASSUNTOS,
  };
}

const achar = (id: unknown) => chamados.find((c) => String(c.id) === id);
const naoEncontrado = () =>
  HttpResponse.json(
    { detail: { code: "chamado_nao_encontrado", message: "Chamado não encontrado." } },
    { status: 404 },
  );

export const handlersSuporte = [
  http.get("/api/v1/suporte", async () => {
    const parada = await aplicarEstadoTela();
    return parada ?? HttpResponse.json(painel());
  }),

  http.post("/api/v1/suporte/chamados", async ({ request }) => {
    await latencia();
    const novo = (await request.json()) as NovoChamado;
    const criada = mensagem(novo.mensagem);
    const chamado: Chamado = {
      id: proximoId(chamados.map((c) => c.id)),
      assunto: novo.assunto,
      assunto_rotulo: ASSUNTOS.find((a) => a.codigo === novo.assunto)?.rotulo ?? "",
      titulo: novo.titulo.trim(),
      estado: "aberto",
      criado_em: criada.criada_em,
      atualizado_em: criada.criada_em,
      mensagens: [criada],
    };
    chamados.push(chamado);
    return HttpResponse.json(chamado, { status: 201 });
  }),

  http.get("/api/v1/suporte/chamados/:id", async ({ params }) => {
    await latencia();
    const chamado = achar(params.id);
    return chamado ? HttpResponse.json(chamado) : naoEncontrado();
  }),

  http.post("/api/v1/suporte/chamados/:id/mensagens", async ({ params, request }) => {
    await latencia();
    const chamado = achar(params.id);
    if (!chamado) return naoEncontrado();
    const criada = mensagem(((await request.json()) as { mensagem: string }).mensagem);
    chamado.mensagens.push(criada);
    chamado.estado = "aberto";
    chamado.atualizado_em = criada.criada_em;
    return HttpResponse.json(chamado);
  }),

  http.post("/api/v1/suporte/chamados/:id/resolvido", async ({ params }) => {
    await latencia();
    const chamado = achar(params.id);
    if (!chamado) return naoEncontrado();
    chamado.estado = "resolvido";
    chamado.atualizado_em = agora();
    return HttpResponse.json(chamado);
  }),
];
