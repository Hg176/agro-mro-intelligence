/**
 * "Não se perca na trilha. Temos o GPS." (HTML do Sander, 21/12/2026): cinco paradas com
 * exemplos fixos. Sem API, sem IA conectada e sem conta no front (os números são do exemplo).
 * Leis de UX: Posição serial (o caminho do cálculo fecha a lista e abre selecionado),
 * Proximidade (lista e painel lado a lado), Jakob (lista de abas vertical comum).
 */
import {
  ArrowUpRight,
  BookOpen,
  Box,
  ChartColumn,
  Compass,
  Lightbulb,
  SlidersHorizontal,
  type LucideIcon,
} from "lucide-react";
import { useState, type ReactNode } from "react";

import fotoFiltro from "@/assets/landing/filtro.webp";
import fotoLuva from "@/assets/landing/luva.webp";
import fotoRolamento from "@/assets/landing/rolamento.webp";
import { Link } from "react-router";

import { variantesBotao } from "@/componentes/Botao";
import { cn } from "@/lib/utils";

import { BarraTempo, useAutoAvanco } from "./AutoAvanco";
import { NumeroAoAparecer, Revelar } from "./Revelar";

const LINK_TESTAR = "/criar-conta";

function Cabecalho({
  numero,
  titulo,
  destaque,
  texto,
}: {
  numero: string;
  titulo: string;
  destaque: string;
  texto: string;
}) {
  return (
    <>
      <p className="m-0 text-[11px] font-semibold tracking-[0.12em] text-ouro-700">{numero}</p>
      <h3 className="m-0 mt-2 font-display text-[24px] leading-[30px] font-bold tracking-[-0.02em]">
        {titulo} <span className="block text-tinta-600">{destaque}</span>
      </h3>
      <p className="m-0 mt-3 max-w-[560px] text-corpo-s text-tinta-600">{texto}</p>
    </>
  );
}

function Selo({ children, tom }: { children: ReactNode; tom: "ruptura" | "alerta" | "parado" }) {
  const cores = {
    ruptura: "bg-status-ruptura-bg text-status-ruptura-texto",
    alerta: "bg-status-alerta-bg text-status-alerta-texto",
    parado: "bg-status-parado-bg text-status-parado",
  };
  return (
    <span className={cn("rounded-pill px-2 py-0.5 text-[11px] font-semibold", cores[tom])}>
      {children}
    </span>
  );
}

function Catalogo() {
  const itens = [
    {
      foto: fotoRolamento,
      alt: "Rolamentos de esferas de vários tamanhos lado a lado",
      nome: "Rolamento 6205 2RS",
      local: "Almoxarifado central",
      selo: <Selo tom="alerta">Abaixo do ponto de pedido</Selo>,
    },
    {
      foto: fotoFiltro,
      alt: "Filtro cilíndrico instalado no motor de uma máquina",
      nome: "Filtro de óleo industrial",
      local: "Almoxarifado central",
      selo: <Selo tom="parado">Acima do estoque máximo</Selo>,
    },
    {
      foto: fotoLuva,
      alt: "Luva metálica estriada sobre fundo claro",
      nome: "Luva de acoplamento",
      local: "Oficina",
      selo: <Selo tom="ruptura">Revisar saldo negativo</Selo>,
    },
  ];
  return (
    <>
      <Cabecalho
        numero="01 · CATÁLOGO DE IMAGENS"
        titulo="O código identifica."
        destaque="A imagem aproxima."
        texto="Visualize os materiais, reconheça a peça e encontre o contexto para abrir a ficha certa."
      />
      <ul className="m-0 mt-5 grid list-none gap-3 p-0 sm:grid-cols-3">
        {itens.map(({ foto, alt, nome, local, selo }) => (
          <li key={nome} className="overflow-hidden rounded-lg border border-borda bg-branco">
            <img
              src={foto}
              alt={alt}
              width={800}
              height={600}
              loading="lazy"
              decoding="async"
              className="block aspect-[4/3] w-full bg-verde-50 object-cover"
            />
            <div className="p-3">
              <div className="text-corpo-s font-semibold">{nome}</div>
              <div className="text-xs text-tinta-500">{local}</div>
              <div className="mt-2">{selo}</div>
            </div>
          </li>
        ))}
      </ul>
      <p className="m-0 mt-3 text-[11px] text-tinta-500">
        Fotos ilustrativas de materiais · Pexels e Unsplash
      </p>
    </>
  );
}

function Agente() {
  return (
    <>
      <Cabecalho
        numero="02 · AGENTE DE IA ESPECIALIZADO"
        titulo="Uma conversa que começa"
        destaque="no contexto do seu estoque."
        texto="Um conceito de apoio especializado em MRO para explorar os indicadores e entender os critérios da análise."
      />
      <div className="mt-5 flex flex-col gap-3 rounded-lg border border-borda bg-creme-100 p-4">
        <p className="m-0 max-w-[85%] self-end rounded-lg rounded-br-sm bg-verde-700 px-4 py-2.5 text-corpo-s text-branco">
          Por que este material está abaixo do ponto de pedido?
        </p>
        <div className="max-w-[90%] rounded-lg rounded-bl-sm border border-borda bg-branco px-4 py-3 text-corpo-s">
          <p className="m-0 flex items-center gap-2 text-xs text-tinta-500">
            <b className="font-semibold text-verde-800">Assistente MRO</b> · Resposta ilustrativa
          </p>
          <p className="m-0 mt-1.5">
            Neste exemplo, o saldo é de <b className="font-semibold">5 un</b> e o ponto de pedido é
            de <b className="font-semibold">21 un</b>. Vamos conferir o consumo, o prazo de entrega
            e o estoque de segurança que compõem esse parâmetro?
          </p>
        </div>
      </div>
      <p className="m-0 mt-3 text-[11px] text-tinta-500">
        Conceito demonstrativo de IA. A análise apoia a sua decisão; não aplica mudanças no ERP.
      </p>
    </>
  );
}

function Ficha() {
  const numeros = [
    ["Saldo oficial", "5"],
    ["Segurança", "14"],
    ["Ponto de pedido", "21"],
    ["Estoque máximo", "40"],
  ] as const;
  return (
    <>
      <Cabecalho
        numero="03 · FICHA POR MATERIAL"
        titulo="Uma peça. Um local."
        destaque="Uma visão para decidir."
        texto="Fotos, posição do estoque, histórico e pedidos em aberto reunidos na análise de cada material por local."
      />
      <div className="mt-5 rounded-lg border border-borda bg-branco p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="font-semibold">Rolamento 6205 2RS</div>
            <div className="text-xs text-tinta-500">Almoxarifado central · UN</div>
          </div>
          <Selo tom="alerta">Abaixo do ponto de pedido</Selo>
        </div>
        <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {numeros.map(([rotulo, valor]) => (
            <div key={rotulo} className="rounded-[10px] border border-borda px-3 py-2">
              <div className="text-[11px] text-tinta-500">{rotulo}</div>
              <div className="font-display text-numero-kpi tabular-nums">
                <NumeroAoAparecer texto={valor} />{" "}
                <span className="text-corpo-s font-normal text-tinta-500">un</span>
              </div>
            </div>
          ))}
        </div>
        <p className="m-0 mt-3 text-xs text-tinta-600">
          Histórico de consumo · Parâmetros · Pedidos em aberto
        </p>
      </div>
      <p className="m-0 mt-3 text-[11px] text-tinta-500">
        Pedidos em aberto são consultados separadamente do saldo oficial.
      </p>
    </>
  );
}

function Indicadores() {
  const lista = [
    ["Consumo médio", "0,35", "un/dia", "Consumo do exemplo"],
    ["Prazo de entrega", "20", "dias", "Parâmetro informado"],
    ["Estoque de segurança", "14", "un", "Parâmetro do exemplo"],
    ["Ponto de pedido", "21", "un", "Método tradicional"],
  ] as const;
  return (
    <>
      <Cabecalho
        numero="04 · INDICADORES PRECISOS"
        titulo="Números para analisar."
        destaque="Contexto para interpretar."
        texto="Leia cada medida com sua unidade, origem e critérios. Entenda o que os dados permitem concluir antes de decidir."
      />
      <ul className="m-0 mt-5 grid list-none gap-3 p-0 sm:grid-cols-2">
        {lista.map(([nome, valor, unidade, origem]) => (
          <li key={nome} className="rounded-lg border border-borda bg-branco px-4 py-3">
            <div className="text-xs text-tinta-500">{nome}</div>
            <div className="font-display text-numero-kpi tabular-nums">
              <NumeroAoAparecer texto={valor} />{" "}
              <span className="text-corpo-s font-normal text-tinta-500">{unidade}</span>
            </div>
            <div className="text-xs text-verde-700">{origem}</div>
          </li>
        ))}
      </ul>
      <p className="m-0 mt-3 text-[11px] text-tinta-500">
        A disponibilidade e a interpretação de cada indicador dependem dos dados e do método
        utilizado.
      </p>
    </>
  );
}

function Calculo() {
  const termo = (valor: string, unidade: string, nota: string) => (
    <div>
      <div className="font-display text-[32px] leading-9 font-bold tabular-nums">{valor}</div>
      <div className="text-xs leading-4 text-tinta-600">{unidade}</div>
      <div className="text-[11px] leading-4 text-tinta-500">{nota}</div>
    </div>
  );
  return (
    <>
      <Cabecalho
        numero="05 · O CAMINHO DO CÁLCULO"
        titulo="Não basta mostrar o número."
        destaque="Você precisa entender de onde ele veio."
        texto="Abra a memória do cálculo e acompanhe os dados de entrada, o método e as etapas que formam o resultado."
      />
      <figure
        aria-label="Exemplo: ponto de pedido de 21 un pelo método tradicional"
        className="m-0 mt-5 rounded-lg border border-borda bg-creme-100 p-4"
      >
        <div className="flex items-center justify-between gap-2 text-xs text-tinta-600">
          <span>Ponto de pedido · método tradicional</span>
          <span className="rounded-pill bg-ouro-100 px-2 py-0.5 font-semibold text-ouro-700">
            Por que 21 un?
          </span>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-3 text-verde-900">
          {termo("0,35 × 20", "un/dia × dias", "Consumo × prazo de entrega")}
          <span aria-hidden="true" className="text-xl text-tinta-500">
            +
          </span>
          {termo("14", "unidades", "Estoque de segurança")}
          <span aria-hidden="true" className="text-xl text-tinta-500">
            =
          </span>
          <div className="w-full rounded-lg bg-verde-900 px-4 py-3 text-center text-branco sm:w-auto sm:flex-1">
            <div className="font-display text-[32px] leading-9 font-bold text-ouro-300 tabular-nums">
              <NumeroAoAparecer texto="21" />
            </div>
            <div className="text-xs text-verde-100">unidades · Ponto de pedido</div>
          </div>
        </div>
        <p className="m-0 mt-3 border-t border-borda pt-3 text-corpo-s text-tinta-600">
          7 un durante o prazo de entrega + 14 un de segurança ={" "}
          <b className="font-semibold text-tinta-900">21 un.</b>
        </p>
      </figure>
      <p className="m-0 mt-3 text-corpo-s font-semibold text-verde-800">
        Entenda o resultado. Questione as premissas. Decida com fundamento.
      </p>
      <p className="m-0 mt-1 text-[11px] text-tinta-500">
        Aritmética ilustrativa; não é execução do motor nem recomendação de reposição.
      </p>
    </>
  );
}

type Parada = {
  id: string;
  icone: LucideIcon;
  titulo: string;
  resumo: string;
  painel: () => ReactNode;
};

const PARADAS: Parada[] = [
  {
    id: "catalogo",
    icone: Box,
    titulo: "Catálogo de imagens",
    resumo: "Reconheça a peça antes de aprofundar.",
    painel: Catalogo,
  },
  {
    id: "agente",
    icone: Lightbulb,
    titulo: "Agente de IA especializado",
    resumo: "Apoio para interpretar, com contexto MRO.",
    painel: Agente,
  },
  {
    id: "ficha",
    icone: BookOpen,
    titulo: "Ficha por material",
    resumo: "A história de cada SKU + Local reunida.",
    painel: Ficha,
  },
  {
    id: "indicadores",
    icone: ChartColumn,
    titulo: "Indicadores precisos",
    resumo: "Leia o resultado com unidade e contexto.",
    painel: Indicadores,
  },
  {
    id: "calculo",
    icone: SlidersHorizontal,
    titulo: "Como o motor chegou aos números",
    resumo: "Veja os dados, o método e a conta.",
    painel: Calculo,
  },
];

export function SecaoGps() {
  // Começa no 01 e passa sozinho (AutoAvanco) até o visitante clicar em um ponto.
  const [atual, setAtual] = useState(0);
  const { marcarArea, marcarPainel, ...auto } = useAutoAvanco(atual, PARADAS.length, setAtual);
  const parada = PARADAS[atual] ?? PARADAS[0]!;
  const Painel = parada.painel;
  return (
    <section id="recursos" aria-labelledby="gps-t" className="scroll-mt-20 bg-creme-100">
      <div className="mx-auto max-w-[1280px] px-6 py-20 lg:px-20">
        <Revelar className="grid items-end gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
          <div>
            <p className="m-0 text-rotulo text-ouro-700">E AINDA TEM MAIS!</p>
            <h2
              id="gps-t"
              className="m-0 mt-3 font-display text-[32px] leading-[40px] font-bold tracking-[-0.025em] sm:text-display-l sm:leading-[52px]"
            >
              Não se perca na trilha. <span className="block text-tinta-600">Temos o GPS.</span>
            </h2>
          </div>
          <div className="flex items-center gap-4">
            <span className="grid size-14 flex-none place-items-center rounded-full border border-borda bg-branco">
              <Compass aria-hidden="true" className="size-7 text-verde-700" strokeWidth={1.4} />
            </span>
            <p className="m-0 text-corpo-m text-tinta-600">
              Você já viu a trilha. Agora descubra o que acompanha você em cada decisão.
            </p>
          </div>
        </Revelar>

        <div
          ref={marcarArea}
          className="mt-10 grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,0.75fr)_minmax(0,1.25fr)]"
        >
          <Revelar atraso={100}>
            <p className="m-0 mb-3 text-[11px] font-semibold tracking-[0.12em] text-tinta-600">
              ESCOLHA O PRÓXIMO PONTO
            </p>
            <ol className="relative m-0 flex list-none flex-col gap-1 p-0">
              <span
                aria-hidden="true"
                className="absolute top-6 bottom-6 left-[27px] border-l border-dashed border-verde-300"
              />
              {PARADAS.map((p, i) => {
                const ativa = i === atual;
                const Icone = p.icone;
                return (
                  <li key={p.id} className="relative">
                    <button
                      type="button"
                      aria-expanded={ativa}
                      aria-controls="gps-painel"
                      onClick={() => auto.escolher(i)}
                      className={cn(
                        "relative flex w-full cursor-pointer items-center gap-4 rounded-xl border px-2 py-2 text-left transition-colors duration-300 motion-reduce:transition-none",
                        ativa
                          ? "border-borda bg-branco"
                          : "border-transparent bg-transparent hover:bg-branco/60",
                      )}
                    >
                      <span
                        className={cn(
                          "grid size-10 flex-none place-items-center rounded-lg border transition-colors duration-300",
                          ativa
                            ? "border-verde-700 bg-verde-700 text-ouro-300"
                            : "border-verde-100 bg-verde-50 text-verde-700",
                        )}
                      >
                        <Icone aria-hidden="true" className="size-[18px]" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-[15px] font-semibold text-tinta-900">
                          {p.titulo}
                        </span>
                        <span className="block text-xs text-tinta-600">{p.resumo}</span>
                      </span>
                      <span
                        className={cn(
                          "pr-2 text-xs tabular-nums",
                          ativa ? "font-semibold text-ouro-700" : "text-tinta-500",
                        )}
                      >
                        0{i + 1}
                      </span>
                      {ativa && auto.ligado && (
                        <BarraTempo
                          key={atual}
                          duracaoMs={auto.duracaoMs}
                          rodando={auto.rodando}
                          aoTerminar={auto.avancar}
                          className="inset-x-3 bottom-1 h-0.5 bg-verde-100"
                        />
                      )}
                    </button>
                  </li>
                );
              })}
            </ol>
          </Revelar>

          <Revelar
            atraso={200}
            className="overflow-hidden rounded-xl border border-borda bg-branco"
          >
            <div className="flex items-center justify-between bg-verde-900 px-5 py-3 text-[11px] text-verde-100">
              <span className="flex items-center gap-2 font-semibold tracking-[0.12em]">
                <span aria-hidden="true" className="size-1.5 rounded-full bg-ouro-300" />
                GPS DO PLANEJAMENTO
              </span>
              <span>Explore os recursos</span>
            </div>
            <div
              id="gps-painel"
              ref={marcarPainel}
              key={atual}
              role="region"
              aria-label={parada.titulo}
              className="p-5 motion-safe:animate-entrada sm:p-6"
            >
              <Painel />
            </div>
          </Revelar>
        </div>

        <div className="mt-10 flex flex-wrap items-center justify-between gap-4 border-t border-borda pt-6">
          <div>
            <p className="m-0 font-semibold text-verde-800">
              A trilha mostra o caminho. O GPS ajuda a entender cada escolha.
            </p>
            <p className="m-0 mt-1 text-corpo-s text-tinta-600">
              Explore os recursos e descubra o que seus dados podem revelar.
            </p>
            <p className="m-0 mt-2 text-[11px] text-tinta-500">
              Prévia interativa com dados e imagens ilustrativos. O agente de IA não está conectado
              nesta demonstração.
            </p>
          </div>
          <Link to={LINK_TESTAR} className={variantesBotao({ variant: "cta", size: "grande" })}>
            Quero conhecer por dentro
            <ArrowUpRight aria-hidden="true" />
          </Link>
        </div>
      </div>
    </section>
  );
}
