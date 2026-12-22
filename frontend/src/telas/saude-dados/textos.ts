/**
 * Textos da Saúde dos dados, por causa (app/services/saude_dados.py). A causa e as contagens
 * vêm da API; aqui só o que cada uma quer dizer em português. A ficha do material usa os mesmos
 * textos no "por que está sem cálculo".
 */
import type { CausaSaude } from "@/api/tipos";

export type TextoDaCausa = {
  /** Nome curto da pendência. */
  titulo: string;
  /** O que fica sem cálculo por causa dela. */
  trava: string;
  /** Como resolver, em uma ou duas frases. */
  resolver: string;
  /** Frase curta para a ficha: "Falta o lead time". */
  curta: string;
};

export const CAUSAS: Record<CausaSaude, TextoDaCausa> = {
  sem_dados_mestres: {
    titulo: "Movimento sem Dados Mestres",
    trava: "Tudo. Sem cadastro, a posição não tem período, saldo nem preço.",
    resolver:
      "Baixe a planilha, complete a linha de cada posição (descrição, unidade, datas, saldo, preço e lead time) e importe em Dados Mestres. Se o item não é mais usado, pode ignorar.",
    curta: "Esta posição só existe nos movimentos: falta a linha dela nos Dados Mestres",
  },
  periodo_invalido: {
    titulo: "Período incompleto nos Dados Mestres",
    trava: "Tudo: classes, indicadores, ES, PP e EM.",
    resolver:
      "Preencha a data inicial e a data final do saldo (a final igual ou depois da inicial) e importe de novo em Dados Mestres.",
    curta: "Falta a data inicial ou final do saldo nos Dados Mestres, ou elas estão invertidas",
  },
  movimento_invalido: {
    titulo: "Movimento recusado pelo cálculo",
    trava: "Tudo: classes, indicadores, ES, PP e EM.",
    resolver:
      "Há movimento com quantidade, data ou tipo que o cálculo não aceita. Confira os movimentos desses itens no ERP e importe de novo em Movimentos.",
    curta: "Há um movimento desta posição que o cálculo não aceita",
  },
  sem_preco: {
    titulo: "Preço vazio ou zero",
    trava:
      "O valor do estoque. Na classificação ABC, essas posições estão com R$ 0,01 (padrão do sistema) até você corrigir.",
    resolver: "Preencha o preço médio de cada posição na planilha e importe em Dados Mestres.",
    curta: "Preço médio vazio ou zero: a ABC usa R$ 0,01 (padrão do sistema)",
  },
  sem_movimento: {
    titulo: "Sem movimento no período",
    trava: "Consumo, ES, PP e EM. Na ABC a posição fica como D (sem movimentação).",
    resolver:
      "Se o item teve entrada ou saída no período, importe os movimentos dele. Se o período está errado, corrija as datas na planilha e importe em Dados Mestres.",
    curta: "Não há movimento desta posição dentro do período dos Dados Mestres",
  },
  sem_saldo_final: {
    titulo: "Sem saldo final",
    trava: "Saldo, valor do estoque, cobertura e a comparação com o PP e o EM.",
    resolver: "Preencha o saldo final na planilha e importe em Dados Mestres.",
    curta: "Falta o saldo final nos Dados Mestres",
  },
  sem_unidade: {
    titulo: "Sem unidade de medida",
    trava: "ES, PP e EM (o cálculo precisa saber como arredondar a quantidade).",
    resolver:
      "Preencha a unidade com UN ou PC e importe em Dados Mestres. Itens em KG, L ou M ainda ficam sem ES, PP e EM: essa regra está em definição.",
    curta: "Falta a unidade (UN ou PC) ou o múltiplo de embalagem",
  },
  sem_lead_time: {
    titulo: "Sem lead time",
    trava: "ES, PP e EM.",
    resolver: "Preencha o lead time em dias (de 1 a 365) e importe em Dados Mestres.",
    curta: "Falta o lead time (prazo de reposição)",
  },
  historico_curto: {
    titulo: "Período menor que o lead time",
    trava: "ES, PP e EM.",
    resolver:
      "Amplie o período (data inicial mais antiga, com os movimentos desse tempo) ou confira se o lead time está certo.",
    curta: "O período dos Dados Mestres tem menos dias que o lead time",
  },
  nivel_servico_zero: {
    titulo: "Nível de serviço 0%",
    trava: "ES, PP e EM: com 0% não há estoque de proteção a calcular.",
    resolver:
      "Não é erro. A matriz dá 0% para essas posições (por exemplo, itens sem saída no período). Se discordar, ajuste em Nível de serviço.",
    curta: "O nível de serviço desta posição é 0% (não é erro)",
  },
  data_inicial_assumida: {
    titulo: "Data inicial do saldo assumida",
    trava: "Nada. O período começa na data do movimento mais antigo importado.",
    resolver:
      "Não é erro. Se o período certo começa em outra data, preencha a data inicial do saldo na planilha e importe em Dados Mestres.",
    curta: "Sem data inicial do saldo: o período começa no movimento mais antigo (não é erro)",
  },
};

export const ABC_TRAVADA =
  "A classificação ABC está travada: outra posição com o mesmo período está sem preço ou sem movimento";

/** "trava também a ABC de 12 outras posições do mesmo período" (só sem preço / sem movimento). */
export function textoTravamAbc(n: number): string {
  return n === 1
    ? "Também trava a ABC de 1 outra posição do mesmo período"
    : `Também trava a ABC de ${n.toLocaleString("pt-BR")} outras posições do mesmo período`;
}
