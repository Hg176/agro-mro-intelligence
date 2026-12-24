import { http, HttpResponse } from "msw";

import { handlersAcademia } from "./academia";
import { handlersAdmin } from "./admin";
import { handlersAnaliseMaterial } from "./analiseMaterial";
import { handlersArmazenamento } from "./armazenamento";
import { handlersBusca } from "./busca";
import { handlersCadastros } from "./cadastros";
import { handlersCasosControle } from "./casosControle";
import { handlersConta } from "./conta";
import { handlersFichaMaterial } from "./fichaMaterial";
import { handlersImportacao } from "./importacao";
import { handlersMateriais } from "./materiais";
import { handlersNivelServico } from "./nivelServico";
import { handlersNotificacoes } from "./notificacoes";
import { handlersPlanejamento } from "./planejamento";
import { handlersPlano } from "./plano";
import { handlersRegras } from "./regras";
import { handlersSaudeDados } from "./saudeDados";
import { handlersSessao } from "./sessao";
import { handlersSuporte } from "./suporte";
import { handlersUso } from "./uso";
import { handlersVisaoGeral } from "./visaoGeral";

/** Rota /api/v1 sem mock ainda: responde 501 em vez de ir para a rede. */
const semMock = http.all("/api/v1/*", ({ request }) =>
  HttpResponse.json(
    { detail: `Rota ainda sem mock: ${request.method} ${new URL(request.url).pathname}` },
    { status: 501 },
  ),
);

export const handlers = [
  ...handlersSessao,
  ...handlersConta,
  ...handlersPlano,
  ...handlersAcademia,
  ...handlersNotificacoes,
  ...handlersSuporte,
  ...handlersAdmin,
  ...handlersUso,
  ...handlersBusca,
  ...handlersVisaoGeral,
  ...handlersMateriais,
  ...handlersCadastros,
  ...handlersImportacao,
  ...handlersPlanejamento,
  ...handlersRegras,
  ...handlersSaudeDados,
  ...handlersNivelServico,
  ...handlersCasosControle,
  ...handlersAnaliseMaterial,
  ...handlersFichaMaterial,
  ...handlersArmazenamento,
  semMock,
];
