/**
 * Importar dados: o mock faz o papel do backend (app/api/importacao.py), no mesmo formato e com
 * as mesmas regras: tudo ou nada (linha com erro bloqueia a carga com 422 carga_bloqueada),
 * arquivo já confirmado responde 409 com o carga_id, substituir só em Movimentos. Tudo em
 * memória, por arquivo_id e carga_id.
 *
 * - ?mock=carregando | erro | vazio → GET /api/v1/importacao (vazio = sem histórico e sem MD).
 * - ?plano=somente_leitura → envio, prévia, correção e confirmação respondem 403.
 * - ?carga=falha → a confirmação responde 500 (falha no meio; nada gravado).
 */
import { http, HttpResponse } from "msw";

import type {
  ArquivoRecebido,
  DatasetImportacao,
  ErroLinhaImportacao,
  PreviaImportacao,
  ProgressoCarga,
} from "@/api/tipos";

import { aplicarEstadoTela, cargaFalha, estadoPlano, estadoTela, latencia } from "../cenario";
import {
  ABAS_DO_ARQUIVO,
  COLUNAS_DO_ARQUIVO,
  ERROS_DA_PREVIA,
  LINHAS_DO_ARQUIVO,
  PAINEL_IMPORTACAO,
  PAINEL_IMPORTACAO_VAZIO,
  RESUMO_CARGA,
} from "../dados/importacao";

const LIMITE_BYTES = 15 * 1024 * 1024;
const EXTENSOES = [".xlsx", ".csv", ".txt"];

type Dataset = DatasetImportacao;
type EstadoArquivo = {
  dataset: Dataset;
  erros: ErroLinhaImportacao[];
  previa: boolean;
  cargaId: string | null;
};

const arquivos = new Map<string, EstadoArquivo>();
const cargas = new Map<string, ProgressoCarga>();
let sequencia = 0;

const uuid = () => {
  sequencia += 1;
  return `00000000-0000-4000-8000-${String(sequencia).padStart(12, "0")}`;
};

const erroApi = (status: number, code: string, message: string, extra: object = {}) =>
  HttpResponse.json({ detail: { code, message, ...extra } }, { status });

const bloqueado = () =>
  estadoPlano() === "somente_leitura"
    ? erroApi(403, "sem_permissao", "Seu papel ou seu plano não permite esta ação.")
    : null;

const naoEncontrado = () => erroApi(404, "arquivo_nao_encontrado", "Arquivo não encontrado.");

function previa(estado: EstadoArquivo): PreviaImportacao {
  const comErro = estado.erros.filter((e) => !e.corrigido).length;
  const linhas = LINHAS_DO_ARQUIVO[estado.dataset];
  return {
    linhas_lidas: linhas,
    prontas: linhas - comErro,
    com_erro: comErro,
    erros: estado.erros,
  };
}

/** Regras do "backend" para aceitar uma correção (as mesmas de normalizar.py, simplificadas). */
function correcaoValida(erro: ErroLinhaImportacao, valor: string): boolean {
  const v = valor.trim();
  if (!v) return false;
  if (erro.campo === "average_price")
    return /^\d+(,\d{1,4})?$|^\d{1,3}(\.\d{3})+(,\d{1,4})?$/.test(v);
  if (erro.campo === "quantity")
    return /^\d+(,\d{1,4})?$/.test(v) && Number(v.replace(",", ".")) > 0;
  if (erro.campo === "direction") return /^(in|out|entrada|sa[ií]da|e|s)$/i.test(v);
  if (erro.campo === "code") return v !== "000000451180";
  return true;
}

const comoDataset = (valor: FormDataEntryValue | null): Dataset | null =>
  valor === "master_data" || valor === "movements" || valor === "pipeline" ? valor : null;

export const handlersImportacao = [
  http.get("/api/v1/importacao", async () => {
    const parada = await aplicarEstadoTela();
    if (parada) return parada;
    return HttpResponse.json(
      estadoTela() === "vazio" ? PAINEL_IMPORTACAO_VAZIO : PAINEL_IMPORTACAO,
    );
  }),

  http.post("/api/v1/importacao/arquivos", async ({ request }) => {
    await latencia();
    const proibido = bloqueado();
    if (proibido) return proibido;
    const corpo = await request.formData();
    const arquivo = corpo.get("arquivo");
    const dataset = comoDataset(corpo.get("dataset"));
    // Checagem pela forma: no Node (testes) o File do corpo não é o File global do jsdom.
    if (arquivo === null || typeof arquivo === "string") {
      return erroApi(422, "arquivo_ausente", 'Envie a planilha no campo "arquivo".');
    }
    if (dataset === null)
      return erroApi(
        422,
        "dataset_invalido",
        "Escolha Dados mestres, Movimentos ou Pedidos em aberto.",
      );
    if (arquivo.size > LIMITE_BYTES) {
      return erroApi(
        413,
        "arquivo_grande",
        "O arquivo passa de 15 MB. Divida a planilha em partes menores.",
      );
    }
    const id = uuid();
    const nome = arquivo.name.toLowerCase();
    if (!EXTENSOES.some((e) => nome.endsWith(e))) {
      return erroApi(
        422,
        "arquivo_recusado",
        "Formato não aceito. Salve como .xlsx ou .csv e envie de novo.",
        {
          arquivo_id: id,
        },
      );
    }
    arquivos.set(id, {
      dataset,
      erros: ERROS_DA_PREVIA[dataset].map((e) => ({ ...e })),
      previa: false,
      cargaId: null,
    });
    return HttpResponse.json<ArquivoRecebido>(
      {
        arquivo_id: id,
        nome: arquivo.name,
        tamanho_bytes: arquivo.size,
        linhas: LINHAS_DO_ARQUIVO[dataset],
        abas: nome.endsWith(".xlsx") ? ABAS_DO_ARQUIVO : [],
      },
      { status: 201 },
    );
  }),

  http.get("/api/v1/importacao/arquivos/:id/colunas", async ({ params }) => {
    await latencia();
    const estado = arquivos.get(String(params.id));
    if (!estado) return naoEncontrado();
    return HttpResponse.json(COLUNAS_DO_ARQUIVO[estado.dataset]);
  }),

  http.post("/api/v1/importacao/arquivos/:id/previa", async ({ params }) => {
    await latencia();
    const proibido = bloqueado();
    if (proibido) return proibido;
    const estado = arquivos.get(String(params.id));
    if (!estado) return naoEncontrado();
    if (estado.cargaId) {
      return erroApi(409, "arquivo_ja_confirmado", "Este arquivo já foi confirmado.", {
        carga_id: estado.cargaId,
      });
    }
    estado.previa = true;
    return HttpResponse.json(previa(estado));
  }),

  http.put("/api/v1/importacao/arquivos/:id/correcoes", async ({ params, request }) => {
    await latencia();
    const proibido = bloqueado();
    if (proibido) return proibido;
    const estado = arquivos.get(String(params.id));
    if (!estado) return naoEncontrado();
    const corpo = (await request.json()) as { linha: number; campo: string; valor: string };
    const erro = estado.erros.find((e) => e.linha === corpo.linha && e.campo === corpo.campo);
    if (!erro) return erroApi(422, "linha_inexistente", "Essa linha não existe no arquivo.");
    erro.valor = corpo.valor.trim() === "" ? null : corpo.valor;
    erro.corrigido = correcaoValida(erro, corpo.valor);
    return HttpResponse.json(previa(estado));
  }),

  http.post("/api/v1/importacao/arquivos/:id/confirmar", async ({ params, request }) => {
    await latencia();
    const proibido = bloqueado();
    if (proibido) return proibido;
    const estado = arquivos.get(String(params.id));
    if (!estado) return naoEncontrado();
    const { modo } = (await request.json()) as { modo: "append" | "replace" };
    if (estado.cargaId) {
      return erroApi(
        409,
        "arquivo_ja_confirmado",
        "Este arquivo já foi confirmado. Veja a carga no histórico.",
        {
          carga_id: estado.cargaId,
        },
      );
    }
    if (modo === "replace" && estado.dataset === "master_data") {
      return erroApi(
        422,
        "modo_invalido",
        "Substituir tudo só existe para Movimentos e Pedidos em aberto. Use acrescentar.",
      );
    }
    if (cargaFalha()) {
      return erroApi(500, "carga_falhou", "A gravação falhou e nada foi aplicado.", {
        carga_id: uuid(),
      });
    }
    const p = previa(estado);
    const cargaId = uuid();
    if (p.com_erro > 0) {
      cargas.set(cargaId, {
        carga_id: cargaId,
        estado: "falhou",
        gravadas: p.linhas_lidas,
        total: p.linhas_lidas,
        percentual: "100" as ProgressoCarga["percentual"],
        resumo: null,
        motivo: "Há linhas com erro; nenhuma foi aplicada. Corrija na prévia e confirme de novo.",
      });
      return erroApi(
        422,
        "carga_bloqueada",
        "Há linhas com erro; nenhuma foi aplicada. Corrija na prévia e confirme de novo.",
        { carga_id: cargaId, erros: estado.erros.filter((e) => !e.corrigido) },
      );
    }
    estado.cargaId = cargaId;
    cargas.set(cargaId, {
      carga_id: cargaId,
      estado: "concluida",
      gravadas: p.linhas_lidas,
      total: p.linhas_lidas,
      percentual: "100" as ProgressoCarga["percentual"],
      resumo: {
        ...RESUMO_CARGA[estado.dataset],
        posicoes:
          estado.dataset === "master_data" ? p.prontas : estado.dataset === "pipeline" ? 24 : 806,
        ...(estado.dataset === "pipeline" ? { pedidos: p.prontas } : {}),
      },
      motivo: null,
    });
    return HttpResponse.json({ carga_id: cargaId }, { status: 202 });
  }),

  http.get("/api/v1/importacao/cargas/:id", async ({ params }) => {
    const carga = cargas.get(String(params.id));
    if (!carga) return erroApi(404, "carga_nao_encontrada", "Carga não encontrada.");
    return HttpResponse.json(carga);
  }),

  http.get("/api/v1/importacao/modelo", async ({ request }) => {
    await latencia();
    const dataset = new URL(request.url).searchParams.get("dataset") as DatasetImportacao | null;
    const nome =
      dataset === "movements"
        ? "modelo-movimentos.xlsx"
        : dataset === "pipeline"
          ? "modelo-pedidos-em-aberto.xlsx"
          : "modelo-dados-mestres.xlsx";
    return new HttpResponse(new Uint8Array([80, 75, 3, 4]), {
      headers: {
        "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "Content-Disposition": `attachment; filename="${nome}"`,
      },
    });
  }),
];
