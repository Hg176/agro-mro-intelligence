/**
 * Textos da Visão geral (VisaoGeral.dc.html). A frase de conclusão é escolhida pelo código
 * que a API manda (conclusao.tipo); os números vêm prontos em conclusao.valores.
 */
import type { CodigoSinal, ConclusaoVisaoGeral, EtapaImplantacao } from "@/api/tipos";
import { Destaque, type ModelosDeFrase } from "@/componentes/FaixaConclusao";
import { inteiro, moedaCompacta, percentual } from "@/lib/formato";

type ValoresParadoAbaixo = ConclusaoVisaoGeral["valores"];

/** Trecho do item parado; null quando a API não tem o valor (regra pendente, por exemplo). */
function trechoParado(v: ValoresParadoAbaixo) {
  if (v.valor_parado === null || v.itens_parados === null) return null;
  return (
    <>
      <Destaque>{moedaCompacta(v.valor_parado)}</Destaque>
      {v.percentual_valor_parado !== null && (
        <> ({percentual(v.percentual_valor_parado)} do estoque)</>
      )}{" "}
      estão em {inteiro(v.itens_parados)} itens sem saída há mais de 180 dias.
    </>
  );
}

/** Trecho do abaixo do PP; null quando a API não tem o número. */
function trechoAbaixo(v: ValoresParadoAbaixo, comE: boolean) {
  const n = v.posicoes_abaixo_pp;
  if (n === null) return null;
  if (n === 0)
    return <>{comE ? "E nenhuma" : "Nenhuma"} posição está abaixo do ponto de pedido agora.</>;
  const a = v.abaixo_pp_classe_a;
  return (
    <>
      {comE ? "E " : ""}
      {inteiro(n)} {n === 1 ? "posição está" : "posições estão"} abaixo do ponto de pedido
      {a !== null && a > 0 ? (
        <>
          ,{" "}
          <Destaque>
            {inteiro(a)} {a === 1 ? "delas é" : "delas"} classe A
          </Destaque>
          : comece por {a === 1 ? "ela" : "elas"}.
        </>
      ) : (
        "."
      )}
    </>
  );
}

/**
 * Frases da Visão geral. Valor indisponível nunca vira "—" no meio da frase: a frase usa só o
 * que a API mandou; sem nada disponível, não há frase e a faixa não aparece.
 */
export const FRASES_VISAO_GERAL: ModelosDeFrase<ConclusaoVisaoGeral> = {
  parado_e_abaixo_pp: (v) => {
    const parado = trechoParado(v);
    const abaixo = trechoAbaixo(v, parado !== null);
    if (parado === null && abaixo === null) return null;
    return (
      <>
        {parado}
        {parado !== null && abaixo !== null && " "}
        {abaixo}
      </>
    );
  },
};

export const NOME_ETAPA: Record<EtapaImplantacao["id"], string> = {
  dados_mestres: "Dados mestres",
  movimentos: "Movimentos",
  precos: "Preços",
  nivel_servico: "Nível de serviço",
  pedidos_em_aberto: "Pedidos em aberto",
};

/** Link da etapa pendente (o texto do design existe só para "Pedidos em aberto"). */
export const LINK_ETAPA: Record<EtapaImplantacao["id"], { texto: string; para: string }> = {
  dados_mestres: { texto: "Importar dados mestres →", para: "/app/importar" },
  movimentos: { texto: "Importar movimentos →", para: "/app/importar" },
  precos: { texto: "Importar preços →", para: "/app/importar" },
  nivel_servico: { texto: "Revisar nível de serviço →", para: "/app/nivel-servico" },
  pedidos_em_aberto: { texto: "Importar pedidos em aberto →", para: "/app/importar" },
};

export type TomSinal = "ruptura" | "alerta" | "parado" | "neutro";

export const SINAIS: Record<CodigoSinal, { texto: string; icone: string; tom: TomSinal }> = {
  saldo_negativo: { texto: "Saldo negativo", icone: "●", tom: "ruptura" },
  reposicao_indicada: { texto: "Reposição indicada", icone: "▲", tom: "alerta" },
  acima_maximo: { texto: "Acima do estoque máximo", icone: "▲", tom: "alerta" },
  sem_giro: { texto: "Item sem giro", icone: "■", tom: "parado" },
  historico_insuficiente: { texto: "Histórico insuficiente", icone: "○", tom: "neutro" },
  preco_ausente: { texto: "Preço ausente", icone: "○", tom: "neutro" },
  parametro_cliente: { texto: "Parâmetro definido por você", icone: "○", tom: "neutro" },
};
