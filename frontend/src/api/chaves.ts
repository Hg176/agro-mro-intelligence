import type { ParametrosMateriais } from "@/api/materiais";
import type { OpcoesAnalise } from "@/api/tipos";

/** Chaves do TanStack Query, num lugar só (para invalidar com segurança). */
export const chaves = {
  sessao: ["sessao"] as const,
  busca: (q: string) => ["busca", q] as const,
  visaoGeral: ["visao-geral"] as const,
  materiais: (p: ParametrosMateriais) => ["materiais", p.q, p.filtro, p.pagina] as const,
  todosMateriais: ["materiais"] as const,
  analiseMaterial: (id: number, o: OpcoesAnalise) =>
    ["analise-material", id, o.service_level, o.visual_start, o.visual_end] as const,
};
