/**
 * "Conheça a Trilha do seu Estoque" (print do Sander, 19/12/2026): o gráfico de degraus é um
 * desenho fixo (sem dados), as contagens de métodos e a lista de cálculos são do Sander.
 * Leis de UX: Proximidade (recursos agrupados), Von Restorff (o cartão dos 12 cálculos em
 * ouro), Prägnanz (gráfico só com a linha e os recebimentos).
 */
import { Calculator, ChartColumn, History, Package, SlidersHorizontal } from "lucide-react";

import { variantesBotao } from "@/componentes/Botao";
import { cn } from "@/lib/utils";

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

/** Degraus da posição do estoque (viewBox 400×260): só desenho, sem dado de ninguém. */
const DEGRAUS =
  "M0 100 H40 V108 H80 V116 H120 V128 H160 V140 H200 V60 H240 V74 H290 V100 H330 V136 H360 V150 H390 V112 H400";
const AREA = `${DEGRAUS} V236 H0 Z`;

function GraficoTrilha() {
  return (
    <svg
      viewBox="0 0 400 260"
      role="img"
      aria-label="Exemplo de trilha: a posição do estoque desce com as saídas e sobe a cada recebimento"
      className="h-auto w-full"
    >
      {[60, 118, 176, 236].map((y) => (
        <line key={y} x1="0" x2="400" y1={y} y2={y} className="stroke-verde-100/10" />
      ))}
      <path d={AREA} className="fill-verde-100/15" />
      <path d={DEGRAUS} fill="none" strokeWidth="2" className="stroke-ouro-300" />
      <line
        x1="200"
        x2="200"
        y1="26"
        y2="60"
        strokeDasharray="2 3"
        className="stroke-ouro-300/60"
      />
      <circle cx="200" cy="60" r="4" className="fill-ouro-300" />
      <text x="200" y="20" textAnchor="middle" className="fill-ouro-300 text-[9px]">
        Recebimento
      </text>
      <line
        x1="390"
        x2="390"
        y1="78"
        y2="112"
        strokeDasharray="2 3"
        className="stroke-ouro-300/60"
      />
      <circle cx="390" cy="112" r="4" className="fill-ouro-300" />
      <text x="390" y="72" textAnchor="end" className="fill-ouro-300 text-[9px]">
        Recebimento
      </text>
      <text x="0" y="256" className="fill-verde-100 text-[9px]">
        Início do período
      </text>
      <text x="400" y="256" textAnchor="end" className="fill-verde-100 text-[9px]">
        Fim do período
      </text>
    </svg>
  );
}

export function SecaoTrilha() {
  return (
    <section aria-labelledby="trilha-t" className="bg-creme-100">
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
              {RECURSOS.map(({ icone: Icone, titulo, texto }) => (
                <li key={titulo} className="rounded-xl border border-verde-100 bg-verde-50 p-4">
                  <span className="grid size-8 place-items-center rounded-sm bg-verde-100">
                    <Icone aria-hidden="true" className="size-4 text-verde-700" />
                  </span>
                  <h3 className="m-0 mt-3 text-[14px] leading-5 font-semibold">{titulo}</h3>
                  <p className="m-0 mt-1 text-xs leading-[18px] text-tinta-600">{texto}</p>
                </li>
              ))}
            </ul>

            <div>
              <p className="m-0 text-rotulo text-ouro-700">MAIS CAMINHOS PARA A SUA ANÁLISE</p>
              <ul className="m-0 mt-3 grid list-none gap-3 p-0 sm:grid-cols-2">
                {METODOS.map(({ n, texto, icone: Icone }) => (
                  <li
                    key={texto}
                    className="flex items-center gap-4 rounded-xl border border-borda bg-branco px-4 py-4"
                  >
                    <span className="font-display text-numero-l text-verde-900 tabular-nums">
                      {n}
                    </span>
                    <span className="flex-1 text-[14px] leading-5 font-semibold">{texto}</span>
                    <Icone aria-hidden="true" className="size-4 self-start text-tinta-500" />
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-ouro-100 bg-ouro-100 px-4 py-4">
              <div className="flex items-center gap-4">
                <span className="font-display text-numero-l text-ouro-700 tabular-nums">12</span>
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
