import type {
  EspacoDoUsuario,
  EstadoPlano,
  Papel,
  Permissoes,
  RespostaLogin,
  Sessao,
} from "@/api/tipos";

import { d, dia, iso } from "./util";

/**
 * O que o backend devolveria em GET /me e no login. As permissões são decididas pelo backend
 * (backend/app/core/permissoes.py: papel ∩ plano); aqui o mock repete a mesma tabela:
 * - dono: todas; analista: todas menos gerenciar_espaco; leitura: nenhuma;
 * - plano somente_leitura corta todas; demonstração corta exportar_excel.
 * Dados fictícios (e-mail @exemplo.test).
 */
const TODAS: (keyof Permissoes)[] = [
  "importar",
  "simular",
  "validar",
  "exportar_excel",
  "editar_regras",
  "editar_fotos",
  "gerenciar_espaco",
];

export function permissoesDoMock(papel: Papel, estado: EstadoPlano): Permissoes {
  const doPapel =
    papel === "dono"
      ? TODAS
      : papel === "analista"
        ? TODAS.filter((p) => p !== "gerenciar_espaco")
        : [];
  const corte: (keyof Permissoes)[] =
    estado === "somente_leitura" || estado === "bloqueado"
      ? TODAS
      : estado === "demonstracao"
        ? ["exportar_excel"]
        : [];
  return Object.fromEntries(
    TODAS.map((p) => [p, doPapel.includes(p) && !corte.includes(p)]),
  ) as Permissoes;
}

/** 03/12/2026 em Cuiabá (UTC−4) = 03/12/2026 15:00 UTC. */
const RENOVA_EM = iso("2026-12-03T15:00:00Z");

/** Espaços do usuário do mock: um só, ou dois com ?espacos=varios. */
export const ESPACO_PRINCIPAL: EspacoDoUsuario = { id: 1, nome: "Espaço de Hugo", papel: "dono" };
export const ESPACOS_VARIOS: EspacoDoUsuario[] = [
  ESPACO_PRINCIPAL,
  { id: 2, nome: "Usina Fictícia Norte", papel: "leitura" },
];

export function sessaoPorEstado(
  estado: EstadoPlano,
  {
    papel = "dono",
    outrosEspacos = false,
    equipe = false,
  }: { papel?: Papel; outrosEspacos?: boolean; equipe?: boolean } = {},
): Sessao {
  return {
    usuario: { nome: "Hugo dos Santos", email: "hugo@exemplo.test", iniciais: "HS" },
    espaco: {
      nome: "Espaço de Hugo",
      locais: 3,
      periodo: { inicio: dia("2026-07-01"), fim: dia("2026-11-11") },
      atualizacao: { em: iso("2026-11-11T14:00:00Z"), ha_dias: 2 },
    },
    plano:
      estado === "demonstracao"
        ? { estado, itens_usados: 10, itens_limite: 10, fracao_uso: d("1"), renova_em: null }
        : {
            estado,
            itens_usados: 812,
            itens_limite: 1000,
            fracao_uso: d("0.812"),
            renova_em: RENOVA_EM,
          },
    permissoes: permissoesDoMock(papel, estado),
    papel,
    tem_outros_espacos: outrosEspacos,
    equipe,
  };
}

export function respostaLogin(varios: boolean, escolhido: number | null): RespostaLogin {
  return varios
    ? { espacos: ESPACOS_VARIOS, espaco_atual_id: escolhido }
    : { espacos: [ESPACO_PRINCIPAL], espaco_atual_id: ESPACO_PRINCIPAL.id };
}
