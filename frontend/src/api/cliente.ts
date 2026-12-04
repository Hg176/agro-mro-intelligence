/**
 * Cliente HTTP da API (/api/v1).
 *
 * - credentials: "include": a sessão é um cookie HttpOnly. O front nunca guarda token.
 * - JSON por padrão; FormData passa direto (upload de planilha).
 * - Timeout com AbortController. Nada de retry de escrita aqui (D12: escrita incerta
 *   nunca tem retry automático).
 * - Erro sempre como ApiErro { status, codigo, mensagem }. A mensagem é curta e humana:
 *   nunca a stack nem a resposta crua do servidor.
 * - 401 de qualquer rota avisa quem estiver ouvindo (o ProvedorSessao derruba a sessão).
 * - Escritas (POST/PUT/PATCH/DELETE) levam X-Requested-With: agro-mro (proteção CSRF do backend:
 *   sem ele, 403 "csrf").
 * - 429 vira "muitas_tentativas"; 409 com detail.code "espaco_nao_escolhido" vira esse código
 *   (a área /app manda escolher o espaço); os outros 409 continuam "conflito".
 */

export const BASE_API = "/api/v1";
export const TIMEOUT_PADRAO_MS = 20_000;

export type CodigoErro =
  | "sessao_expirada"
  | "sem_permissao"
  | "nao_encontrado"
  | "conflito"
  | "espaco_nao_escolhido"
  | "credenciais_invalidas"
  | "muitas_tentativas"
  | "arquivo_grande"
  | "validacao"
  | "servidor"
  | "indisponivel"
  | "tempo_esgotado"
  | "rede"
  | "resposta_invalida"
  | "desconhecido";

const MENSAGENS: Record<CodigoErro, string> = {
  sessao_expirada: "Sua sessão terminou. Entre de novo para continuar.",
  sem_permissao: "Seu plano não permite esta ação.",
  nao_encontrado: "Não encontramos o que você procurou.",
  conflito: "Os dados mudaram desde a última leitura. Atualize a página e confira.",
  espaco_nao_escolhido: "Escolha um espaço para continuar.",
  credenciais_invalidas: "E-mail ou senha não conferem. Confira os dois e tente de novo.",
  muitas_tentativas: "Muitas tentativas. Espere 15 minutos e tente de novo.",
  arquivo_grande: "O arquivo passa do limite de 15 MB.",
  validacao: "Alguns dados não foram aceitos. Confira os campos e tente de novo.",
  servidor: "Não foi possível concluir agora. Tente de novo em instantes.",
  indisponivel: "O serviço está indisponível no momento. Tente de novo em instantes.",
  tempo_esgotado: "A resposta demorou demais. Confira sua conexão e tente de novo.",
  rede: "Sem conexão com o servidor. Confira sua internet e tente de novo.",
  resposta_invalida: "Recebemos uma resposta que não conseguimos ler.",
  desconhecido: "Algo deu errado. Tente de novo.",
};

/** Erro da API, já traduzido para a tela. */
export class ApiErro extends Error {
  readonly status: number;
  readonly codigo: CodigoErro;
  readonly mensagem: string;
  /**
   * O `detail` do FastAPI, só em erro de regra (403, 404, 409, 413, 422). Em 5xx e 401 é
   * sempre null: nada do servidor vaza. Ex.: a análise do material indisponível manda
   * { code, issues } para a tela mostrar o motivo.
   */
  readonly detalhe: unknown;

  constructor(status: number, codigo: CodigoErro, mensagem?: string, detalhe: unknown = null) {
    const texto = mensagem ?? MENSAGENS[codigo];
    super(texto);
    this.name = "ApiErro";
    this.status = status;
    this.codigo = codigo;
    this.mensagem = texto;
    this.detalhe = detalhe;
  }

  get sessaoExpirada() {
    return this.codigo === "sessao_expirada";
  }

  get semPermissao() {
    return this.codigo === "sem_permissao";
  }

  get espacoNaoEscolhido() {
    return this.codigo === "espaco_nao_escolhido";
  }
}

export function codigoPorStatus(status: number): CodigoErro {
  if (status === 401) return "sessao_expirada";
  if (status === 403) return "sem_permissao";
  if (status === 404) return "nao_encontrado";
  if (status === 409) return "conflito";
  if (status === 413) return "arquivo_grande";
  if (status === 429) return "muitas_tentativas";
  if (status === 400 || status === 422) return "validacao";
  if (status === 502 || status === 503 || status === 504) return "indisponivel";
  if (status >= 500) return "servidor";
  return "desconhecido";
}

/**
 * Mensagem do backend só é usada quando é texto curto (FastAPI: { detail: "..." } ou
 * { detail: { message: "..." } }) e o erro é de regra (403, 404, 409, 413, 422).
 * Em 5xx a mensagem é sempre a nossa: nada do servidor vaza para a tela.
 */
/**
 * Código pelo status e, em dois casos, pelo detail.code do backend:
 * - 409 espaco_nao_escolhido (área /app sem espaço; backend deps.workspace_atual);
 * - 401 credenciais_invalidas (só no login, onde o 401 é resposta de regra: ignorar401).
 */
function codigoDoErro(status: number, detalhe: unknown): CodigoErro {
  if (
    status === 401 &&
    typeof detalhe === "object" &&
    detalhe !== null &&
    (detalhe as { code?: unknown }).code === "credenciais_invalidas"
  ) {
    return "credenciais_invalidas";
  }
  if (
    status === 409 &&
    typeof detalhe === "object" &&
    detalhe !== null &&
    (detalhe as { code?: unknown }).code === "espaco_nao_escolhido"
  ) {
    return "espaco_nao_escolhido";
  }
  return codigoPorStatus(status);
}

function detalheDoCorpo(corpo: unknown, status: number, regra401 = false): unknown {
  if (status >= 500 || (status === 401 && !regra401)) return null;
  if (typeof corpo !== "object" || corpo === null || !("detail" in corpo)) return null;
  return (corpo as { detail: unknown }).detail ?? null;
}

function mensagemDoCorpo(corpo: unknown, status: number, regra401 = false): string | undefined {
  if (status >= 500 || (status === 401 && !regra401)) return undefined;
  if (typeof corpo !== "object" || corpo === null || !("detail" in corpo)) return undefined;
  const detalhe = (corpo as { detail: unknown }).detail;
  const texto =
    typeof detalhe === "string"
      ? detalhe
      : typeof detalhe === "object" && detalhe !== null && "message" in detalhe
        ? (detalhe as { message: unknown }).message
        : undefined;
  if (typeof texto !== "string") return undefined;
  const limpo = texto.trim();
  return limpo.length > 0 && limpo.length <= 240 ? limpo : undefined;
}

/* ------------------------------------------------------------------------------------------
 * Sessão expirada (401)
 * ---------------------------------------------------------------------------------------- */

type OuvinteSessao = (erro: ApiErro) => void;
const ouvintesSessao = new Set<OuvinteSessao>();

/** Registra quem reage a um 401 (o ProvedorSessao). Devolve a função para cancelar. */
export function aoExpirarSessao(ouvinte: OuvinteSessao): () => void {
  ouvintesSessao.add(ouvinte);
  return () => {
    ouvintesSessao.delete(ouvinte);
  };
}

/* ------------------------------------------------------------------------------------------
 * request<T>()
 * ---------------------------------------------------------------------------------------- */

export type MetodoHttp = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

/** Cabeçalho exigido pelo backend nas escritas (middleware ProtecaoCsrf). */
export const CABECALHO_CSRF = { nome: "X-Requested-With", valor: "agro-mro" } as const;

export type OpcoesRequest = {
  metodo?: MetodoHttp;
  /** Objeto vira JSON; FormData vai como multipart. */
  corpo?: unknown;
  /** Parâmetros de consulta; null/undefined/"" ficam de fora. */
  parametros?: Record<string, string | number | boolean | null | undefined>;
  sinal?: AbortSignal;
  timeoutMs?: number;
  /** Rotas que esperam 401 como resposta normal (ex.: login) não derrubam a sessão. */
  ignorar401?: boolean;
};

function montarUrl(caminho: string, parametros: OpcoesRequest["parametros"]): string {
  const busca = new URLSearchParams();
  for (const [chave, valor] of Object.entries(parametros ?? {})) {
    if (valor === null || valor === undefined || valor === "") continue;
    busca.set(chave, String(valor));
  }
  const consulta = busca.toString();
  // Mesma origem da página. Absoluta porque o fetch do Node (testes) não aceita URL relativa.
  const origem = globalThis.location?.origin ?? "http://localhost";
  return `${origem}${BASE_API}${caminho}${consulta ? `?${consulta}` : ""}`;
}

/** Faz a chamada e trata erro, 401 e timeout. Devolve a resposta OK para quem lê o corpo. */
async function enviar(caminho: string, opcoes: OpcoesRequest, aceita: string): Promise<Response> {
  const { metodo = "GET", corpo, parametros, sinal, timeoutMs = TIMEOUT_PADRAO_MS } = opcoes;

  const controle = new AbortController();
  let esgotou = false;
  const relogio = setTimeout(() => {
    esgotou = true;
    controle.abort();
  }, timeoutMs);
  const repassarCancelamento = () => controle.abort();
  if (sinal) {
    if (sinal.aborted) controle.abort();
    else sinal.addEventListener("abort", repassarCancelamento, { once: true });
  }

  const cabecalhos = new Headers({ Accept: aceita });
  if (metodo !== "GET") cabecalhos.set(CABECALHO_CSRF.nome, CABECALHO_CSRF.valor);
  let corpoEnviado: BodyInit | undefined;
  if (corpo instanceof FormData) {
    corpoEnviado = corpo;
  } else if (corpo !== undefined) {
    cabecalhos.set("Content-Type", "application/json");
    corpoEnviado = JSON.stringify(corpo);
  }

  let resposta: Response;
  try {
    resposta = await fetch(montarUrl(caminho, parametros), {
      method: metodo,
      headers: cabecalhos,
      body: corpoEnviado,
      credentials: "include",
      cache: "no-store",
      signal: controle.signal,
    });
  } catch (erro) {
    if (esgotou) throw new ApiErro(0, "tempo_esgotado");
    if (sinal?.aborted) throw erro; // cancelamento pedido por quem chamou (TanStack Query)
    throw new ApiErro(0, "rede");
  } finally {
    clearTimeout(relogio);
    sinal?.removeEventListener("abort", repassarCancelamento);
  }

  if (!resposta.ok) {
    const corpoErro: unknown = await resposta.json().catch(() => undefined);
    // Com ignorar401 (login), o 401 é resposta de regra: o detail e a mensagem valem.
    const regra401 = opcoes.ignorar401 === true;
    const detalhe = detalheDoCorpo(corpoErro, resposta.status, regra401);
    const erro = new ApiErro(
      resposta.status,
      codigoDoErro(resposta.status, detalhe),
      mensagemDoCorpo(corpoErro, resposta.status, regra401),
      detalhe,
    );
    if (erro.sessaoExpirada && !opcoes.ignorar401) {
      for (const ouvinte of ouvintesSessao) ouvinte(erro);
    }
    throw erro;
  }
  return resposta;
}

export async function request<T>(caminho: string, opcoes: OpcoesRequest = {}): Promise<T> {
  const resposta = await enviar(caminho, opcoes, "application/json");
  if (resposta.status === 204) return undefined as T;
  try {
    return (await resposta.json()) as T;
  } catch {
    throw new ApiErro(resposta.status, "resposta_invalida");
  }
}

/* ------------------------------------------------------------------------------------------
 * Envio com progresso (upload de planilha)
 * ---------------------------------------------------------------------------------------- */

/**
 * POST multipart com o progresso REAL do envio (o fetch não informa o progresso do upload; o
 * XMLHttpRequest informa). Mesmas regras de request(): cookie da sessão, cabeçalho de CSRF,
 * timeout, ApiErro com a mensagem curta, 401 derruba a sessão, nenhuma nova tentativa.
 * aoProgresso recebe a fração enviada (0 a 1); 1 = o arquivo chegou e o backend está lendo.
 */
export function enviarComProgresso<T>(
  caminho: string,
  corpo: FormData,
  {
    timeoutMs = TIMEOUT_PADRAO_MS,
    aoProgresso,
  }: { timeoutMs?: number; aoProgresso?: (fracao: number) => void },
): Promise<T> {
  return new Promise<T>((resolver, rejeitar) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", montarUrl(caminho, undefined));
    xhr.withCredentials = true;
    xhr.timeout = timeoutMs;
    xhr.setRequestHeader("Accept", "application/json");
    xhr.setRequestHeader(CABECALHO_CSRF.nome, CABECALHO_CSRF.valor);
    xhr.upload.addEventListener("progress", (e) => {
      if (e.lengthComputable && e.total > 0) aoProgresso?.(Math.min(e.loaded / e.total, 1));
    });
    xhr.upload.addEventListener("load", () => aoProgresso?.(1));
    xhr.addEventListener("timeout", () => rejeitar(new ApiErro(0, "tempo_esgotado")));
    xhr.addEventListener("error", () => rejeitar(new ApiErro(0, "rede")));
    xhr.addEventListener("load", () => {
      let dados: unknown;
      try {
        dados = xhr.responseText ? JSON.parse(xhr.responseText) : undefined;
      } catch {
        dados = undefined;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        if (dados === undefined) rejeitar(new ApiErro(xhr.status, "resposta_invalida"));
        else resolver(dados as T);
        return;
      }
      const detalhe = detalheDoCorpo(dados, xhr.status);
      const erro = new ApiErro(
        xhr.status,
        codigoDoErro(xhr.status, detalhe),
        mensagemDoCorpo(dados, xhr.status),
        detalhe,
      );
      if (erro.sessaoExpirada) for (const ouvinte of ouvintesSessao) ouvinte(erro);
      rejeitar(erro);
    });
    xhr.send(corpo);
  });
}

/* ------------------------------------------------------------------------------------------
 * Arquivos (Baixar Excel)
 * ---------------------------------------------------------------------------------------- */

export type ArquivoBaixado = { conteudo: Blob; nome: string };

/** Nome do arquivo no Content-Disposition (filename*=UTF-8'' ou filename="..."). */
export function nomeDoArquivo(cabecalho: string | null, padrao: string): string {
  if (!cabecalho) return padrao;
  const codificado = /filename*=UTF-8''([^;]+)/i.exec(cabecalho)?.[1];
  if (codificado) {
    try {
      return decodeURIComponent(codificado.trim());
    } catch {
      /* cai no filename simples */
    }
  }
  const simples = /filename="?([^";]+)"?/i.exec(cabecalho)?.[1];
  return simples?.trim() || padrao;
}

/** GET de um arquivo pronto do backend (o front não monta planilha). */
export async function baixarArquivo(
  caminho: string,
  opcoes: OpcoesRequest & { nomePadrao: string },
): Promise<ArquivoBaixado> {
  const resposta = await enviar(
    caminho,
    { ...opcoes, timeoutMs: opcoes.timeoutMs ?? 60_000 },
    "*/*",
  );
  return {
    conteudo: await resposta.blob(),
    nome: nomeDoArquivo(resposta.headers.get("Content-Disposition"), opcoes.nomePadrao),
  };
}
