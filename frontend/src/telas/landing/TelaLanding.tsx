/**
 * Landing comercial (/), F1-18. Base: docs/design/telas/Main.dc.html (aprovada no Figma em
 * 18/11/2026). Hero e "Trilha do seu Estoque" seguem os prints que o Sander mandou em
 * 19/12/2026 (texto do hero, prévia com números fictícios, contagem de métodos e cálculos).
 *
 * Página estática: não chama a API, não calcula nada. Dourado só em testar e assinar.
 * Leis de UX: Hick (um CTA por bloco), Fitts (botões grandes no hero e no preço), Jakob
 * (menu e acordeão no padrão de sites), Conectividade uniforme (3 passos ligados por linha),
 * Von Restorff (plano recomendado), Pico-fim (chamada final com o mesmo CTA).
 */
import {
  ArrowUpRight,
  Check,
  ChevronDown,
  Cpu,
  FileCheck,
  FileSpreadsheet,
  GraduationCap,
  History,
  Leaf,
  ListOrdered,
  ScrollText,
  SlidersHorizontal,
  TriangleAlert,
  Upload,
  Wallet,
  Gauge,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import { variantesBotao } from "@/componentes/Botao";
import { cn } from "@/lib/utils";

import { PreviaVisaoGeral } from "./PreviaVisaoGeral";
import { SecaoTrilha } from "./SecaoTrilha";

const LINK_TESTAR = "/criar-conta";
const EMAIL_SUPORTE = "comercial@agromro.com";

const largura = "mx-auto max-w-[1280px] px-6 lg:px-20";
const rotulo = "m-0 text-rotulo text-ouro-700";
const tituloSecao =
  "m-0 mt-3 font-display text-[32px] leading-[40px] font-bold tracking-[-0.025em] sm:text-display-l sm:leading-[52px]";

function Marca() {
  return (
    <a href="#topo" className="flex items-center gap-3 text-branco no-underline">
      <span className="grid size-10 place-items-center rounded-[11px] bg-ouro-500">
        <Leaf aria-hidden="true" className="size-5 text-verde-950" />
      </span>
      <span className="flex flex-col leading-none">
        <span className="text-[17px] font-semibold">Agro MRO</span>
        <span className="mt-1 text-[9px] font-semibold tracking-[0.24em] text-ouro-300">
          INTELLIGENCE
        </span>
      </span>
    </a>
  );
}

function CurvasDeNivel() {
  const linhas = [
    "M0 70 C240 30 420 120 700 80 S1180 20 1440 60",
    "M0 160 C260 120 460 210 760 170 S1200 110 1440 150",
    "M0 260 C200 230 480 300 780 260 S1160 200 1440 250",
    "M0 370 C300 330 520 410 820 360 S1220 310 1440 360",
    "M0 480 C240 450 500 520 800 470 S1180 420 1440 470",
    "M0 590 C280 560 520 640 840 590 S1220 540 1440 590",
    "M0 700 C220 670 520 740 820 700 S1200 650 1440 700",
    "M0 800 C300 770 560 840 860 800 S1240 760 1440 800",
  ];
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 1440 820"
      preserveAspectRatio="none"
      className="pointer-events-none absolute inset-0 size-full stroke-ouro-500/10"
      fill="none"
      strokeWidth="1.5"
    >
      {linhas.map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}

function Hero() {
  return (
    <header className="relative overflow-hidden bg-verde-900 text-branco">
      <CurvasDeNivel />
      <nav
        aria-label="Principal"
        className={cn(largura, "relative flex flex-wrap items-center gap-6 py-5")}
      >
        <Marca />
        <div className="hidden flex-1 justify-center gap-1 lg:flex">
          {[
            ["#como-funciona", "Como funciona"],
            ["#recursos", "O que você recebe"],
            ["#preco", "Preço"],
            ["#duvidas", "Dúvidas"],
          ].map(([href, texto]) => (
            <a
              key={href}
              href={href}
              className="px-3 py-2.5 text-[14px] text-verde-100 no-underline hover:text-branco"
            >
              {texto}
            </a>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-2 lg:ml-0">
          <Link
            to="/entrar"
            className="inline-flex min-h-11 items-center px-4 text-[14px] font-semibold text-branco no-underline"
          >
            Entrar
          </Link>
          <Link
            to={LINK_TESTAR}
            className={cn(variantesBotao({ variant: "cta" }), "max-sm:hidden")}
          >
            Testar grátis
          </Link>
        </div>
      </nav>

      <div
        id="topo"
        className={cn(
          largura,
          "relative grid items-center gap-14 pt-10 pb-20 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:pt-14 lg:pb-24",
        )}
      >
        <div className="min-w-0">
          <span className="inline-flex items-center gap-2 rounded-pill border border-ouro-300/25 bg-ouro-300/10 px-3 py-1.5 text-rotulo text-ouro-300">
            <span aria-hidden="true" className="size-1.5 rounded-full bg-ouro-300" />
            PLANEJAMENTO DE ESTOQUES MRO
          </span>
          <h1 className="m-0 mt-6 font-display text-[40px] leading-[46px] font-extrabold tracking-[-0.03em] sm:text-[60px] sm:leading-[66px]">
            Cansado de planejar estoques apenas com{" "}
            <span className="text-ouro-300">mínimo e máximo?</span>
          </h1>
          <p className="m-0 mt-6 max-w-[560px] text-[17px] leading-7 text-verde-100">
            Use métodos matemáticos e estatísticos para definir parâmetros de estoque e comparar
            cenários de reposição. Entenda como suas escolhas de nível de serviço e as condições de
            consumo e prazo de entrega influenciam os resultados.
          </p>
          <p className="m-0 mt-4 max-w-[560px] text-[17px] leading-7 text-verde-100">
            O Agro MRO Intelligence é uma ferramenta especializada para profissionais responsáveis
            por decidir o que, quanto e quando repor. Analise os materiais, simule alternativas e
            compreenda os cálculos que fundamentam seu planejamento.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to={LINK_TESTAR} className={variantesBotao({ variant: "cta", size: "grande" })}>
              Testar com 10 itens
              <ArrowUpRight aria-hidden="true" />
            </Link>
            <a
              href="#como-funciona"
              className={cn(
                variantesBotao({ size: "grande" }),
                "border-verde-100/25 bg-verde-800 text-branco hover:bg-verde-700",
              )}
            >
              Ver como funciona
            </a>
          </div>
          <ul className="m-0 mt-7 flex list-none flex-wrap gap-x-6 gap-y-2 p-0 text-[13px] text-verde-100">
            {["Decisões explicáveis", "Análise por SKU + Local", "Você mantém o controle"].map(
              (t) => (
                <li key={t} className="flex items-center gap-1.5">
                  <Check aria-hidden="true" className="size-4 text-ouro-300" />
                  {t}
                </li>
              ),
            )}
          </ul>
        </div>
        <PreviaVisaoGeral />
      </div>
    </header>
  );
}

const ERPS = [
  { nome: "SAP", detalhe: "SAP ECC e S/4HANA" },
  { nome: "TOTVS", detalhe: "Protheus, Datasul e RM" },
  { nome: "Senior", detalhe: "Gestão Empresarial (ERP Senior)" },
  { nome: "Excel / CSV", detalhe: "Qualquer outro sistema" },
] as const;

function SecaoErp() {
  return (
    <section aria-labelledby="erp-t" className={cn(largura, "py-20 text-center")}>
      <p className={rotulo}>COMPATÍVEL COM O SEU ERP</p>
      <h2 id="erp-t" className={tituloSecao}>
        Funciona com o sistema que você já usa.
      </h2>
      <p className="m-0 mx-auto mt-3 max-w-[560px] text-corpo-m text-tinta-600">
        Exporte a planilha do jeito de sempre. A gente reconhece as colunas de cada sistema e lembra
        o mapeamento para a próxima vez.
      </p>
      <ul className="m-0 mt-12 grid list-none grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-5 p-0 text-left">
        {ERPS.map((e) => (
          <li key={e.nome} className="rounded-xl border border-borda bg-creme-100 p-4">
            <div className="grid h-[88px] place-items-center rounded-lg border border-borda bg-branco font-display text-[28px] font-extrabold text-tinta-600">
              {e.nome}
            </div>
            <div className="mt-4 font-semibold">{e.nome}</div>
            <div className="text-corpo-s text-tinta-600">{e.detalhe}</div>
            <div className="mt-3 flex items-center gap-1.5 text-xs font-semibold text-verde-700">
              <Check aria-hidden="true" className="size-3.5" />
              Materiais, movimentos e pedidos
            </div>
          </li>
        ))}
      </ul>
      <p className="m-0 mt-6 text-corpo-s text-tinta-600">
        <b className="font-semibold text-tinta-900">Usa outro ERP?</b> Se ele exporta Excel (.xlsx,
        .xls) ou CSV, funciona.
      </p>
    </section>
  );
}

const PROBLEMAS = [
  {
    icone: Wallet,
    titulo: "Dinheiro parado na prateleira",
    texto:
      "Itens comprados “por garantia” que não saem há meses e ocupam capital que faria falta em outro lugar.",
  },
  {
    icone: TriangleAlert,
    titulo: "Falta na hora errada",
    texto:
      "A peça crítica acaba, a colhedora para e a compra emergencial sai bem mais cara do que manter o item certo.",
  },
  {
    icone: Gauge,
    titulo: "Mínimo e máximo no chute",
    texto:
      "Parâmetros herdados de anos atrás, sem ninguém saber de onde vieram nem se ainda fazem sentido.",
  },
] as const;

function SecaoProblema() {
  return (
    <section aria-labelledby="problema-t" className="bg-creme-100">
      <div className={cn(largura, "py-20")}>
        <p className={rotulo}>O PROBLEMA</p>
        <h2 id="problema-t" className={cn(tituloSecao, "max-w-[820px]")}>
          Estoque MRO é dinheiro que não aparece no balanço do jeito certo.
        </h2>
        <p className="m-0 mt-3 max-w-[640px] text-corpo-m text-tinta-600">
          Peça de manutenção não vende, não gira e ninguém lembra que existe. Até o dia em que falta
          e a máquina para no meio da safra.
        </p>
        <ul className="m-0 mt-10 grid list-none gap-5 p-0 md:grid-cols-3">
          {PROBLEMAS.map(({ icone: Icone, titulo, texto }) => (
            <li key={titulo} className="rounded-xl border border-borda bg-branco p-6">
              <span className="grid size-10 place-items-center rounded-lg bg-ouro-100">
                <Icone aria-hidden="true" className="size-5 text-ouro-700" />
              </span>
              <h3 className="m-0 mt-4 text-titulo-s">{titulo}</h3>
              <p className="m-0 mt-2 text-corpo-s text-tinta-600">{texto}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

const PASSOS = [
  {
    icone: Upload,
    titulo: "Envie 3 planilhas",
    texto:
      "Cadastro de materiais, movimentações e pedidos em aberto. Do jeito que o ERP exporta: .xlsx, .xls ou .csv.",
    nota: "Arraste o arquivo aqui",
  },
  {
    icone: Cpu,
    titulo: "O motor analisa tudo",
    texto:
      "Classifica cada item (ABC, PQR, XYZ), calcula estoque de segurança, ponto de pedido e máximo por vários métodos.",
    nota: "Classificação e parâmetros por SKU + Local",
  },
  {
    icone: FileSpreadsheet,
    titulo: "Você decide e aplica",
    texto:
      "Compare os cenários, valide com uma justificativa e baixe a planilha pronta para subir no seu ERP.",
    nota: "Excel pronto para o ERP",
  },
] as const;

function SecaoComoFunciona() {
  return (
    <section
      id="como-funciona"
      aria-labelledby="como-t"
      className={cn(largura, "scroll-mt-4 py-20")}
    >
      <p className={rotulo}>COMO FUNCIONA</p>
      <h2 id="como-t" className={tituloSecao}>
        Três passos. O trabalho pesado fica com a gente.
      </h2>
      <p className="m-0 mt-3 max-w-[640px] text-corpo-m text-tinta-600">
        Você não precisa arrumar planilha nem aprender estatística. O sistema reconhece as colunas,
        entende os formatos e lembra como você fez da última vez.
      </p>
      <ol className="relative m-0 mt-12 grid list-none gap-8 p-0 md:grid-cols-3">
        <span
          aria-hidden="true"
          className="absolute top-6 right-[16%] left-[16%] hidden h-0.5 bg-verde-100 md:block"
        />
        {PASSOS.map(({ icone: Icone, titulo, texto, nota }, i) => (
          <li key={titulo} className="relative flex flex-col items-start">
            <span className="relative grid size-12 place-items-center rounded-full bg-verde-700 font-display text-xl font-bold text-branco md:self-center">
              {i + 1}
            </span>
            <div className="mt-5 w-full rounded-xl border border-borda bg-branco p-6">
              <h3 className="m-0 flex items-center gap-2 text-titulo-s">
                <Icone aria-hidden="true" className="size-5 text-verde-700" />
                {titulo}
              </h3>
              <p className="m-0 mt-2 text-corpo-s text-tinta-600">{texto}</p>
              <p className="m-0 mt-4 rounded-sm border border-dashed border-verde-100 bg-verde-50 px-3 py-2 text-xs font-semibold text-verde-700">
                {nota}
              </p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function SecaoConta() {
  const numeros = [
    { rotulo: "ESTOQUE DE SEGURANÇA", valor: "14" },
    { rotulo: "PONTO DE PEDIDO", valor: "22" },
    { rotulo: "ESTOQUE MÁXIMO", valor: "40" },
  ];
  return (
    <section aria-labelledby="conta-t" className="bg-verde-900 text-branco">
      <div className={cn(largura, "grid items-center gap-12 py-20 lg:grid-cols-2")}>
        <div>
          <p className="m-0 text-rotulo text-ouro-300">NADA DE CAIXA-PRETA</p>
          <h2
            id="conta-t"
            className="m-0 mt-3 font-display text-[32px] leading-[40px] font-bold tracking-[-0.025em] sm:text-display-l sm:leading-[52px]"
          >
            Cada número vem com a conta que gerou ele.
          </h2>
          <p className="m-0 mt-4 max-w-[520px] text-corpo-m text-verde-100">
            Você vê o histórico, a fórmula e os métodos lado a lado. Dá para defender a decisão na
            reunião com o gerente sem depender de ninguém.
          </p>
        </div>
        <figure
          aria-label="Exemplo ilustrativo de parâmetros de um material"
          className="m-0 rounded-xl bg-branco p-5 text-tinta-900"
        >
          <div className="flex flex-wrap items-start gap-3">
            <span className="grid size-8 flex-none place-items-center rounded-[7px] bg-verde-100 text-sm font-semibold text-verde-700">
              A
            </span>
            <div className="min-w-0 flex-1">
              <div className="font-semibold">Rolamento 6205 2RS · Almoxarifado central</div>
              <div className="text-xs text-tinta-500">
                <span className="font-mono">0000 0012 3456</span> · consumo regular · item crítico
              </div>
            </div>
            <span className="rounded-pill bg-status-alerta-bg px-2.5 py-1 text-xs font-semibold text-status-alerta-texto">
              ▲ Abaixo do PP
            </span>
          </div>
          <div className="mt-4 grid grid-cols-3 gap-2">
            {numeros.map((n) => (
              <div key={n.rotulo} className="rounded-[10px] border border-borda px-3 py-2.5">
                <div className="text-[9px] leading-3 font-semibold tracking-[0.1em] text-tinta-500">
                  {n.rotulo}
                </div>
                <div className="font-display text-numero-kpi tabular-nums">
                  {n.valor} <span className="text-corpo-s font-normal text-tinta-500">un</span>
                </div>
              </div>
            ))}
          </div>
          <div className="mt-3 rounded-[10px] bg-verde-50 px-3.5 py-3 text-corpo-s">
            <div className="text-[10px] font-semibold tracking-[0.1em] text-verde-700">
              POR QUE 22?
            </div>
            Consumo médio de 0,40 un/dia × prazo de entrega de 20 dias = 8 un, mais 14 un de
            segurança para atender 95% das vezes (nível de serviço de um item A crítico).
          </div>
          <div className="mt-3 flex flex-wrap gap-2 text-xs">
            {["Motor Agro MRO", "Conservador", "Maior proteção", "Com risco"].map((c, i) => (
              <span
                key={c}
                className={cn(
                  "rounded-pill border px-2.5 py-1",
                  i === 0
                    ? "border-verde-700 bg-verde-700 text-branco"
                    : "border-borda text-tinta-600",
                )}
              >
                {c}
              </span>
            ))}
          </div>
          <figcaption className="mt-3 text-right text-[11px] text-tinta-500">
            Exemplo ilustrativo
          </figcaption>
        </figure>
      </div>
    </section>
  );
}

const RECURSOS = [
  {
    icone: SlidersHorizontal,
    titulo: "Classificação automática",
    texto:
      "ABC por consumo, PQR por frequência e XYZ por criticidade. Você sabe o que é importante sem montar tabela dinâmica.",
  },
  {
    icone: ListOrdered,
    titulo: "Fila do que avaliar primeiro",
    texto: "Os itens que pedem atenção aparecem no topo, com o motivo escrito em português.",
  },
  {
    icone: History,
    titulo: "Simule antes de mudar",
    texto:
      "Teste outro nível de serviço ou outro prazo e veja o impacto em unidades e em reais antes de aplicar.",
  },
  {
    icone: FileCheck,
    titulo: "Excel pronto para o ERP",
    texto:
      "A decisão validada sai numa planilha no formato de sempre, para subir no SAP, TOTVS ou Senior.",
  },
  {
    icone: ScrollText,
    titulo: "Histórico de cada decisão",
    texto: "Quem mudou, quando, com qual base e por quê. Auditoria sem caça a e-mail antigo.",
  },
  {
    icone: GraduationCap,
    titulo: "Academia incluída",
    texto:
      "Aulas curtas sobre os conceitos que a ferramenta usa. Você aprende enquanto usa e cresce na carreira.",
  },
] as const;

function SecaoRecursos() {
  return (
    <section
      id="recursos"
      aria-labelledby="recursos-t"
      className={cn(largura, "scroll-mt-4 py-20")}
    >
      <p className={rotulo}>O QUE VOCÊ RECEBE</p>
      <h2 id="recursos-t" className={tituloSecao}>
        Tudo o que você precisa para decidir com segurança.
      </h2>
      <ul className="m-0 mt-10 grid list-none gap-5 p-0 sm:grid-cols-2 lg:grid-cols-3">
        {RECURSOS.map(({ icone: Icone, titulo, texto }) => (
          <li key={titulo} className="rounded-xl border border-borda bg-branco p-6">
            <span className="grid size-10 place-items-center rounded-lg bg-verde-50">
              <Icone aria-hidden="true" className="size-5 text-verde-700" />
            </span>
            <h3 className="m-0 mt-4 text-titulo-s">{titulo}</h3>
            <p className="m-0 mt-2 text-corpo-s text-tinta-600">{texto}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ItemLista({ children, fora = false }: { children: ReactNode; fora?: boolean }) {
  return (
    <li className={cn("flex items-start gap-2.5", fora && "text-tinta-500")}>
      <Check
        aria-hidden="true"
        className={cn("mt-1 size-4 flex-none", fora ? "text-tinta-300" : "text-verde-700")}
      />
      <span>{children}</span>
    </li>
  );
}

function SecaoPreco() {
  return (
    <section id="preco" aria-labelledby="preco-t" className="scroll-mt-4 bg-creme-100">
      <div className={cn(largura, "py-20 text-center")}>
        <p className={rotulo}>PREÇO</p>
        <h2 id="preco-t" className={tituloSecao}>
          Um plano. Sem letra miúda.
        </h2>
        <p className="m-0 mt-3 text-corpo-m text-tinta-600">
          Comece de graça com 10 itens. Quando vir valor, assine e libere o estoque inteiro.
        </p>
        <div className="mx-auto mt-12 grid max-w-[880px] gap-6 text-left md:grid-cols-2">
          <div className="flex flex-col rounded-xl border border-borda bg-branco p-7">
            <p className="m-0 text-rotulo text-tinta-500">DEMONSTRAÇÃO</p>
            <p className="m-0 mt-3 font-display text-titulo-pagina">
              Grátis <span className="text-corpo-m font-normal text-tinta-500">para sempre</span>
            </p>
            <p className="m-0 mt-2 text-corpo-s text-tinta-600">
              Para conhecer a ferramenta com seus próprios itens.
            </p>
            <ul className="m-0 mt-6 flex flex-1 list-none flex-col gap-2.5 p-0 text-corpo-s">
              <ItemLista>Até 10 itens (material + local)</ItemLista>
              <ItemLista>Classificação e parâmetros completos</ItemLista>
              <ItemLista>Academia: primeiras aulas</ItemLista>
              <ItemLista fora>Exportar planilha para o ERP (só no plano)</ItemLista>
            </ul>
            <Link
              to={LINK_TESTAR}
              className={cn(variantesBotao({ variant: "secundario", size: "grande" }), "mt-7")}
            >
              Testar grátis
            </Link>
          </div>

          <div className="relative flex flex-col rounded-xl border-2 border-ouro-500 bg-branco p-7">
            <span className="absolute -top-3 right-6 rounded-pill bg-ouro-500 px-3 py-1 text-rotulo text-verde-950">
              RECOMENDADO
            </span>
            <p className="m-0 text-rotulo text-ouro-700">INTELLIGENCE</p>
            <p className="m-0 mt-3 font-display text-titulo-pagina">
              R$ 100 <span className="text-corpo-m font-normal text-tinta-500">/mês</span>
            </p>
            <p className="m-0 mt-2 text-corpo-s text-tinta-600">
              Menos do que um rolamento parado na prateleira. Paga no Pix, boleto ou cartão.
            </p>
            <ul className="m-0 mt-6 flex flex-1 list-none flex-col gap-2.5 p-0 text-corpo-s">
              <ItemLista>Até 1.000 itens (material + local)</ItemLista>
              <ItemLista>Tudo da demonstração, sem limite de recursos</ItemLista>
              <ItemLista>Simulação, validação e histórico de decisões</ItemLista>
              <ItemLista>Excel pronto para SAP, TOTVS e Senior</ItemLista>
              <ItemLista>Academia completa</ItemLista>
              <ItemLista>Suporte por e-mail em até 1 dia útil</ItemLista>
            </ul>
            <Link
              to={LINK_TESTAR}
              className={cn(variantesBotao({ variant: "cta", size: "grande" }), "mt-7")}
            >
              Assinar por R$ 100/mês
            </Link>
            <p className="m-0 mt-3 text-center text-xs text-tinta-600">
              Cancele quando quiser, direto no sistema. Seus dados continuam disponíveis para
              leitura.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}

const DUVIDAS = [
  {
    q: "Preciso mudar a planilha do meu ERP?",
    a: "Não. Você envia do jeito que o sistema exporta. A ferramenta reconhece as colunas, aceita vírgula ou ponto, datas em qualquer formato comum, e mostra uma prévia antes de gravar qualquer coisa.",
  },
  {
    q: "Preciso entender de estatística?",
    a: "Não. Cada número vem com a conta explicada em português, e a Academia ensina os conceitos em aulas curtas, no seu ritmo.",
  },
  {
    q: "Meus dados ficam seguros?",
    a: "Seus dados ficam só na sua conta, com conexão segura. Ninguém de fora vê o seu estoque.",
  },
  {
    q: "Posso cancelar quando quiser?",
    a: "Sim. Cancele direto no sistema. Seus dados continuam disponíveis para leitura.",
  },
] as const;

function SecaoDuvidas() {
  const [aberta, setAberta] = useState(0);
  return (
    <section
      id="duvidas"
      aria-labelledby="duvidas-t"
      className={cn(largura, "grid scroll-mt-4 gap-10 py-20 lg:grid-cols-[1fr_1.4fr]")}
    >
      <div>
        <p className={rotulo}>DÚVIDAS</p>
        <h2 id="duvidas-t" className={tituloSecao}>
          Perguntas que todo comprador faz.
        </h2>
        <p className="m-0 mt-3 text-corpo-m text-tinta-600">
          Não achou a sua? Fale com a gente pelo e-mail{" "}
          <a href={`mailto:${EMAIL_SUPORTE}`} className="font-semibold text-verde-700">
            {EMAIL_SUPORTE}
          </a>
          .
        </p>
      </div>
      <ul className="m-0 flex list-none flex-col gap-3 p-0">
        {DUVIDAS.map((d, i) => {
          const aberto = aberta === i;
          const id = `duvida-${i}`;
          return (
            <li key={d.q} className="rounded-xl border border-borda bg-branco">
              <h3 className="m-0">
                <button
                  type="button"
                  aria-expanded={aberto}
                  aria-controls={id}
                  onClick={() => setAberta(aberto ? -1 : i)}
                  className="flex min-h-14 w-full cursor-pointer items-center justify-between gap-4 rounded-xl bg-transparent px-5 py-3 text-left text-[16px] font-semibold text-tinta-900"
                >
                  {d.q}
                  <ChevronDown
                    aria-hidden="true"
                    className={cn(
                      "size-5 flex-none text-verde-700 transition-transform motion-reduce:transition-none",
                      aberto && "rotate-180",
                    )}
                  />
                </button>
              </h3>
              <div id={id} hidden={!aberto} className="px-5 pb-5 text-corpo-m text-tinta-600">
                {d.a}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function ChamadaFinal() {
  return (
    <section
      aria-labelledby="final-t"
      className="relative overflow-hidden bg-verde-900 text-branco"
    >
      <CurvasDeNivel />
      <div className={cn(largura, "relative py-20 text-center")}>
        <p className="m-0 text-rotulo text-ouro-300">COMECE HOJE</p>
        <h2
          id="final-t"
          className="m-0 mx-auto mt-3 max-w-[760px] font-display text-[32px] leading-[40px] font-bold tracking-[-0.025em] sm:text-display-l sm:leading-[52px]"
        >
          Descubra quanto do seu estoque está parado.
        </h2>
        <Link
          to={LINK_TESTAR}
          className={cn(variantesBotao({ variant: "cta", size: "grande" }), "mt-8")}
        >
          Testar grátis com 10 itens
        </Link>
        <p className="m-0 mt-4 text-corpo-s text-verde-100">
          Sem cartão de crédito · Seus dados ficam só com você
        </p>
      </div>
    </section>
  );
}

function Rodape() {
  return (
    <footer className="bg-verde-950 text-verde-100">
      <div className={cn(largura, "flex flex-wrap items-center justify-between gap-4 py-8")}>
        <span className="font-semibold text-branco">Agro MRO Intelligence</span>
        <nav aria-label="Rodapé" className="flex flex-wrap gap-1 text-corpo-s">
          <Link to="/termos" className="px-3 py-2 text-verde-100 no-underline hover:text-branco">
            Termos de uso
          </Link>
          <Link
            to="/privacidade"
            className="px-3 py-2 text-verde-100 no-underline hover:text-branco"
          >
            Privacidade (LGPD)
          </Link>
          <a
            href={`mailto:${EMAIL_SUPORTE}`}
            className="px-3 py-2 text-verde-100 no-underline hover:text-branco"
          >
            Suporte
          </a>
        </nav>
        <span className="text-corpo-s">© 2026 Agro MRO · Primavera do Leste – MT</span>
      </div>
    </footer>
  );
}

export default function TelaLanding() {
  return (
    <div className="bg-branco font-sans text-tinta-900">
      <a
        href="#conteudo"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-10 focus:rounded-sm focus:bg-branco focus:p-3"
      >
        Pular para o conteúdo
      </a>
      <Hero />
      <main id="conteudo">
        <SecaoTrilha />
        <SecaoErp />
        <SecaoProblema />
        <SecaoComoFunciona />
        <SecaoConta />
        <SecaoRecursos />
        <SecaoPreco />
        <SecaoDuvidas />
        <ChamadaFinal />
      </main>
      <Rodape />
    </div>
  );
}
