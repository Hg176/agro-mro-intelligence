/**
 * Seu plano (Planos.dc.html, PlanosAtivo.dc.html, PlanosLeitura.dc.html). GET /api/v1/plano traz
 * o estado, o uso, o preço e os limites; a frase do topo vem por código (conclusao). O front só
 * formata: nenhuma conta aqui (as barras usam a fração pronta da API).
 *
 * Sem cobrança nesta etapa (decisão do Hugo, 22/12/2026): enquanto assinatura_disponivel for
 * falso, o botão dourado abre um e-mail para o comercial. Pagamento (Pix, boleto, cartão),
 * faturas e cancelar entram com o gateway. Dados de cartão nunca passam por esta tela.
 *
 * Leis de UX: Von Restorff (o dourado é só o assinar; o vermelho só no somente leitura),
 * Proximidade (uso e limite juntos no cartão do plano), Hick (uma ação por estado),
 * Jakob (comparação de planos lado a lado, como em qualquer página de preços).
 */
import { Check, LockKeyhole, Mail, Minus } from "lucide-react";
import type { ReactNode } from "react";

import { usePlano } from "@/api/hooks";
import type { ConclusaoPlano, ResumoPlano } from "@/api/tipos";
import { variantesBotao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import {
  Destaque,
  FaixaConclusao,
  fraseDaConclusao,
  type ModelosDeFrase,
} from "@/componentes/FaixaConclusao";
import { inteiro, larguraDaFracao, moeda } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { useSessao } from "@/sessao/contexto";

const ROTULO = "Conta";
const TITULO = "Seu plano";
export const EMAIL_COMERCIAL = "comercial@agromro.com";

/** "100.00" → "R$ 100" (preço redondo sem centavos, como na landing). */
function precoCurto(valor: ResumoPlano["intelligence"]["preco_mensal"]): string {
  return moeda(valor).replace(/,00$/, "");
}

const FRASES: ModelosDeFrase<ConclusaoPlano> = {
  demonstracao: (v) => (
    <>
      A demonstração analisa até <Destaque>{inteiro(v.limite_demonstracao)} itens</Destaque> e você
      está usando <Destaque>{inteiro(v.itens_analisados)}</Destaque>. Com o Intelligence, até{" "}
      {inteiro(v.limite_intelligence)} itens entram na conta por{" "}
      <Destaque>{precoCurto(v.preco_mensal)}/mês</Destaque>.
    </>
  ),
  intelligence_ativo: (v) => (
    <>
      Plano Intelligence ativo, com{" "}
      <Destaque>
        {inteiro(v.itens_em_uso)} de {inteiro(v.itens_limite)} itens
      </Destaque>{" "}
      em uso.
    </>
  ),
  intelligence_acima_do_limite: (v) => (
    <>
      Plano Intelligence ativo, com <Destaque>{inteiro(v.itens_em_uso)} itens</Destaque> em uso,
      acima dos {inteiro(v.itens_limite)} do plano. Fale com a gente para ajustar a oferta.
    </>
  ),
};

function contexto(estado: ResumoPlano["estado"]): string {
  if (estado === "demonstracao") return "Você está na demonstração gratuita.";
  if (estado === "somente_leitura") return "Plano Intelligence em somente leitura.";
  return "Plano Intelligence.";
}

function Barra({
  fracao,
  rotulo,
  valor,
  maximo,
  cor,
}: {
  fracao: ResumoPlano["intelligence"]["fracao_uso"];
  rotulo: string;
  valor: number;
  maximo: number;
  cor: string;
}) {
  const largura = larguraDaFracao(fracao);
  return (
    <div
      role="progressbar"
      aria-label={rotulo}
      aria-valuenow={valor}
      aria-valuemin={0}
      aria-valuemax={maximo}
      className="mt-2 h-2 rounded-[4px] bg-creme-100"
    >
      {/* Largura vem pronta da API (fracao_uso); o front não divide usado por limite. */}
      <div className={cn("h-2 rounded-[4px]", cor)} style={{ width: largura ?? "0%" }} />
    </div>
  );
}

function ItemLista({ children, fora = false }: { children: ReactNode; fora?: boolean }) {
  return (
    <li className={cn("flex items-center gap-2.5", fora && "text-tinta-500")}>
      {fora ? (
        <Minus aria-hidden="true" className="size-4 shrink-0" />
      ) : (
        <Check aria-hidden="true" className="size-4 shrink-0 text-verde-700" />
      )}
      <span>{children}</span>
    </li>
  );
}

function ItensIntelligence({ p, comUso }: { p: ResumoPlano; comUso: boolean }) {
  return (
    <ul className="mt-5 flex flex-col gap-2.5 text-[14px]">
      <ItemLista>
        <b className="font-semibold">Até {inteiro(p.intelligence.itens_limite)} itens</b>
        {comUso &&
          p.posicoes_importadas > 0 &&
          (p.intelligence.cabe
            ? `: suas ${inteiro(p.posicoes_importadas)} posições cabem`
            : `: você tem ${inteiro(p.posicoes_importadas)} posições, fale com a gente`)}
      </ItemLista>
      <ItemLista>Simulação, validação e histórico de decisões</ItemLista>
      <ItemLista>Excel pronto para SAP, TOTVS e Senior</ItemLista>
      <ItemLista>Academia completa</ItemLista>
      <ItemLista>Suporte por e-mail em até 1 dia útil</ItemLista>
    </ul>
  );
}

/** Demonstração: os dois planos lado a lado. */
function ComparePlanos({ p }: { p: ResumoPlano }) {
  const demo = p.demonstracao;
  const noLimite = demo.itens_analisados >= demo.itens_limite;
  return (
    <section aria-labelledby="t-comparar">
      <h2 id="t-comparar" className="mb-3 text-rotulo uppercase text-tinta-500">
        Compare os planos
      </h2>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,340px),1fr))] gap-5">
        <div className="rounded-xl border border-borda bg-branco p-7">
          <div className="flex items-center justify-between gap-3">
            <span className="text-rotulo uppercase text-tinta-500">Demonstração</span>
            <span className="rounded-full bg-creme-100 px-2.5 py-1 text-xs font-semibold text-tinta-600">
              Seu plano atual
            </span>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="font-display text-[36px] font-bold leading-10">Grátis</span>
            <span className="text-corpo-s text-tinta-500">para sempre</span>
          </div>
          <div className="mt-5">
            <div className="flex justify-between text-[14px] tabular-nums">
              <span className="font-semibold">
                {inteiro(demo.itens_analisados)} de {inteiro(demo.itens_limite)} itens analisados
              </span>
              {noLimite && (
                <span className="font-semibold text-status-alerta-texto">▲ No limite</span>
              )}
            </div>
            <Barra
              fracao={demo.fracao_uso}
              rotulo="Itens da demonstração em uso"
              valor={demo.itens_analisados}
              maximo={demo.itens_limite}
              cor={noLimite ? "bg-status-alerta" : "bg-verde-700"}
            />
          </div>
          <ul className="mt-5 flex flex-col gap-2.5 text-[14px]">
            <ItemLista>Até {inteiro(demo.itens_limite)} itens (material + local)</ItemLista>
            <ItemLista>Classificação e parâmetros completos</ItemLista>
            <ItemLista>Academia: primeiras aulas</ItemLista>
            <ItemLista fora>Sem exportação para o ERP</ItemLista>
          </ul>
        </div>
        <div className="rounded-xl border-2 border-verde-700 bg-branco p-[27px]">
          <div className="flex items-center justify-between gap-3">
            <span className="text-rotulo uppercase text-verde-700">Intelligence</span>
            <span className="rounded-full bg-ouro-100 px-2.5 py-1 text-rotulo uppercase text-ouro-700">
              Recomendado
            </span>
          </div>
          <div className="mt-3 flex items-baseline gap-1.5">
            <span className="font-display text-[44px] font-extrabold leading-[48px] tracking-[-0.02em] tabular-nums">
              {precoCurto(p.intelligence.preco_mensal)}
            </span>
            <span className="text-tinta-500">/mês</span>
          </div>
          <p className="mt-2 text-corpo-s text-tinta-600">
            Menos do que um rolamento parado na prateleira.
          </p>
          <ItensIntelligence p={p} comUso={false} />
        </div>
      </div>
    </section>
  );
}

/** Ativo e somente leitura: o cartão do plano pago com o uso. */
function CartaoIntelligence({ p }: { p: ResumoPlano }) {
  const leitura = p.estado === "somente_leitura";
  const i = p.intelligence;
  return (
    <section
      aria-labelledby="t-intelligence"
      className="flex flex-wrap gap-x-12 gap-y-7 rounded-xl border border-borda bg-branco p-7"
    >
      <div className="min-w-0 flex-[1_1_340px]">
        <div className="flex items-center gap-3">
          <h2 id="t-intelligence" className="text-rotulo uppercase text-verde-700">
            Intelligence
          </h2>
          {leitura ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-status-ruptura-bg px-3 py-1 text-xs font-semibold text-status-ruptura-texto">
              ● Somente leitura
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-verde-100 px-3 py-1 text-xs font-semibold text-verde-700">
              ✓ Ativo
            </span>
          )}
        </div>
        <div className="mt-2.5 flex items-baseline gap-1.5">
          <span className="font-display text-[44px] font-extrabold leading-[48px] tracking-[-0.02em] tabular-nums">
            {precoCurto(i.preco_mensal)}
          </span>
          <span className="text-tinta-500">/mês</span>
        </div>
        <div className="mt-5">
          <div className="flex justify-between text-[14px] tabular-nums">
            <span className="font-semibold">
              {inteiro(p.itens_em_uso)} de {inteiro(i.itens_limite)} itens
            </span>
            <span className={i.cabe ? "text-tinta-500" : "font-semibold text-status-alerta-texto"}>
              {i.cabe ? `${inteiro(i.itens_livres)} livres` : "▲ Acima do limite"}
            </span>
          </div>
          <Barra
            fracao={i.fracao_uso}
            rotulo="Itens do plano em uso"
            valor={Math.min(p.itens_em_uso, i.itens_limite)}
            maximo={i.itens_limite}
            cor={leitura ? "bg-status-ruptura" : i.cabe ? "bg-verde-700" : "bg-status-alerta"}
          />
        </div>
      </div>
      <div className="min-w-0 flex-[1_1_340px] self-start">
        <ItensIntelligence p={p} comUso={false} />
      </div>
    </section>
  );
}

/** Aviso vermelho do somente leitura (PlanosLeitura.dc.html), sem a palavra "espaço". */
function AvisoLeitura({ podeAssinar }: { podeAssinar: boolean }) {
  return (
    <section
      role="alert"
      aria-labelledby="t-leitura"
      className="flex flex-wrap gap-x-5 gap-y-4 rounded-xl border border-status-ruptura bg-status-ruptura-bg px-7 py-6"
    >
      <span className="grid size-11 shrink-0 place-items-center rounded-lg bg-branco text-status-ruptura">
        <LockKeyhole aria-hidden="true" className="size-5" />
      </span>
      <div className="min-w-0 flex-[1_1_520px]">
        <h2 id="t-leitura" className="text-titulo-s text-status-ruptura-texto">
          Sua conta está em somente leitura
        </h2>
        <p className="mt-1 text-corpo-m text-tinta-900">
          Há um pagamento em aberto. Você continua vendo tudo, mas algumas ações ficam paradas até o
          pagamento.
        </p>
        <div className="mt-3.5 flex flex-wrap gap-x-6 gap-y-2 text-[14px]">
          <span className="flex flex-wrap items-center gap-2">
            <b className="font-semibold text-status-ruptura-texto">Parado:</b>
            {["Importar", "Simular e validar", "Baixar Excel"].map((acao) => (
              <span
                key={acao}
                className="inline-flex items-center gap-1.5 rounded-full bg-branco px-2.5 py-0.5 text-tinta-600"
              >
                <LockKeyhole aria-hidden="true" className="size-3" />
                {acao}
              </span>
            ))}
          </span>
          <span className="flex items-center gap-2">
            <b className="font-semibold text-verde-700">Continua:</b>
            <span className="text-tinta-600">painel, materiais e histórico</span>
          </span>
        </div>
      </div>
      {podeAssinar && (
        <a
          href="#assinar"
          className="inline-flex min-h-11 items-center self-center text-[15px] font-semibold text-verde-700"
        >
          Pagar e liberar ↓
        </a>
      )}
    </section>
  );
}

/** Assinar (demonstração) ou pagar (somente leitura). Sem gateway: e-mail para o comercial. */
function Assinar({ p }: { p: ResumoPlano }) {
  const leitura = p.estado === "somente_leitura";
  const assunto = leitura ? "Pagar o plano Intelligence" : "Assinar o plano Intelligence";
  return (
    <section
      id="assinar"
      aria-labelledby="t-assinar"
      className="scroll-mt-8 flex flex-wrap items-center gap-x-8 gap-y-5 rounded-xl border border-borda bg-branco p-7"
    >
      <span className="grid size-11 shrink-0 place-items-center rounded-lg bg-ouro-100 text-ouro-700">
        <Mail aria-hidden="true" className="size-5" />
      </span>
      <div className="min-w-0 flex-[1_1_420px]">
        <h2 id="t-assinar" className="text-titulo-s text-tinta-900">
          {leitura ? "Regularize pelo e-mail" : "Assine pelo e-mail"}
        </h2>
        <p className="mt-1 text-corpo-m text-tinta-600">
          O pagamento por Pix, boleto ou cartão direto aqui na tela chega em breve. Por enquanto,
          fale com a gente em{" "}
          <span className="font-semibold text-tinta-900">{EMAIL_COMERCIAL}</span> e a gente{" "}
          {leitura ? "libera o seu acesso" : "ativa o seu plano"}.
        </p>
      </div>
      <a
        href={`mailto:${EMAIL_COMERCIAL}?subject=${encodeURIComponent(assunto)}`}
        className={variantesBotao({ variant: "cta", size: "grande" })}
      >
        {leitura ? "Pagar e liberar" : `Assinar por ${precoCurto(p.intelligence.preco_mensal)}/mês`}
      </a>
    </section>
  );
}

function Conteudo({ p }: { p: ResumoPlano }) {
  // Quem assina é o dono da conta. Pelo papel, não pela permissão: o somente leitura corta
  // gerenciar_espaco, e é justamente ali que o dono precisa pagar.
  const { papel } = useSessao();
  const podeAssinar = papel === "dono";
  const frase = fraseDaConclusao(p.conclusao, FRASES);
  return (
    <>
      <CabecalhoPagina rotulo={ROTULO} titulo={TITULO} contexto={contexto(p.estado)} />
      {p.estado === "somente_leitura" ? (
        <AvisoLeitura podeAssinar={podeAssinar} />
      ) : (
        frase && <FaixaConclusao frase={frase} />
      )}
      {p.estado === "demonstracao" ? <ComparePlanos p={p} /> : <CartaoIntelligence p={p} />}
      {p.estado !== "ativo" && podeAssinar && <Assinar p={p} />}
      {p.estado === "ativo" && (
        <p className="text-corpo-s text-tinta-500">
          Dúvidas sobre o plano ou a cobrança? Fale com a gente em{" "}
          <a
            href={`mailto:${EMAIL_COMERCIAL}`}
            className="font-semibold text-verde-700 no-underline"
          >
            {EMAIL_COMERCIAL}
          </a>
          .
        </p>
      )}
    </>
  );
}

function Carregando() {
  return (
    <div role="status" aria-label="Carregando o plano" className="flex flex-col gap-6">
      <Esqueleto className="h-4 w-24" />
      <Esqueleto className="h-11 w-64 max-w-full" />
      <Esqueleto className="h-[80px] w-full rounded-xl" />
      <Esqueleto className="h-[320px] w-full rounded-xl" />
    </div>
  );
}

export default function TelaPlano() {
  const consulta = usePlano();
  if (consulta.isPending) return <Carregando />;
  if (consulta.isError) {
    return (
      <>
        <CabecalhoPagina rotulo={ROTULO} titulo={TITULO} />
        <ErroDaTela
          titulo="Não foi possível carregar o seu plano."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      </>
    );
  }
  return <Conteudo p={consulta.data} />;
}
