/**
 * Passo 4 · Concluído (pico-fim, ImportarDados.dc.html): o resumo grande vem pronto da API
 * (GET /api/v1/importacao/cargas/{id}, campo resumo).
 */
import { Check } from "lucide-react";
import { Link } from "react-router";

import type { DatasetImportacao, ResumoCarga } from "@/api/tipos";
import { Botao, variantesBotao } from "@/componentes/Botao";
import { inteiro, moedaCompacta } from "@/lib/formato";

import { TEXTOS_CARGA } from "./textos";

type Props = {
  dataset: DatasetImportacao;
  resumo: ResumoCarga;
  /** Só nos Dados mestres: o próximo passo é importar os movimentos. */
  aoImportarMovimentos: (() => void) | null;
};

const plural = (n: number, um: string, varios: string) => `${inteiro(n)} ${n === 1 ? um : varios}`;

/** Pedidos em aberto: quantos, de quantas posições, o valor e os atrasados (tudo pronto da API). */
function ConcluidoPedidos({ resumo }: { resumo: ResumoCarga }) {
  const pedidos = resumo.pedidos ?? 0;
  const atrasados = resumo.pedidos_atrasados ?? 0;
  return (
    <div className="mt-8 flex flex-col items-center gap-3 pt-4 pb-2 text-center motion-safe:animate-aparecer">
      <span className="grid size-16 place-items-center rounded-full bg-verde-100">
        <Check aria-hidden="true" className="size-[30px] text-verde-700" strokeWidth={2.5} />
      </span>
      <p className="mt-2 text-rotulo uppercase text-ouro-700">{TEXTOS_CARGA.pipeline.concluido}</p>
      <h3 className="m-0 font-display text-[44px] leading-[52px] font-extrabold tracking-[-0.03em] tabular-nums">
        {plural(pedidos, "pedido", "pedidos")} em {plural(resumo.posicoes, "posição", "posições")}
      </h3>
      <div className="mt-3 grid w-full max-w-[760px] grid-cols-3 gap-3 text-left tabular-nums">
        <div className="rounded-[14px] bg-creme-100 px-[18px] py-4">
          <div className="font-display text-[26px] leading-8 font-bold">
            {moedaCompacta(resumo.valor_pedidos ?? null)}
          </div>
          <div className="text-corpo-s text-tinta-600">
            em pedidos
            {resumo.pedidos_sem_valor
              ? ` (${plural(resumo.pedidos_sem_valor, "sem valor", "sem valor")})`
              : ""}
          </div>
        </div>
        <div className="rounded-[14px] bg-creme-100 px-[18px] py-4">
          <div className="font-display text-[26px] leading-8 font-bold">
            {plural(resumo.locais, "local", "locais")}
          </div>
          <div className="text-corpo-s text-tinta-600">{resumo.nomes_locais.join(", ")}</div>
        </div>
        <div
          className={
            atrasados
              ? "rounded-[14px] bg-status-alerta-bg px-[18px] py-4"
              : "rounded-[14px] bg-creme-100 px-[18px] py-4"
          }
        >
          <div
            className={
              atrasados
                ? "font-display text-[26px] leading-8 font-bold text-status-alerta"
                : "font-display text-[26px] leading-8 font-bold"
            }
          >
            {plural(atrasados, "atrasado", "atrasados")}
          </div>
          <div
            className={
              atrasados ? "text-corpo-s text-status-alerta-texto" : "text-corpo-s text-tinta-600"
            }
          >
            entrega prevista já passou
          </div>
        </div>
      </div>
      {resumo.ignoradas_sem_md ? (
        <p role="note" className="mt-3 max-w-[560px] text-corpo-m text-tinta-600">
          {plural(resumo.ignoradas_sem_md, "linha de item", "linhas de itens")} que não{" "}
          {resumo.ignoradas_sem_md === 1 ? "está" : "estão"} nos dados mestres{" "}
          {resumo.ignoradas_sem_md === 1 ? "foi ignorada" : "foram ignoradas"}. Importe esses itens
          no MD e envie os pedidos de novo.
        </p>
      ) : null}
      <p className="mt-3 max-w-[560px] text-corpo-m text-tinta-600">
        Os pedidos aparecem como aviso na ficha de cada material. Eles não entram no saldo nem no
        cálculo.
      </p>
      <div className="mt-2 flex flex-wrap justify-center gap-3">
        <Link to="/app/visao-geral" className={variantesBotao({ size: "grande" })}>
          Ver minha Visão geral
        </Link>
      </div>
    </div>
  );
}

export function PassoConcluido({ dataset, resumo, aoImportarMovimentos }: Props) {
  if (dataset === "pipeline") return <ConcluidoPedidos resumo={resumo} />;
  return (
    <div className="mt-8 flex flex-col items-center gap-3 pt-4 pb-2 text-center motion-safe:animate-aparecer">
      <span className="grid size-16 place-items-center rounded-full bg-verde-100">
        <Check aria-hidden="true" className="size-[30px] text-verde-700" strokeWidth={2.5} />
      </span>
      <p className="mt-2 text-rotulo uppercase text-ouro-700">{TEXTOS_CARGA[dataset].concluido}</p>
      <h3 className="m-0 font-display text-[44px] leading-[52px] font-extrabold tracking-[-0.03em] tabular-nums">
        {plural(resumo.posicoes, "posição", "posições")} em{" "}
        {plural(resumo.locais, "local", "locais")}
      </h3>
      <div className="mt-3 grid w-full max-w-[760px] grid-cols-3 gap-3 text-left tabular-nums">
        <div className="rounded-[14px] bg-creme-100 px-[18px] py-4">
          <div className="font-display text-[26px] leading-8 font-bold">
            {moedaCompacta(resumo.valor_estoque)}
          </div>
          <div className="text-corpo-s text-tinta-600">em estoque, com preço</div>
        </div>
        <div className="rounded-[14px] bg-creme-100 px-[18px] py-4">
          <div className="font-display text-[26px] leading-8 font-bold">
            {plural(resumo.locais, "local", "locais")}
          </div>
          <div className="text-corpo-s text-tinta-600">{resumo.nomes_locais.join(", ")}</div>
        </div>
        <div className="rounded-[14px] bg-status-alerta-bg px-[18px] py-4">
          <div className="font-display text-[26px] leading-8 font-bold text-status-alerta">
            {inteiro(resumo.sem_preco)} sem preço
          </div>
          <div className="text-corpo-s text-status-alerta-texto">
            ficam como NC até você informar
          </div>
        </div>
      </div>
      {resumo.ignoradas_demonstracao ? (
        <p role="note" className="mt-3 max-w-[560px] text-corpo-m text-tinta-600">
          {plural(resumo.ignoradas_demonstracao, "linha de item", "linhas de itens")} fora da sua
          demonstração {resumo.ignoradas_demonstracao === 1 ? "foi ignorada" : "foram ignoradas"}. A
          demonstração calcula só os itens do seu MD.
        </p>
      ) : null}
      {aoImportarMovimentos ? (
        <p className="mt-3 max-w-[560px] text-corpo-m text-tinta-600">
          Próximo passo: importe os <b className="font-semibold">movimentos</b> para descobrir o que
          está abaixo do ponto de pedido.
        </p>
      ) : (
        <p className="mt-3 max-w-[560px] text-corpo-m text-tinta-600">
          A Visão geral está sendo recalculada com os dados novos. Pode levar alguns segundos.
        </p>
      )}
      <div className="mt-2 flex flex-wrap justify-center gap-3">
        <Link
          to="/app/visao-geral"
          className={variantesBotao({
            variant: aoImportarMovimentos ? "secundario" : "default",
            size: "grande",
          })}
        >
          Ver minha Visão geral
        </Link>
        {aoImportarMovimentos && (
          <Botao size="grande" onClick={aoImportarMovimentos}>
            Importar movimentos
          </Botao>
        )}
      </div>
    </div>
  );
}
