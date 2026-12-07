/**
 * Estimativa do número de linhas de uma planilha, lida no navegador enquanto ela é enviada.
 * Serve só para o texto de status ("Lendo cerca de 49.300 linhas…"): não é dado do produto.
 * O número que vale é o que o backend devolve depois de ler o arquivo (ArquivoRecebido.linhas).
 *
 * - .csv/.txt: conta as quebras de linha (menos o cabeçalho).
 * - .xlsx: abre o zip só o necessário e lê a aba ATIVA (a mesma que o backend lê): primeiro o
 *   <dimension ref="A1:H49313"/> do início da aba; se ele não existir, conta os <row>.
 *
 * Nunca lança erro: se algo falhar (arquivo estranho, navegador sem DecompressionStream), volta
 * null e a tela mostra só "Lendo a planilha…".
 */

const ASSINATURA_FIM_DIRETORIO = 0x06054b50;
const ASSINATURA_DIRETORIO = 0x02014b50;
const ASSINATURA_LOCAL = 0x04034b50;

type EntradaZip = { nome: string; metodo: number; tamanho: number; inicioLocal: number };

async function bytes(arquivo: Blob, inicio: number, fim: number): Promise<DataView> {
  return new DataView(await arquivo.slice(inicio, fim).arrayBuffer());
}

/** Lista as entradas do zip pelo diretório central (o fim do arquivo). */
async function entradasDoZip(arquivo: Blob): Promise<Map<string, EntradaZip>> {
  const cauda = Math.min(arquivo.size, 65_557); // registro final (22) + comentário máximo
  const fim = await bytes(arquivo, arquivo.size - cauda, arquivo.size);
  let pos = -1;
  for (let i = fim.byteLength - 22; i >= 0; i--) {
    if (fim.getUint32(i, true) === ASSINATURA_FIM_DIRETORIO) {
      pos = i;
      break;
    }
  }
  if (pos < 0) throw new Error("zip sem diretório");
  const tamanhoDiretorio = fim.getUint32(pos + 12, true);
  const inicioDiretorio = fim.getUint32(pos + 16, true);
  const dir = await bytes(arquivo, inicioDiretorio, inicioDiretorio + tamanhoDiretorio);
  const decodificador = new TextDecoder();
  const entradas = new Map<string, EntradaZip>();
  let p = 0;
  while (p + 46 <= dir.byteLength && dir.getUint32(p, true) === ASSINATURA_DIRETORIO) {
    const tamNome = dir.getUint16(p + 28, true);
    const tamExtra = dir.getUint16(p + 30, true);
    const tamComentario = dir.getUint16(p + 32, true);
    const nome = decodificador.decode(new Uint8Array(dir.buffer, dir.byteOffset + p + 46, tamNome));
    entradas.set(nome, {
      nome,
      metodo: dir.getUint16(p + 10, true),
      tamanho: dir.getUint32(p + 20, true),
      inicioLocal: dir.getUint32(p + 42, true),
    });
    p += 46 + tamNome + tamExtra + tamComentario;
  }
  return entradas;
}

/** Os tipos do DOM declaram a entrada destes streams como BufferSource; Uint8Array é um deles. */
function transformar<S>(par: {
  readable: ReadableStream<S>;
  writable: WritableStream<never>;
}): ReadableWritablePair<S, Uint8Array> {
  return par as unknown as ReadableWritablePair<S, Uint8Array>;
}

/** Texto (UTF-8) de uma entrada, em pedaços. `aoLer` devolve true para encerrar a leitura cedo. */
async function lerEntrada(
  arquivo: Blob,
  entrada: EntradaZip,
  aoLer: (pedaco: string) => boolean | void,
): Promise<void> {
  const local = await bytes(arquivo, entrada.inicioLocal, entrada.inicioLocal + 30);
  if (local.getUint32(0, true) !== ASSINATURA_LOCAL) throw new Error("zip inválido");
  const inicio = entrada.inicioLocal + 30 + local.getUint16(26, true) + local.getUint16(28, true);
  let fluxo: ReadableStream<Uint8Array> = arquivo.slice(inicio, inicio + entrada.tamanho).stream();
  if (entrada.metodo === 8) {
    fluxo = fluxo.pipeThrough(transformar<Uint8Array>(new DecompressionStream("deflate-raw")));
  } else if (entrada.metodo !== 0) {
    throw new Error("compressão não suportada");
  }
  const leitor = fluxo.pipeThrough(transformar<string>(new TextDecoderStream())).getReader();
  try {
    for (;;) {
      const { done, value } = await leitor.read();
      if (done) return;
      if (aoLer(value)) return;
    }
  } finally {
    void leitor.cancel().catch(() => {});
  }
}

async function textoDaEntrada(arquivo: Blob, entrada: EntradaZip): Promise<string> {
  let texto = "";
  await lerEntrada(arquivo, entrada, (p) => {
    texto += p;
  });
  return texto;
}

/** Caminho (dentro do zip) da aba ativa: workbook.xml + workbook.xml.rels. */
async function caminhoDaAbaAtiva(
  arquivo: Blob,
  entradas: Map<string, EntradaZip>,
): Promise<string | null> {
  const livro = entradas.get("xl/workbook.xml");
  const relacoes = entradas.get("xl/_rels/workbook.xml.rels");
  if (livro && relacoes) {
    const xml = await textoDaEntrada(arquivo, livro);
    const ativa = Number(/<workbookView\b[^>]*\bactiveTab="(\d+)"/.exec(xml)?.[1] ?? 0); // guarda-ok: índice da aba no XML do arquivo
    const abas = [...xml.matchAll(/<sheet\b[^>]*>/g)].map(
      (m) => /\br:id="([^"]+)"/.exec(m[0])?.[1] ?? /\bid="([^"]+)"/.exec(m[0])?.[1],
    );
    const id = abas[ativa] ?? abas[0];
    if (id) {
      const rels = await textoDaEntrada(arquivo, relacoes);
      for (const m of rels.matchAll(/<Relationship\b[^>]*>/g)) {
        if (/\bId="([^"]+)"/.exec(m[0])?.[1] !== id) continue;
        const alvo = /\bTarget="([^"]+)"/.exec(m[0])?.[1];
        if (!alvo) break;
        const caminho = alvo.startsWith("/") ? alvo.slice(1) : `xl/${alvo}`;
        if (entradas.has(caminho)) return caminho;
      }
    }
  }
  if (entradas.has("xl/worksheets/sheet1.xml")) return "xl/worksheets/sheet1.xml";
  return [...entradas.keys()].find((n) => /^xl\/worksheets\/[^/]+\.xml$/.test(n)) ?? null;
}

/** Última linha da aba: <dimension ref> do início; se faltar, conta os <row>. */
async function linhasDaAba(arquivo: Blob, entrada: EntradaZip): Promise<number | null> {
  let cabeca = "";
  let dimensao: number | null = null;
  await lerEntrada(arquivo, entrada, (pedaco) => {
    cabeca += pedaco;
    const ref = /<dimension\b[^>]*\bref="[A-Z]+\d+(?::[A-Z]+(\d+))?"/.exec(cabeca);
    if (ref) {
      dimensao = ref[1] ? Number(ref[1]) : null; // guarda-ok: número da linha no XML do arquivo
      return true;
    }
    return cabeca.includes("<sheetData") || cabeca.length > 64_000;
  });
  if (dimensao !== null) return dimensao;

  let linhas = 0;
  let resto = "";
  await lerEntrada(arquivo, entrada, (pedaco) => {
    const texto = resto + pedaco;
    linhas += texto.match(/<row[\s>]/g)?.length ?? 0;
    // "<row" partido entre dois pedaços. 4 caracteres não contêm um "<row " inteiro, então
    // nada é contado duas vezes.
    resto = texto.slice(-4);
  });
  return linhas;
}

async function linhasDoXlsx(arquivo: Blob): Promise<number | null> {
  if (typeof DecompressionStream === "undefined") return null;
  const entradas = await entradasDoZip(arquivo);
  const caminho = await caminhoDaAbaAtiva(arquivo, entradas);
  const entrada = caminho ? entradas.get(caminho) : undefined;
  return entrada ? linhasDaAba(arquivo, entrada) : null;
}

async function linhasDoTexto(arquivo: Blob): Promise<number> {
  const leitor = arquivo.stream().getReader();
  let quebras = 0;
  let ultimo = 10; // "\n": arquivo vazio não tem linha
  for (;;) {
    const { done, value } = await leitor.read();
    if (done) break;
    for (const b of value) if (b === 10) quebras++;
    if (value.length > 0) ultimo = value[value.length - 1] ?? ultimo;
  }
  return quebras + (ultimo === 10 ? 0 : 1); // última linha sem "\n" no fim
}

/**
 * Número aproximado de linhas de DADOS (sem o cabeçalho); null quando não dá para saber.
 */
export async function estimarLinhas(arquivo: File): Promise<number | null> {
  try {
    const nome = arquivo.name.toLowerCase();
    const total = nome.endsWith(".xlsx")
      ? await linhasDoXlsx(arquivo)
      : nome.endsWith(".csv") || nome.endsWith(".txt")
        ? await linhasDoTexto(arquivo)
        : null;
    return total === null ? null : Math.max(total - 1, 0);
  } catch {
    return null;
  }
}

/** "812 linhas", "cerca de 49.300 linhas" (a partir de mil, arredonda para a centena). */
export function textoDeLinhas(linhas: number): string {
  if (linhas < 1000)
    return `${linhas.toLocaleString("pt-BR")} ${linhas === 1 ? "linha" : "linhas"}`;
  const redondo = Math.round(linhas / 100) * 100;
  return `cerca de ${redondo.toLocaleString("pt-BR")} linhas`;
}
