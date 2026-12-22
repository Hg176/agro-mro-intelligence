/**
 * Textos da ficha do material (protótipo "Ficha do material", revisão de 30/11/2026).
 * Números, situação, termômetro, meses e frase vêm prontos da API; aqui só rótulos.
 */
import type { FaixaTermometro, IndicadorFicha, NomePermissao, UsoArmazenamento } from "@/api/tipos";

/**
 * Permissão que libera enviar, trocar, reordenar e remover fotos (o backend exige a mesma).
 * Quem pode enviar foto ainda é pergunta aberta ao Sander; hoje: dono e analista, em plano que
 * permite escrita (backend/app/core/permissoes.py).
 */
export const PERMISSAO_FOTOS: NomePermissao = "editar_fotos";

export const LIMITE_FOTOS = 3;
/** Só para avisar cedo; quem decide é o backend (Pillow lê o conteúdo). */
export const TIPOS_ACEITOS = ["image/jpeg", "image/png", "image/webp"] as const;
export const MAX_BYTES = 5 * 1024 * 1024;

export const ERRO_TAMANHO = "A imagem tem mais de 5 MB. Reduza o tamanho e envie de novo.";
export const ERRO_TIPO = "Esse arquivo não é uma imagem JPG, PNG ou WebP. Escolha outra imagem.";
export const AJUDA_FOTOS =
  "JPG, PNG ou WebP até 5 MB. A primeira foto é a capa do cartão em Materiais.";

/**
 * Aviso de espaço do plano (fotos + planilhas guardadas). Só aparece de 80% para cima; os
 * números e os textos de tamanho vêm prontos do backend.
 */
export function avisoArmazenamento(uso: UsoArmazenamento): string | null {
  const quanto = `${uso.usado_texto} de ${uso.limite_texto}`;
  if (uso.estado === "cheio")
    return `Seu espaço chegou ao limite (${quanto}). Novas fotos e planilhas só entram depois de remover fotos que não usa.`;
  if (uso.estado === "aviso")
    return `Seu espaço está em ${uso.percentual}% (${quanto}). Remova fotos que não usa para não travar os próximos envios.`;
  return null;
}

/** Origem de cada valor dos dados mestres e parâmetros. */
export const ORIGEM_VALOR: Record<string, string> = {
  customer: "cliente",
  planning_parameter: "planejamento",
  master_data: "dados mestres",
  agro_mro_default: "padrão",
  not_declared: "ND",
  integer_nature: "padrão",
  master_accounting: "dados mestres",
  agro_mro_v3: "matriz V3",
  customer_matrix: "matriz do cliente",
  oldest_movement: "assumida",
};

export const XYZ_TEXTO: Record<string, string> = {
  X: "baixa criticidade",
  Y: "intermediária",
  Z: "vital",
};

export const COMPRABILIDADE_TEXTO: Record<number, string> = {
  1: "muitos fornecedores",
  2: "poucos fornecedores",
  3: "exclusivo ou prazo longo",
};

export const INDICADORES: {
  chave: IndicadorFicha;
  rotulo: string;
  unidade: "un_dia" | "un" | "dias" | "giro";
  casas: 1 | 2;
}[] = [
  { chave: "average_daily_consumption", rotulo: "Consumo médio", unidade: "un_dia", casas: 2 },
  { chave: "daily_demand_std_dev", rotulo: "Desvio diário", unidade: "un", casas: 2 },
  { chave: "tmea_days", rotulo: "TMEA", unidade: "dias", casas: 1 },
  { chave: "average_stock", rotulo: "Estoque médio", unidade: "un", casas: 1 },
  { chave: "coverage_days", rotulo: "Cobertura", unidade: "dias", casas: 1 },
  { chave: "turnover", rotulo: "Giro", unidade: "giro", casas: 2 },
];

export const FAIXA: Record<FaixaTermometro["kind"], { cor: string; texto: string }> = {
  below_safety: { cor: "bg-status-ruptura-bg", texto: "abaixo do ES" },
  below_reorder: { cor: "bg-status-alerta-bg", texto: "entre ES e PP" },
  within_limits: { cor: "bg-verde-100", texto: "entre PP e EM" },
  above_maximum: { cor: "bg-status-alerta-bg", texto: "acima do EM" },
};

export const SIGLA_LIMITE: Record<string, string> = {
  stock_quantity: "Saldo",
  safety_stock: "ES",
  reorder_point: "PP",
  maximum_stock: "EM",
};

export const NOTA_TERMOMETRO =
  "Faixas: vermelho abaixo do ES, âmbar entre ES e PP, verde entre PP e EM, âmbar acima do EM. Os limites vêm prontos do backend.";
export const NOTA_INDICADORES = "Sem valor calculável aparece NC com o motivo, nunca zero.";
export const NOTA_PEDIDOS =
  "Pedidos não entram no saldo nem no cálculo; aparecem aqui só como aviso.";
export const MOTIVO_EDITAR_EM_BREVE =
  "A edição do cadastro depende da definição dos campos com o Sander.";
export const CADASTRO_VAZIO =
  "Descrição longa, aplicação, grupos, criticidade, código substituto e observações entram com a importação do cadastro.";

/** "2026-09" → "set/26" (só texto). */
const MESES: Record<string, string> = {
  "01": "jan",
  "02": "fev",
  "03": "mar",
  "04": "abr",
  "05": "mai",
  "06": "jun",
  "07": "jul",
  "08": "ago",
  "09": "set",
  "10": "out",
  "11": "nov",
  "12": "dez",
};
export function rotuloDoMes(periodo: string): string {
  const [ano, mes] = periodo.split("-");
  const nome = MESES[mes ?? ""];
  return nome && ano ? `${nome}/${ano.slice(2)}` : periodo;
}
