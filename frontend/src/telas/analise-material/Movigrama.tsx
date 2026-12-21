/**
 * Movigrama (Trilha do estoque, I05): saldo diário em degrau, ponto do saldo oficial e as
 * linhas ES, PP e EM do perfil escolhido; abaixo, entradas para cima e saídas para baixo no
 * mesmo eixo de datas. Números só para a geometria (lib/grafico); todo texto vem do Decimal
 * formatado. O gráfico é decorativo para leitor de tela: a figura tem um resumo e a tabela
 * dos fechamentos fica atrás de um botão.
 */
import { useId, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { AnaliseMaterial, DataIso, PerfilAnalise } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { data, decimal, inteiro, TRACO } from "@/lib/formato";
import { abaixoDoEixo, alturaNoGrafico } from "@/lib/grafico";

import { SeloSituacao } from "./SeloSituacao";
import { NOTA_LINHAS } from "./textos";
import { useAnimacaoGrafico } from "@/lib/movimento";

const COR = {
  saldo: "var(--verde-800)",
  es: "var(--ouro-500)",
  pp: "var(--status-alerta)",
  em: "var(--verde-500)",
  entrada: "var(--verde-300)",
  saida: "var(--status-parado)",
  grade: "var(--borda)",
  eixo: "var(--tinta-600)",
} as const;

/** "2026-09-30" → "30/09" (só texto). */
function diaMes(valor: DataIso): string {
  return data(valor).slice(0, 5);
}

type Props = {
  analise: AnaliseMaterial;
  perfil: PerfilAnalise;
};

export function Movigrama({ analise, perfil }: Props) {
  // Linha que se desenha e barras que sobem na entrada (desligado com "reduzir movimento").
  const animacao = useAnimacaoGrafico();
  const [tabelaAberta, setTabelaAberta] = useState(false);
  const idTabela = useId();
  const unidade = analise.identity.unit ?? "";
  const dias = analise.trail.daily;
  const ultimo = dias.at(-1) ?? null;

  const pontos = dias.map((d) => ({
    dia: diaMes(d.date),
    saldo: alturaNoGrafico(d.closing),
    oficial: alturaNoGrafico(d.official),
    entrada: alturaNoGrafico(d.entries),
    saida: abaixoDoEixo(d.outputs),
    textoSaldo: decimal(d.closing),
    textoEntrada: decimal(d.entries),
    textoSaida: decimal(d.outputs),
    textoOficial: d.official === null ? null : decimal(d.official),
  }));

  const linhas = [
    { sigla: "ES", campo: perfil.safety_stock, cor: COR.es, traco: "6 4" },
    { sigla: "PP", campo: perfil.reorder_point, cor: COR.pp, traco: "8 4" },
    { sigla: "EM", campo: perfil.maximum_stock, cor: COR.em, traco: "2 4" },
  ];

  const resumo =
    `Saldo diário de ${data(analise.trail.visual_period.start)} a ${data(analise.trail.visual_period.end)}` +
    `, terminando em ${decimal(ultimo?.closing ?? null)} ${unidade}. ` +
    linhas.map((l) => `${l.sigla} ${decimal(l.campo.value)}`).join(", ") +
    ` ${unidade}. A tabela dos fechamentos está no botão abaixo do gráfico.`;

  return (
    <section
      aria-labelledby="titulo-movigrama"
      className="rounded-xl border border-borda bg-branco p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="titulo-movigrama" className="font-display text-titulo-s text-tinta-900">
            Movigrama: como o saldo andou diante dos limites
          </h2>
          <p className="mt-1 text-corpo-s text-tinta-600">
            Um fechamento por dia, {data(analise.trail.visual_period.start)} a{" "}
            {data(analise.trail.visual_period.end)} · perfil {perfil.name}
          </p>
        </div>
        <SeloSituacao situacao={perfil.situation} />
      </div>

      <ul
        className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-corpo-s text-tinta-900"
        aria-label="Legenda"
      >
        <li className="inline-flex items-center gap-2">
          <span aria-hidden="true" className="inline-block h-0.5 w-5 bg-verde-800" />
          Saldo do dia
        </li>
        {ultimo?.official !== null && ultimo !== null && (
          <li className="inline-flex items-center gap-2">
            <span aria-hidden="true" className="inline-block size-2.5 rounded-full bg-tinta-900" />
            Saldo oficial MD em {data(ultimo.date)}: {decimal(ultimo.official)} {unidade}
          </li>
        )}
        {linhas.map((l) => (
          <li key={l.sigla} className="inline-flex items-center gap-2">
            <span
              aria-hidden="true"
              className={
                l.sigla === "ES"
                  ? "inline-block w-5 border-t-2 border-dashed border-ouro-500"
                  : l.sigla === "PP"
                    ? "inline-block w-5 border-t-2 border-dashed border-status-alerta"
                    : "inline-block w-5 border-t-2 border-dotted border-verde-500"
              }
            />
            {l.sigla} {l.campo.value === null ? TRACO : `${decimal(l.campo.value)} ${unidade}`}
          </li>
        ))}
        <li className="inline-flex items-center gap-2">
          <span aria-hidden="true" className="inline-block size-2.5 rounded-xs bg-verde-300" />
          Entradas
        </li>
        <li className="inline-flex items-center gap-2">
          <span aria-hidden="true" className="inline-block size-2.5 rounded-xs bg-status-parado" />
          Saídas
        </li>
      </ul>

      <figure className="m-0 mt-4">
        <figcaption className="sr-only">{resumo}</figcaption>
        <div aria-hidden="true" className="h-60 sm:h-72">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={pontos} margin={{ top: 8, right: 48, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke={COR.grade} />
              <XAxis
                dataKey="dia"
                tickLine={false}
                axisLine={false}
                minTickGap={24}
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
              <ReferenceLine y={0} stroke={COR.eixo} strokeWidth={1} />
              {linhas.map((l) => {
                const y = alturaNoGrafico(l.campo.value);
                return y === null ? null : (
                  <ReferenceLine
                    key={l.sigla}
                    y={y}
                    stroke={l.cor}
                    strokeWidth={2}
                    strokeDasharray={l.traco}
                    ifOverflow="extendDomain"
                    label={{
                      value: `${l.sigla} ${decimal(l.campo.value)}`,
                      position: "right",
                      fill: COR.eixo,
                      fontSize: 12,
                    }}
                  />
                );
              })}
              <Tooltip
                isAnimationActive={false}
                content={({ active, payload }) => {
                  const p = active ? payload?.[0]?.payload : null;
                  if (!p) return null;
                  return (
                    <div className="rounded-sm bg-verde-950 px-3 py-2 text-corpo-s text-branco">
                      <p className="font-semibold text-ouro-300">Dia {p.dia}</p>
                      <p>
                        Saldo {p.textoSaldo} {unidade}
                      </p>
                      <p>
                        Entrou {p.textoEntrada} · saiu {p.textoSaida}
                      </p>
                      {p.textoOficial !== null && (
                        <p>
                          Oficial MD {p.textoOficial} {unidade}
                        </p>
                      )}
                    </div>
                  );
                }}
              />
              <Line
                type="stepAfter"
                dataKey="saldo"
                stroke={COR.saldo}
                strokeWidth={2.5}
                dot={false}
                {...animacao}
              />
              <Line
                dataKey="oficial"
                stroke="none"
                dot={{ r: 5, fill: "var(--tinta-900)", stroke: "var(--branco)", strokeWidth: 2 }}
                {...animacao}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
        <div aria-hidden="true" className="mt-2 h-28">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={pontos}
              stackOffset="sign"
              margin={{ top: 4, right: 48, bottom: 0, left: 0 }}
            >
              <XAxis dataKey="dia" hide />
              {/* Mesma largura do eixo Y de cima: as barras ficam alinhadas às datas do saldo. */}
              <YAxis width={40} tick={false} tickLine={false} axisLine={false} />
              <ReferenceLine y={0} stroke={COR.eixo} />
              <Bar dataKey="entrada" stackId="fluxo" fill={COR.entrada} {...animacao} />
              <Bar dataKey="saida" stackId="fluxo" fill={COR.saida} {...animacao} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </figure>

      <p className="mt-3 text-corpo-s text-tinta-600">{NOTA_LINHAS}</p>
      {analise.trail.warnings.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-corpo-s text-tinta-600">
          {analise.trail.warnings.map((a) => (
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
        {tabelaAberta ? "Esconder a tabela" : "Ver os fechamentos diários em tabela"}
      </Botao>
      <div
        id={idTabela}
        hidden={!tabelaAberta}
        className="mt-3 max-h-96 overflow-auto motion-safe:animate-entrada"
      >
        <table className="w-full text-corpo-s tabular-nums">
          <caption className="sr-only">Fechamentos diários</caption>
          <thead className="sticky top-0 bg-branco text-left text-tinta-600">
            <tr>
              <th scope="col" className="py-2 pr-3">
                Dia
              </th>
              <th scope="col" className="py-2 pr-3 text-right">
                Entrada
              </th>
              <th scope="col" className="py-2 pr-3 text-right">
                Saída
              </th>
              <th scope="col" className="py-2 pr-3 text-right">
                Saldo
              </th>
              <th scope="col" className="py-2">
                Oficial
              </th>
            </tr>
          </thead>
          <tbody>
            {dias.map((d) => (
              <tr key={d.date} className="border-t border-borda">
                <th scope="row" className="py-1.5 pr-3 text-left font-normal">
                  {data(d.date)}
                </th>
                <td className="py-1.5 pr-3 text-right">{decimal(d.entries)}</td>
                <td className="py-1.5 pr-3 text-right">{decimal(d.outputs)}</td>
                <td className="py-1.5 pr-3 text-right">{decimal(d.closing)}</td>
                <td className="py-1.5">
                  {d.official === null ? TRACO : `${decimal(d.official)} ${unidade}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
