/**
 * "Movimento dos últimos 12 meses": entradas para cima e saídas para baixo por mês; abaixo,
 * o saldo no fim de cada mês (negativo em vermelho) e a marca do mês parcial. Os meses vêm
 * consolidados da API (build_temporal months=12); números só para a geometria do gráfico.
 * Para leitor de tela: resumo na figura e a tabela atrás de um botão.
 */
import { useId, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { FichaMaterial } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { decimal, inteiro, TRACO } from "@/lib/formato";
import { abaixoDoEixo, alturaNoGrafico } from "@/lib/grafico";

import { textoDoMotivo } from "../analise-material/textos";

import { rotuloDoMes } from "./textos";
import { useAnimacaoGrafico } from "@/lib/movimento";

const COR = {
  entrada: "var(--verde-300)",
  saida: "var(--status-parado)",
  saldo: "var(--verde-800)",
  negativo: "var(--status-ruptura)",
  grade: "var(--borda)",
  eixo: "var(--tinta-600)",
} as const;

const comMenos = (texto: string) => texto.replace(/^-/, "−");

type PontoDoSaldo = { cx?: number; cy?: number; index?: number; payload?: { negativo: boolean } };

function PontoSaldo({ cx, cy, payload }: PontoDoSaldo) {
  if (cx === undefined || cy === undefined) return null;
  return (
    <circle
      cx={cx}
      cy={cy}
      r={4}
      fill={payload?.negativo ? COR.negativo : COR.saldo}
      stroke="var(--branco)"
      strokeWidth={2}
    />
  );
}

export function MovimentoMensal({ ficha }: { ficha: FichaMaterial }) {
  // Linha que se desenha e barras que sobem na entrada (desligado com "reduzir movimento").
  const animacao = useAnimacaoGrafico();
  const [tabelaAberta, setTabelaAberta] = useState(false);
  const idTabela = useId();
  const unidade = ficha.identity.unit ?? "";
  const meses = ficha.monthly.rows;

  if (ficha.monthly.status === "unavailable" || meses.length === 0) {
    return (
      <section
        aria-labelledby="titulo-meses"
        className="rounded-xl border border-borda bg-branco p-5"
      >
        <h2 id="titulo-meses" className="font-display text-titulo-s text-tinta-900">
          Movimento dos últimos 12 meses
        </h2>
        <p className="mt-2 text-corpo-m text-tinta-600">
          <span aria-hidden="true">○ </span>
          Sem meses para mostrar: {textoDoMotivo(ficha.monthly.reason)}.
        </p>
      </section>
    );
  }

  const pontos = meses.map((m) => ({
    mes: `${rotuloDoMes(m.period)}${m.partial_month ? "*" : ""}`,
    entrada: alturaNoGrafico(m.entries),
    saida: abaixoDoEixo(m.outputs),
    saldo: alturaNoGrafico(m.closing),
    negativo: m.closing?.startsWith("-") ?? false,
    textoEntrada: decimal(m.entries),
    textoSaida: decimal(m.outputs),
    textoSaldo: m.closing === null ? TRACO : comMenos(decimal(m.closing)),
  }));
  const parciais = meses.filter((m) => m.partial_month);
  const primeiro = meses[0]!;
  const ultimo = meses.at(-1)!;
  const resumo =
    `${meses.length === 1 ? "1 mês" : `${meses.length} meses`}, de ${rotuloDoMes(primeiro.period)} a ${rotuloDoMes(ultimo.period)}. ` +
    `Saldo no fim do último mês: ${pontos.at(-1)!.textoSaldo} ${unidade}. A tabela está no botão abaixo.`;

  return (
    <section
      aria-labelledby="titulo-meses"
      className="min-w-0 rounded-xl border border-borda bg-branco p-5"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <h2 id="titulo-meses" className="font-display text-titulo-s text-tinta-900">
            Movimento dos últimos 12 meses
          </h2>
          <p className="mt-1 text-corpo-s text-tinta-600">
            Entradas para cima, saídas para baixo, em {unidade} por mês
          </p>
        </div>
        <ul
          aria-label="Legenda"
          className="flex flex-wrap gap-x-4 gap-y-1 text-corpo-s text-tinta-900"
        >
          <li className="inline-flex items-center gap-2">
            <span aria-hidden="true" className="inline-block size-2.5 rounded-xs bg-verde-300" />
            Entradas
          </li>
          <li className="inline-flex items-center gap-2">
            <span
              aria-hidden="true"
              className="inline-block size-2.5 rounded-xs bg-status-parado"
            />
            Saídas
          </li>
        </ul>
      </div>

      <figure className="m-0 mt-4">
        <figcaption className="sr-only">{resumo}</figcaption>
        <div aria-hidden="true" className="h-48">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={pontos}
              stackOffset="sign"
              margin={{ top: 8, right: 12, bottom: 0, left: 0 }}
            >
              <CartesianGrid vertical={false} stroke={COR.grade} />
              <XAxis
                dataKey="mes"
                tickLine={false}
                axisLine={false}
                tick={{ fill: COR.eixo, fontSize: 12 }}
              />
              <YAxis
                width={40}
                tickLine={false}
                axisLine={false}
                allowDecimals={false}
                tick={{ fill: COR.eixo, fontSize: 12 }}
                tickFormatter={(marca: number) => inteiro(Math.abs(marca))}
              />
              <ReferenceLine y={0} stroke={COR.eixo} />
              <Tooltip
                isAnimationActive={false}
                content={({ active, payload }) => {
                  const p = active ? payload?.[0]?.payload : null;
                  if (!p) return null;
                  return (
                    <div className="rounded-sm bg-verde-950 px-3 py-2 text-corpo-s text-branco">
                      <p className="font-semibold text-ouro-300">{p.mes}</p>
                      <p>
                        Entrou {p.textoEntrada} · saiu {p.textoSaida} {unidade}
                      </p>
                    </div>
                  );
                }}
              />
              <Bar
                dataKey="entrada"
                stackId="fluxo"
                fill={COR.entrada}
                radius={[3, 3, 0, 0]}
                {...animacao}
              />
              <Bar
                dataKey="saida"
                stackId="fluxo"
                fill={COR.saida}
                radius={[0, 0, 3, 3]}
                {...animacao}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <h3 className="mt-4 text-corpo-m font-semibold text-tinta-900">Saldo no fim de cada mês</h3>
        <div aria-hidden="true" className="mt-2 h-32">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={pontos} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke={COR.grade} />
              <XAxis
                dataKey="mes"
                tickLine={false}
                axisLine={false}
                tick={{ fill: COR.eixo, fontSize: 12 }}
              />
              <YAxis
                width={40}
                tickLine={false}
                axisLine={false}
                allowDecimals={false}
                tick={{ fill: COR.eixo, fontSize: 12 }}
                tickFormatter={(marca: number) => inteiro(marca)}
              />
              <ReferenceLine y={0} stroke={COR.eixo} />
              <Line
                dataKey="saldo"
                stroke={COR.saldo}
                strokeWidth={2}
                {...animacao}
                dot={(props: PontoDoSaldo) => <PontoSaldo key={props.index} {...props} />}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </figure>

      {parciais.length > 0 && (
        <p className="mt-2 text-corpo-s text-tinta-600">
          * Mês parcial: o período dos Dados Mestres não cobre o mês inteiro (
          {parciais.map((m) => rotuloDoMes(m.period)).join(", ")}).
        </p>
      )}
      {ficha.monthly.warnings.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-corpo-s text-tinta-600">
          {ficha.monthly.warnings.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
      )}

      <Botao
        variant="secundario"
        className="mt-3"
        aria-expanded={tabelaAberta}
        aria-controls={idTabela}
        onClick={() => setTabelaAberta((v) => !v)}
      >
        {tabelaAberta ? "Esconder a tabela" : "Ver os meses em tabela"}
      </Botao>
      <div
        id={idTabela}
        hidden={!tabelaAberta}
        className="relative mt-3 overflow-x-auto motion-safe:animate-entrada"
      >
        <table className="w-full text-corpo-s tabular-nums">
          <caption className="sr-only">Movimento mensal</caption>
          <thead className="text-left text-tinta-600">
            <tr>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Mês
              </th>
              <th scope="col" className="py-2 pr-4 text-right font-semibold">
                Entradas
              </th>
              <th scope="col" className="py-2 pr-4 text-right font-semibold">
                Saídas
              </th>
              <th scope="col" className="py-2 text-right font-semibold">
                Saldo no fim
              </th>
            </tr>
          </thead>
          <tbody>
            {meses.map((m, i) => {
              const p = pontos[i]!;
              return (
                <tr key={m.period} className="border-t border-borda">
                  <th scope="row" className="py-2 pr-4 text-left font-medium">
                    {rotuloDoMes(m.period)}
                    {m.partial_month && <span className="text-tinta-600"> (parcial)</span>}
                  </th>
                  <td className="py-2 pr-4 text-right">{p.textoEntrada}</td>
                  <td className="py-2 pr-4 text-right">{p.textoSaida}</td>
                  <td
                    className={
                      p.negativo ? "py-2 text-right text-status-ruptura-texto" : "py-2 text-right"
                    }
                  >
                    {p.textoSaldo}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
