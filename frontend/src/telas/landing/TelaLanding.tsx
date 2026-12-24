/**
 * Landing comercial (/), F1-18. Base: HTML de apresentação do Sander (21/12/2026), que
 * substituiu o Main.dc.html. Do desenho anterior ficou a faixa de ERPs compatíveis.
 * Os botões levam ao cadastro e ao login reais (no HTML do Sander eram avisos de prévia).
 *
 * Página estática: não chama a API, não calcula nada (todos os números são do exemplo).
 * Dourado só em testar e assinar. Animações suaves (pedido do Hugo, 21/12): entrada do hero,
 * blocos que sobem ao aparecer, números que contam e a trilha que se desenha; tudo desliga com
 * "reduzir movimento".
 * Leis de UX: Hick (um CTA por bloco), Fitts (botões grandes), Jakob (menu e acordeão no
 * padrão de sites), Conectividade uniforme (jornada ligada por linha), Pico-fim (chamada final).
 */
import { ArrowUpRight, Check, Leaf, Minus, Plus } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";

import { variantesBotao } from "@/componentes/Botao";
import { useContarVisita } from "@/lib/contarUso";
import { cn } from "@/lib/utils";

import { BarraLanding } from "./BarraLanding";
import { PreviaVisaoGeral } from "./PreviaVisaoGeral";
import { Revelar } from "./Revelar";
import { SecaoGps } from "./SecaoGps";
import { SecaoJornada } from "./SecaoJornada";
import { SecaoPerfis } from "./SecaoPerfis";
import { SecaoTrilha } from "./SecaoTrilha";
import logoExcel from "./logos/excel.svg";
import logoSap from "./logos/sap.svg";
import logoSenior from "./logos/senior.png";
import logoTotvs from "./logos/totvs.png";

const LINK_TESTAR = "/criar-conta";
const EMAIL_SUPORTE = "comercial@agromro.com";

const largura = "mx-auto max-w-[1280px] px-6 lg:px-20";
const rotulo = "m-0 text-rotulo text-ouro-700";
const tituloSecao =
  "m-0 mt-3 font-display text-[32px] leading-[40px] font-bold tracking-[-0.025em] sm:text-display-l sm:leading-[52px]";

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

      <div
        id="topo"
        className={cn(
          largura,
          "relative grid items-center gap-14 pt-28 pb-20 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:pt-32 lg:pb-24",
        )}
      >
        <div className="min-w-0 motion-safe:[&>*]:animate-entrada motion-safe:[&>*:nth-child(2)]:[animation-delay:80ms] motion-safe:[&>*:nth-child(3)]:[animation-delay:160ms] motion-safe:[&>*:nth-child(4)]:[animation-delay:220ms] motion-safe:[&>*:nth-child(5)]:[animation-delay:300ms] motion-safe:[&>*:nth-child(6)]:[animation-delay:360ms]">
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
        <div className="motion-safe:animate-entrada motion-safe:[animation-delay:250ms] motion-safe:[animation-duration:900ms]">
          <PreviaVisaoGeral />
        </div>
      </div>
    </header>
  );
}

/**
 * Logos só para indicar de quais sistemas a importação aceita planilhas exportadas (uso
 * nominativo; sem parceria). Sempre coloridos. Arquivos em ./logos, servidos
 * pelo próprio site (a CSP só aceita imagens de 'self'). Créditos de licença no rodapé da faixa.
 */
/** Os cartões de ERP abrem a dúvida "Preciso mudar a planilha do meu ERP?" (Hugo, 22/12). */
const EVENTO_ABRIR_DUVIDA = "landing:abrir-duvida";

type Erp = {
  nome: string;
  detalhe: string;
  logo?: string;
  /** Altura do logo dentro da caixa de 88 px (cada marca tem proporção diferente). */
  alturaLogo?: string;
};

const ERPS: readonly Erp[] = [
  { nome: "SAP", detalhe: "SAP ECC e S/4HANA", logo: logoSap, alturaLogo: "h-11" },
  { nome: "TOTVS", detalhe: "Protheus, Datasul e RM", logo: logoTotvs, alturaLogo: "h-9" },
  {
    nome: "Senior",
    detalhe: "Gestão Empresarial (ERP Senior)",
    logo: logoSenior,
    alturaLogo: "h-10",
  },
  { nome: "Excel / CSV", detalhe: "Qualquer outro sistema", logo: logoExcel, alturaLogo: "h-12" },
];

function SecaoErp() {
  return (
    <section aria-labelledby="erp-t" className={cn(largura, "py-20 text-center")}>
      <p className={rotulo}>COMPATÍVEL COM O SEU ERP</p>
      <h2 id="erp-t" className={tituloSecao}>
        Funciona com o sistema que você já usa.
      </h2>
      <p className="m-0 mx-auto mt-3 max-w-[560px] text-corpo-m text-tinta-600">
        Importa as planilhas exportadas do seu sistema. Na importação você confere o mapeamento das
        colunas e a prévia antes de gravar.
      </p>
      <ul className="m-0 mt-12 grid list-none grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-5 p-0 text-left">
        {ERPS.map((e, i) => (
          <li key={e.nome}>
            <Revelar atraso={i * 100} className="h-full">
              {/* Logos sempre coloridos. Hover discreto (Hugo, 22/12): cartão sobe 2 px, fica
                  branco com sombra suave e borda esverdeada; logo cresce 4%; cursor de mãozinha. O clique leva à dúvida sobre a planilha do ERP. Wrapper próprio
                  porque o Revelar tem transition-delay. */}
              <a
                href="#duvidas"
                onClick={() =>
                  window.dispatchEvent(new CustomEvent(EVENTO_ABRIR_DUVIDA, { detail: 0 }))
                }
                aria-label={`${e.nome}: ver a dúvida "Preciso mudar a planilha do meu ERP?"`}
                className={cn(
                  "group block h-full cursor-pointer rounded-xl text-tinta-900 no-underline border border-borda bg-creme-100 p-4",
                  "transition-[translate,border-color,box-shadow,background-color] duration-300 ease-out",
                  "hover:-translate-y-0.5 hover:border-verde-700/25 hover:bg-branco",
                  "hover:shadow-[0_1px_2px_rgba(0,13,8,0.04),0_12px_28px_-12px_rgba(0,13,8,0.18)]",
                  "motion-reduce:transition-none motion-reduce:hover:translate-y-0",
                )}
              >
                <div className="grid h-[88px] place-items-center rounded-lg border border-borda bg-branco font-display text-[28px] font-extrabold text-tinta-600">
                  {e.logo ? (
                    <img
                      src={e.logo}
                      alt={`Logotipo ${e.nome}`}
                      loading="lazy"
                      decoding="async"
                      className={cn(
                        "w-auto max-w-[70%] object-contain",
                        "transition-transform duration-300 ease-out group-hover:scale-[1.04]",
                        "motion-reduce:transition-none motion-reduce:group-hover:scale-100",
                        e.alturaLogo ?? "h-10",
                      )}
                    />
                  ) : (
                    e.nome
                  )}
                </div>
                <div className="mt-4 font-semibold">{e.nome}</div>
                <div className="text-corpo-s text-tinta-600">{e.detalhe}</div>
                <div className="mt-3 flex items-center gap-1.5 text-xs font-semibold text-verde-700">
                  <Check aria-hidden="true" className="size-3.5" />
                  Materiais, movimentos e pedidos
                </div>
              </a>
            </Revelar>
          </li>
        ))}
      </ul>
      <p className="m-0 mt-6 text-corpo-s text-tinta-600">
        <b className="font-semibold text-tinta-900">Usa outro ERP?</b> Se ele exporta Excel (.xlsx,
        .xls) ou CSV, funciona.
      </p>
      <p className="m-0 mx-auto mt-4 max-w-[640px] text-xs text-tinta-600">
        As marcas pertencem aos seus donos e aparecem só para indicar de quais sistemas o Agro MRO
        importa planilhas. Não há parceria nem integração automática. Logotipo Senior: Senior
        Sistemas S.A.,{" "}
        <a
          href="https://creativecommons.org/licenses/by-sa/4.0/deed.pt-br"
          target="_blank"
          rel="noopener noreferrer"
          className="text-tinta-600 underline"
        >
          CC BY-SA 4.0
        </a>
        , via{" "}
        <a
          href="https://commons.wikimedia.org/wiki/File:Senior_sistemas_logo.png"
          target="_blank"
          rel="noopener noreferrer"
          className="text-tinta-600 underline"
        >
          Wikimedia Commons
        </a>
        . Logotipos TOTVS e Excel: domínio público, via Wikimedia Commons.
      </p>
    </section>
  );
}

function ItemLista({ children, claro = false }: { children: ReactNode; claro?: boolean }) {
  return (
    <li className="flex items-start gap-2.5">
      <Check
        aria-hidden="true"
        className={cn("mt-1 size-4 flex-none", claro ? "text-ouro-300" : "text-verde-700")}
      />
      <span>{children}</span>
    </li>
  );
}

function SecaoPreco() {
  return (
    <section id="preco" aria-labelledby="preco-t" className="scroll-mt-20">
      <div className={cn(largura, "py-20 text-center")}>
        <Revelar>
          <p className={rotulo}>UMA PROPOSTA SIMPLES</p>
          <h2 id="preco-t" className={tituloSecao}>
            Comece pequeno. Amplie quando fizer sentido.
          </h2>
          <p className="m-0 mx-auto mt-3 max-w-[560px] text-corpo-m text-tinta-600">
            Conheça a proposta com 10 posições. Depois, avalie o plano para analisar mais materiais
            e locais.
          </p>
          <p className="m-0 mt-5 inline-block rounded-pill border border-ouro-300 bg-ouro-100 px-3 py-1.5 text-xs text-ouro-700">
            Condições comerciais sujeitas à confirmação
          </p>
        </Revelar>
        <div className="mx-auto mt-10 grid max-w-[880px] items-end gap-6 text-left md:grid-cols-2">
          <Revelar className="flex flex-col rounded-xl border border-borda bg-creme-100 p-7">
            <p className="m-0 text-rotulo text-tinta-600">DEMONSTRAÇÃO</p>
            <p className="m-0 mt-3 font-display text-titulo-pagina">
              Grátis{" "}
              <span className="text-corpo-m font-normal text-tinta-600">proposta de acesso</span>
            </p>
            <p className="m-0 mt-2 text-corpo-s text-tinta-600">
              Uma forma de conhecer o fluxo antes de ampliar o uso.
            </p>
            <ul className="m-0 mt-6 flex flex-1 list-none flex-col gap-2.5 p-0 text-corpo-s">
              <ItemLista>Até 10 posições (SKU + Local)</ItemLista>
              <ItemLista>Análise e comparação de parâmetros</ItemLista>
              <ItemLista>Conceitos e apoio à interpretação</ItemLista>
            </ul>
            <Link
              to={LINK_TESTAR}
              className={cn(variantesBotao({ variant: "secundario", size: "grande" }), "mt-7")}
            >
              Conhecer a demonstração
              <ArrowUpRight aria-hidden="true" />
            </Link>
          </Revelar>

          <Revelar
            atraso={150}
            className="relative flex flex-col rounded-xl bg-verde-900 p-7 text-branco"
          >
            <span className="absolute top-6 right-6 rounded-pill bg-ouro-500 px-3 py-1 text-[10px] font-semibold tracking-[0.1em] text-verde-950">
              PROPOSTA COMERCIAL
            </span>
            <p className="m-0 text-rotulo text-verde-300">INTELLIGENCE</p>
            <p className="m-0 mt-6 font-display text-[56px] leading-none font-extrabold tracking-[-0.03em]">
              <span className="align-top text-2xl">R$</span>100{" "}
              <span className="text-corpo-m font-normal tracking-normal text-verde-100">/ mês</span>
            </p>
            <p className="m-0 mt-3 text-corpo-s text-verde-100">
              Valor de referência, ainda sem cobrança ou contratação por esta página.
            </p>
            <ul className="m-0 mt-6 flex flex-1 list-none flex-col gap-2.5 p-0 text-corpo-s">
              <ItemLista claro>Até 1.000 posições (SKU + Local)</ItemLista>
              <ItemLista claro>Análise, simulação e validação humana</ItemLista>
              <ItemLista claro>Histórico de decisões e exportação</ItemLista>
              <ItemLista claro>Escopo e limites sujeitos à aprovação</ItemLista>
              <ItemLista claro>Canais de suporte a confirmar</ItemLista>
            </ul>
            <a
              href={`mailto:${EMAIL_SUPORTE}?subject=${encodeURIComponent("Plano Intelligence")}`}
              className={cn(variantesBotao({ variant: "cta", size: "grande" }), "mt-7")}
            >
              Quero conhecer o plano
              <ArrowUpRight aria-hidden="true" />
            </a>
            <p className="m-0 mt-3 text-center text-xs text-verde-100">
              Sem pagamento por esta página. Preço, limites, cancelamento e atendimento dependem de
              aprovação comercial.
            </p>
          </Revelar>
        </div>
        <p className="m-0 mx-auto mt-6 max-w-[640px] text-xs text-tinta-600">
          SKU + Local é uma posição de análise. O mesmo material em dois locais representa duas
          posições. Os limites acima são propostas comerciais, não certificações de capacidade.
        </p>
      </div>
    </section>
  );
}

const DUVIDAS = [
  {
    q: "Preciso mudar a planilha do meu ERP?",
    a: "Depende da estrutura exportada. O fluxo começa pela conferência das colunas, formatos e informações necessárias. Se houver dados ausentes ou inconsistentes, eles precisam ser revisados antes de usar os resultados dependentes.",
  },
  {
    q: "Preciso entender de estatística?",
    a: "Você não precisa dominar os métodos para começar a consultar. A proposta é mostrar a explicação, os dados e os limites do resultado. A decisão sobre a política de estoque continua exigindo conhecimento da sua operação.",
  },
  {
    q: "Como meus dados são tratados?",
    a: "Cada conta vê só os próprios dados, com conexão segura. As regras de tratamento, retenção e exclusão estão na política de privacidade e nos termos de uso.",
  },
  {
    q: "E se meu estoque tiver mais de 1.000 posições?",
    a: "O volume e o padrão de uso precisam ser avaliados. Não prometemos um limite ilimitado: processamento, concorrência, exportação e custo devem ser medidos antes de definir a oferta para a sua operação.",
  },
  {
    q: "A ferramenta altera meu ERP automaticamente?",
    a: "Não. Consultar, simular, validar, exportar e aplicar são ações diferentes. A aplicação no ERP depende do processo autorizado pela sua empresa. Integrações automáticas exigem escopo e aprovação próprios.",
  },
  {
    q: "Posso contratar ou cancelar por esta página?",
    a: "Ainda não. Pagamento, contratação e cancelamento serão liberados somente após a aprovação das condições comerciais e jurídicas.",
  },
] as const;

function SecaoDuvidas() {
  const [aberta, setAberta] = useState(0);
  useEffect(() => {
    const abrir = (e: Event) => setAberta((e as CustomEvent<number>).detail);
    window.addEventListener(EVENTO_ABRIR_DUVIDA, abrir);
    return () => window.removeEventListener(EVENTO_ABRIR_DUVIDA, abrir);
  }, []);
  return (
    <section id="duvidas" aria-labelledby="duvidas-t" className="scroll-mt-20 bg-creme-100">
      <div className={cn(largura, "grid grid-cols-1 gap-10 py-20 lg:grid-cols-[1fr_1.6fr]")}>
        <Revelar>
          <p className={rotulo}>DÚVIDAS</p>
          <h2 id="duvidas-t" className={tituloSecao}>
            Perguntas que todo comprador faz.
          </h2>
          <p className="m-0 mt-3 text-corpo-m text-tinta-600">
            Da preparação dos arquivos à decisão final.{" "}
            <a href="#como-funciona" className="font-semibold text-verde-700">
              Conheça o fluxo.
            </a>
          </p>
        </Revelar>
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {DUVIDAS.map((d, i) => {
            const aberto = aberta === i;
            const id = `duvida-${i}`;
            const Icone = aberto ? Minus : Plus;
            return (
              <li
                key={d.q}
                className={cn(
                  "rounded-xl border bg-branco transition-colors duration-300 motion-reduce:transition-none",
                  aberto ? "border-verde-500" : "border-borda",
                )}
              >
                <h3 className="m-0">
                  <button
                    type="button"
                    aria-expanded={aberto}
                    aria-controls={id}
                    onClick={() => setAberta(aberto ? -1 : i)}
                    className="flex min-h-14 w-full cursor-pointer items-center justify-between gap-4 rounded-xl bg-transparent px-5 py-3 text-left text-[16px] font-semibold text-tinta-900"
                  >
                    {d.q}
                    <Icone aria-hidden="true" className="size-5 flex-none text-verde-700" />
                  </button>
                </h3>
                <div
                  id={id}
                  hidden={!aberto}
                  className="px-5 pb-5 text-corpo-m text-tinta-600 motion-safe:animate-entrada"
                >
                  {d.a}
                </div>
              </li>
            );
          })}
        </ul>
      </div>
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
      <Revelar className={cn(largura, "relative py-20 text-center")}>
        <p className="m-0 text-rotulo text-ouro-300">COMECE PELO QUE IMPORTA</p>
        <h2
          id="final-t"
          className="m-0 mx-auto mt-3 max-w-[760px] font-display text-[32px] leading-[40px] font-bold tracking-[-0.025em] sm:text-display-l sm:leading-[52px]"
        >
          Seu estoque tem uma história. Transforme essa história em decisão.
        </h2>
        <Link
          to={LINK_TESTAR}
          className={cn(variantesBotao({ variant: "cta", size: "grande" }), "mt-8")}
        >
          Conhecer o Agro MRO Intelligence
          <ArrowUpRight aria-hidden="true" />
        </Link>
        <p className="m-0 mt-4 text-corpo-s text-verde-100">
          Entenda o contexto. Compare as opções. Decida com fundamento.
        </p>
      </Revelar>
    </section>
  );
}

function Rodape() {
  return (
    <footer className="bg-verde-950 text-verde-100">
      <div className={cn(largura, "flex flex-wrap items-center justify-between gap-4 py-8")}>
        <span className="flex items-center gap-3 font-semibold text-branco">
          <span className="grid size-8 place-items-center rounded-lg bg-ouro-500">
            <Leaf aria-hidden="true" className="size-4 text-verde-950" />
          </span>
          Agro MRO Intelligence
        </span>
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
            Contato
          </a>
        </nav>
        <span className="text-corpo-s">© 2026 Agro MRO · Primavera do Leste – MT</span>
      </div>
      <p className="m-0 bg-ouro-100 px-6 py-2.5 text-center text-xs text-tinta-900">
        Condições comerciais em validação.
      </p>
    </footer>
  );
}

export default function TelaLanding() {
  useContarVisita("landing");
  return (
    <div className="bg-branco font-sans text-tinta-900">
      <a
        href="#conteudo"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-10 focus:rounded-sm focus:bg-branco focus:p-3"
      >
        Pular para o conteúdo
      </a>
      <BarraLanding testar={LINK_TESTAR} />
      <Hero />
      <main id="conteudo">
        <SecaoTrilha />
        <SecaoPerfis />
        <SecaoJornada />
        <SecaoGps />
        <SecaoErp />
        <SecaoPreco />
        <SecaoDuvidas />
        <ChamadaFinal />
      </main>
      <Rodape />
    </div>
  );
}
