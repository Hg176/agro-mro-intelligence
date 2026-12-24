import type { ParametrosMateriais } from "@/api/materiais";
import type { FiltroPlanejamento, OpcoesAnalise } from "@/api/tipos";

/** Chaves do TanStack Query, num lugar só (para invalidar com segurança). */
export const chaves = {
  sessao: ["sessao"] as const,
  conta: ["conta"] as const,
  plano: ["plano"] as const,
  academia: ["academia"] as const,
  notificacoes: ["notificacoes"] as const,
  preferenciasNotificacao: ["preferencias-notificacao"] as const,
  suporte: ["suporte"] as const,
  chamado: (id: string) => ["suporte", "chamado", id] as const,
  acessoPainel: ["acesso-painel"] as const,
  /** Tudo que o painel da equipe lê (menos o acesso). */
  painel: ["painel"] as const,
  chamadoDaEquipe: (id: string) => ["painel", "chamado", id] as const,
  clienteDoPainel: (id: string) => ["painel", "cliente", id] as const,
  novidadesDoPainel: ["painel", "novidades"] as const,
  videoAula: (slug: string) => ["academia-video", slug] as const,
  opcoesEntrar: ["opcoes-entrar"] as const,
  busca: (q: string) => ["busca", q] as const,
  visaoGeral: ["visao-geral"] as const,
  materiais: (p: ParametrosMateriais) =>
    ["materiais", p.q, p.filtro, p.abc, p.pqr, p.sinal, p.pagina] as const,
  todosMateriais: ["materiais"] as const,
  unidades: ["unidades"] as const,
  gruposPadrao: ["grupos-padrao"] as const,
  importacao: ["importacao"] as const,
  planejamento: (filtro: FiltroPlanejamento) => ["planejamento", filtro] as const,
  todoPlanejamento: ["planejamento"] as const,
  regras: ["regras"] as const,
  saudeDados: ["saude-dados"] as const,
  nivelServico: ["nivel-servico"] as const,
  casosControle: ["casos-controle"] as const,
  impactoMeta: (caso: string, meta: string) => ["nivel-servico", "impacto", caso, meta] as const,
  adocaoV3: ["nivel-servico", "adocao-v3"] as const,
  colunasDoArquivo: (arquivoId: string) => ["importacao", "colunas", arquivoId] as const,
  progressoCarga: (cargaId: string) => ["importacao", "carga", cargaId] as const,
  analiseMaterial: (id: number, o: OpcoesAnalise) =>
    ["analise-material", id, o.service_level, o.visual_start, o.visual_end] as const,
  fichaMaterial: (id: number) => ["ficha-material", id] as const,
  armazenamento: ["armazenamento"] as const,
};
