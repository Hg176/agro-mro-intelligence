/**
 * "Conheça a Trilha do seu Estoque" (print de 19/12 e HTML do Sander de 21/12/2026): o gráfico
 * desenha o exemplo fixo de setembro dele; contagens de métodos e cálculos também são do Sander.
 * Leis de UX: Proximidade (recursos agrupados), Von Restorff (o cartão dos 12 cálculos em
 * ouro), Prägnanz (gráfico só com a linha e os recebimentos).
 */
import { Calculator, ChartColumn, History, Package, SlidersHorizontal } from "lucide-react";

import { variantesBotao } from "@/componentes/Botao";
import { cn } from "@/lib/utils";

import { NumeroAoAparecer, Revelar, useAoAparecer } from "./Revelar";

const RECURSOS = [
  {
    icone: ChartColumn,
    titulo: "Curva ABC automática",
    texto: "Enxergue a importância dos materiais a partir do consumo e do custo.",
  },
  {
    icone: SlidersHorizontal,
    titulo: "Popularidade automática",
    texto: "Entenda a frequência de entradas e saídas com a classificação PQR.",
  },
  {
    icone: History,
    titulo: "Posição histórica reconstruída",
    texto: "Informe o estoque inicial ou final e use as movimentações para reconstruir a trilha.",
  },
] as const;

const METODOS = [
  { n: "5", texto: "Métodos de estoque de segurança", icone: Package },
  { n: "2", texto: "Métodos de ponto de pedido", icone: History },
  { n: "7", texto: "Métodos de estoque máximo", icone: ChartColumn },
  { n: "4", texto: "Métodos de cenários para decisão", icone: SlidersHorizontal },
] as const;

type Etiqueta = "experimental" | "em validação" | "informado";

const CALCULOS: { nome: string; etiqueta?: Etiqueta }[] = [
  { nome: "Consumo médio" },
  { nome: "Previsão de demanda", etiqueta: "experimental" },
  { nome: "Desvio padrão" },
  { nome: "Coeficiente de variação", etiqueta: "em validação" },
  { nome: "Consumo máximo diário" },
  { nome: "Consumo anualizado" },
  { nome: "Estoque médio" },
  { nome: "Giro" },
  { nome: "Cobertura" },
  { nome: "Desvio do lead time", etiqueta: "informado" },
  { nome: "Nível de serviço efetivo", etiqueta: "em validação" },
  { nome: "Contagem de transações" },
];

/**
 * Exemplo do Sander (HTML de 21/12/2026): setembro, abertura de 40 un, um SKU + Local.
 * Valores fixos de apresentação: o front só desenha, não calcula saldo.
 */
const DIAS = [
  { dia: "01/09", entrada: 0, saida: 0, saldo: 40 },
  { dia: "02/09", entrada: 0, saida: 0, saldo: 40 },
  { dia: "03/09", entrada: 0, saida: 2, saldo: 38 },
  { dia: "04/09", entrada: 0, saida: 0, saldo: 38 },
  { dia: "05/09", entrada: 0, saida: 4, saldo: 34 },
  { dia: "06/09", entrada: 0, saida: 0, saldo: 34 },
  { dia: "07/09", entrada: 0, saida: 0, saldo: 34 },
  { dia: "08/09", entrada: 0, saida: 5, saldo: 29 },
  { dia: "09/09", entrada: 0, saida: 0, saldo: 29 },
  { dia: "10/09", entrada: 0, saida: 3, saldo: 26 },
  { dia: "11/09", entrada: 0, saida: 0, saldo: 26 },
  { dia: "12/09", entrada: 20, saida: 0, saldo: 46 },
  { dia: "13/09", entrada: 0, saida: 0, saldo: 46 },
  { dia: "14/09", entrada: 0, saida: 0, saldo: 46 },
  { dia: "15/09", entrada: 0, saida: 6, saldo: 40 },
  { dia: "16/09", entrada: 0, saida: 0, saldo: 40 },
  { dia: "17/09", entrada: 0, saida: 0, saldo: 40 },
  { dia: "18/09", entrada: 0, saida: 7, saldo: 33 },
  { dia: "19/09", entrada: 0, saida: 0, saldo: 33 },
  { dia: "20/09", entrada: 0, saida: 3, saldo: 30 },
  { dia: "21/09", entrada: 0, saida: 0, saldo: 30 },
  { dia: "22/09", entrada: 0, saida: 0, saldo: 30 },
  { dia: "23/09", entrada: 0, saida: 6, saldo: 24 },
  { dia: "24/09", entrada: 0, saida: 0, saldo: 24 },
  { dia: "25/09", entrada: 0, saida: 0, saldo: 24 },
  { dia: "26/09", entrada: 0, saida: 8, saldo: 16 },
  { dia: "27/09", entrada: 0, saida: 0, saldo: 16 },
  { dia: "28/09", entrada: 0, saida: 4, saldo: 12 },
  { dia: "29/09", entrada: 20, saida: 0, saldo: 32 },
  { dia: "30/09", entrada: 0, saida: 2, saldo: 30 },
] as const;

/** Posição de desenho (viewBox 400×260): x pelo dia, y pelo saldo. */
const LARGURA_DIA = 400 / DIAS.length;
const yDo = (saldo: number) => 226 - saldo * 3.6;
const DEGRAUS = DIAS.reduce(
  (d, ponto, i) => `${d} H${(i * LARGURA_DIA).toFixed(1)} V${yDo(ponto.saldo).toFixed(1)}`,
  `M0 ${yDo(DIAS[0].saldo)}`,
).concat(" H400");
const AREA = `${DEGRAUS} V226 H0 Z`;
const RECEBIMENTOS = DIAS.flatMap((p, i) =>
  p.entrada > 0 ? [{ x: i * LARGURA_DIA, y: yDo(p.saldo), dia: p.dia }] : [],
);

function GraficoTrilha() {
  const { ref, visivel } = useAoAparecer<SVGSVGElement>();
  const suave = "transition-all ease-out motion-reduce:transition-none";
  return (
    <figure className="relative m-0 overflow-hidden">
      <svg
        ref={ref}
        viewBox="0 0 400 260"
        role="img"
        aria-label="Exemplo de trilha em setembro: o saldo começa em 40 un, desce com as saídas e sobe nos recebimentos de 12/09 e 29/09"
        className="h-auto w-full overflow-visible"
      >
        {[46, 106, 166, 226].map((y) => (
          <line key={y} x1="0" x2="400" y1={y} y2={y} className="stroke-verde-100/10" />
        ))}
        <path
          d={AREA}
          className={cn(
            "fill-verde-100/15 duration-1000",
            suave,
            visivel ? "opacity-100" : "opacity-0",
          )}
        />
        <path
          d={DEGRAUS}
          fill="none"
          strokeWidth="2"
          pathLength={1}
          strokeDasharray="1"
          strokeDashoffset={visivel ? 0 : 1}
          className={cn("stroke-ouro-300 duration-[1600ms]", suave)}
        />
        {RECEBIMENTOS.map((r, i) => (
          <g
            key={r.dia}
            style={{ transitionDelay: `${900 + i * 400}ms` }}
            className={cn("duration-500", suave, visivel ? "opacity-100" : "opacity-0")}
          >
            <line
              x1={r.x}
              x2={r.x}
              y1={r.y - 30}
              y2={r.y}
              strokeDasharray="2 3"
              className="stroke-ouro-300/60"
            />
            <circle cx={r.x} cy={r.y} r="4" className="fill-ouro-300" />
            <circle
              cx={r.x}
              cy={r.y}
              r="9"
              className="fill-ouro-300/20 motion-safe:animate-pulso-lento"
            />
            <text
              x={r.x}
              y={r.y - 36}
              textAnchor={i === RECEBIMENTOS.length - 1 ? "end" : "middle"}
              className="fill-ouro-300 text-[9px]"
            >
              Recebimento · {r.dia}
            </text>
          </g>
        ))}
        <text x="0" y="250" className="fill-verde-100 text-[9px]">
          01/09 · abertura de 40 un
        </text>
        <text x="400" y="250" textAnchor="end" className="fill-verde-100 text-[9px]">
          30/09
        </text>
      </svg>
      <table className="sr-only">
        <caption>Setembro · abertura de 40 un · um SKU + Local</caption>
        <thead>
          <tr>
            <th scope="col">Dia</th>
            <th scope="col">Entradas</th>
            <th scope="col">Saídas</th>
            <th scope="col">Saldo (un)</th>
          </tr>
        </thead>
        <tbody>
          {DIAS.map((d) => (
            <tr key={d.dia}>
              <th scope="row">{d.dia}</th>
              <td>{d.entrada}</td>
              <td>{d.saida}</td>
              <td>{d.saldo}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <figcaption className="mt-2 text-xs text-verde-100">
        Setembro · abertura de 40 un · um SKU + Local · exemplo ilustrativo
      </figcaption>
    </figure>
  );
}

export function SecaoTrilha() {
  return (
    <section id="trilha-estoque" aria-labelledby="trilha-t" className="scroll-mt-20 bg-creme-100">
      <div className="mx-auto max-w-[1280px] px-6 py-20 lg:px-20">
        <div className="grid gap-10 lg:grid-cols-2 lg:gap-12">
          <div className="flex min-w-0 flex-col gap-6">
            <div>
              <p className="m-0 text-rotulo text-ouro-700">SEU HISTÓRICO TEM MUITO A REVELAR</p>
              <h2
                id="trilha-t"
                className="m-0 mt-3 font-display text-[28px] leading-9 font-bold tracking-[-0.02em] sm:text-titulo-pagina"
              >
                Conheça a Trilha do seu Estoque
              </h2>
              <p className="m-0 mt-3 text-corpo-m text-tinta-600">
                Explore o histórico de cada item, compare métodos e descubra novas formas de
                planejar a reposição.
              </p>
            </div>
            <div className="flex flex-1 flex-col gap-4 rounded-xl bg-verde-900 p-6 text-branco">
              <span className="self-start rounded-pill border border-ouro-300/30 px-3 py-1.5 text-rotulo text-ouro-300">
                A TRILHA DO SEU ESTOQUE
              </span>
              <div>
                <p className="m-0 font-display text-titulo-m">Cada movimento conta uma história.</p>
                <p className="m-0 mt-2 text-corpo-s text-verde-100">
                  Entradas, saídas e a posição do estoque ao longo do tempo.
                </p>
              </div>
              <div className="mt-auto">
                <GraficoTrilha />
              </div>
            </div>
          </div>

          <div className="flex min-w-0 flex-col gap-6">
            <ul className="m-0 grid list-none gap-3 p-0 sm:grid-cols-3">
              {RECURSOS.map(({ icone: Icone, titulo, texto }, i) => (
                <li key={titulo}>
                  <Revelar
                    atraso={i * 120}
                    className="h-full rounded-xl border border-verde-100 bg-verde-50 p-4"
                  >
                    <span className="grid size-8 place-items-center rounded-sm bg-verde-100">
                      <Icone aria-hidden="true" className="size-4 text-verde-700" />
                    </span>
                    <h3 className="m-0 mt-3 text-[14px] leading-5 font-semibold">{titulo}</h3>
                    <p className="m-0 mt-1 text-xs leading-[18px] text-tinta-600">{texto}</p>
                  </Revelar>
                </li>
              ))}
            </ul>

            <div>
              <p className="m-0 text-rotulo text-ouro-700">MAIS CAMINHOS PARA A SUA ANÁLISE</p>
              <ul className="m-0 mt-3 grid list-none gap-3 p-0 sm:grid-cols-2">
                {METODOS.map(({ n, texto, icone: Icone }) => (
                  <li
                    key={texto}
                    className="flex items-center gap-4 rounded-xl border border-borda bg-branco px-4 py-4 transition-[translate,border-color] duration-200 hover:-translate-y-0.5 hover:border-verde-100 motion-reduce:transition-none motion-reduce:hover:translate-y-0"
                  >
                    <span className="font-display text-numero-l text-verde-900 tabular-nums">
                      <NumeroAoAparecer texto={n} />
                    </span>
                    <span className="flex-1 text-[14px] leading-5 font-semibold">{texto}</span>
                    <Icone aria-hidden="true" className="size-4 self-start text-tinta-500" />
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-ouro-100 bg-ouro-100 px-4 py-4">
              <div className="flex items-center gap-4">
                <span className="font-display text-numero-l text-ouro-700 tabular-nums">
                  <NumeroAoAparecer texto="12" />
                </span>
                <span className="flex-1">
                  <span className="block text-[15px] font-semibold">Cálculos matemáticos</span>
                  <span className="block text-corpo-s text-tinta-600">
                    Portfólio de cálculos e medidas
                  </span>
                </span>
                <span className="grid size-8 place-items-center rounded-sm bg-branco/60">
                  <Calculator aria-hidden="true" className="size-4 text-ouro-700" />
                </span>
              </div>
            </div>

            <ul className="m-0 grid list-none gap-x-6 gap-y-2 p-0 text-corpo-s text-tinta-600 sm:grid-cols-2">
              {CALCULOS.map((c) => (
                <li key={c.nome} className="flex items-center gap-2">
                  <span aria-hidden="true" className="size-1 flex-none rounded-full bg-tinta-500" />
                  <span>{c.nome}</span>
                  {c.etiqueta && (
                    <span className="rounded-[4px] bg-ouro-100 px-1.5 text-[10px] leading-4 text-ouro-700">
                      {c.etiqueta}
                    </span>
                  )}
                </li>
              ))}
            </ul>
            <p className="m-0 text-xs leading-[18px] text-tinta-600">
              Disponibilidade conforme dados e método. O portfólio inclui itens em validação. Dos 7
              máximos, 3 participam da seleção e 4 são apenas comparativos.
            </p>
          </div>
        </div>

        <div className="mt-10 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-borda bg-verde-50 px-6 py-5">
          <div>
            <p className="m-0 text-rotulo text-tinta-900">E MUITO MAIS!</p>
            <p className="m-0 mt-1 text-corpo-s text-tinta-600">
              Explore o que os seus dados podem revelar.
            </p>
          </div>
          <a href="#recursos" className={cn(variantesBotao({ variant: "default" }))}>
            Conhecer mais recursos
          </a>
        </div>
      </div>
    </section>
  );
}
