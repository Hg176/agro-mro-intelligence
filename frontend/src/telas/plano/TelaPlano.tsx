/**
 * Seu plano (Planos.dc.html, PlanosAtivo.dc.html, PlanosLeitura.dc.html). GET /api/v1/plano traz
 * o estado, o uso, o preço e os limites; a frase do topo vem por código (conclusao). O front só
 * formata: nenhuma conta aqui (as barras usam a fração pronta da API).
 *
 * Cobrança pelo Asaas (22/12/2026): o dono informa CPF ou CNPJ da nota e vai para a página da
 * fatura do Asaas (Pix, boleto ou cartão); dados de cartão nunca passam por esta tela. O plano
 * só muda quando o webhook confirma o pagamento. Sem a chave no servidor (assinatura_disponivel
 * falso), o botão dourado abre um e-mail para o comercial, como antes.
 *
 * Leis de UX: Von Restorff (o dourado é só o assinar; o vermelho só no somente leitura),
 * Proximidade (uso e limite juntos no cartão do plano), Hick (uma ação por estado),
 * Jakob (comparação de planos lado a lado, como em qualquer página de preços).
 */
import { Check, CreditCard, LockKeyhole, Mail, Minus, ShieldAlert } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router";

import { ApiErro } from "@/api/cliente";
import { useAssinarPlano, useCancelarAssinatura, usePlano } from "@/api/hooks";
import type { AssinaturaPlano, ConclusaoPlano, FaturaPlano, ResumoPlano } from "@/api/tipos";
import { variantesBotao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { Campo } from "@/componentes/Campo";
import { Confirmacao } from "@/componentes/Confirmacao";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import {
  Destaque,
  FaixaConclusao,
  fraseDaConclusao,
  type ModelosDeFrase,
} from "@/componentes/FaixaConclusao";
import { data, inteiro, larguraDaFracao, moeda } from "@/lib/formato";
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
  if (estado === "bloqueado") return "Plano Intelligence com acesso bloqueado.";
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
            <ItemLista fora>Sem exportação para o ERP</ItemLista>
            <ItemLista fora>Sem acesso à Academia</ItemLista>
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

/** Ativo, somente leitura e bloqueado: o cartão do plano pago com o uso e os dados da assinatura. */
function CartaoIntelligence({ p }: { p: ResumoPlano }) {
  const leitura = p.estado === "somente_leitura";
  const bloqueado = p.estado === "bloqueado";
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
          {leitura || bloqueado ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-status-ruptura-bg px-3 py-1 text-xs font-semibold text-status-ruptura-texto">
              {bloqueado ? "● Bloqueado" : "● Somente leitura"}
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
            cor={
              leitura || bloqueado
                ? "bg-status-ruptura"
                : i.cabe
                  ? "bg-verde-700"
                  : "bg-status-alerta"
            }
          />
        </div>
        {p.assinatura && <DadosAssinatura a={p.assinatura} />}
      </div>
      <div className="min-w-0 flex-[1_1_340px] self-start">
        <ItensIntelligence p={p} comUso={false} />
      </div>
    </section>
  );
}

/** Datas e documento da assinatura (o documento vem mascarado do backend). */
function DadosAssinatura({ a }: { a: AssinaturaPlano }) {
  const linhas: [string, string][] = [];
  if (a.estado === "cancelada" && a.ativo_ate) linhas.push(["Ativo até", data(a.ativo_ate)]);
  if (a.estado !== "cancelada" && a.proxima_cobranca) {
    linhas.push(["Próxima cobrança", data(a.proxima_cobranca)]);
  }
  linhas.push(["Nota fiscal para", a.documento]);
  if (a.assinante_desde) linhas.push(["Assinante desde", data(a.assinante_desde)]);
  return (
    <dl className="mt-5 grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-[14px]">
      {linhas.map(([rotulo, valor]) => (
        <div key={rotulo} className="contents">
          <dt className="text-tinta-500">{rotulo}</dt>
          <dd className="font-semibold tabular-nums text-tinta-900">{valor}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Aviso vermelho do somente leitura (PlanosLeitura.dc.html), sem a palavra "espaço". */
function AvisoLeitura({ podeAssinar, cancelada }: { podeAssinar: boolean; cancelada: boolean }) {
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
          {cancelada
            ? "A assinatura foi cancelada e o período pago terminou. Seus dados continuam aqui; assine de novo para voltar a usar tudo."
            : "Há um pagamento em aberto. Você continua vendo tudo, mas algumas ações ficam paradas até o pagamento."}
        </p>
        <div className="mt-3.5 flex flex-wrap gap-x-6 gap-y-2 text-[14px]">
          <span className="flex flex-wrap items-center gap-2">
            <b className="font-semibold text-status-ruptura-texto">Parado:</b>
            {["Importar", "Simular e validar", "Baixar Excel", "Academia"].map((acao) => (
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
          {cancelada ? "Assinar de novo ↓" : "Pagar e liberar ↓"}
        </a>
      )}
    </section>
  );
}

/** Bloqueado: estorno ou contestação no cartão. Só o suporte libera (desbloqueio manual). */
function AvisoBloqueado() {
  return (
    <section
      role="alert"
      aria-labelledby="t-bloqueado"
      className="flex flex-wrap gap-x-5 gap-y-4 rounded-xl border border-status-ruptura bg-status-ruptura-bg px-7 py-6"
    >
      <span className="grid size-11 shrink-0 place-items-center rounded-lg bg-branco text-status-ruptura">
        <ShieldAlert aria-hidden="true" className="size-5" />
      </span>
      <div className="min-w-0 flex-[1_1_520px]">
        <h2 id="t-bloqueado" className="text-titulo-s text-status-ruptura-texto">
          Seu acesso está bloqueado
        </h2>
        <p className="mt-1 text-corpo-m text-tinta-900">
          Um pagamento foi estornado ou contestado no cartão. Seus dados estão guardados. Para
          liberar o acesso,{" "}
          <Link to="/app/suporte" className="font-semibold text-verde-700">
            abra um chamado no Suporte
          </Link>{" "}
          ou fale com a gente em{" "}
          <a
            href={`mailto:${EMAIL_COMERCIAL}?subject=${encodeURIComponent("Acesso bloqueado")}`}
            className="font-semibold text-verde-700"
          >
            {EMAIL_COMERCIAL}
          </a>
          .
        </p>
      </div>
    </section>
  );
}

/** Sem a chave do Asaas no servidor: assinar ou pagar pelo e-mail do comercial. */
function AssinarPorEmail({ p }: { p: ResumoPlano }) {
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
          O pagamento por Pix, boleto ou cartão direto aqui na tela ainda não está ligado. Por
          enquanto, fale com a gente em{" "}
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

/** Já existe fatura a pagar: o botão leva direto à página do Asaas (Pix, boleto ou cartão). */
function PagarFatura({ url, leitura }: { url: string; leitura: boolean }) {
  return (
    <section
      id="assinar"
      aria-labelledby="t-assinar"
      className="scroll-mt-8 flex flex-wrap items-center gap-x-8 gap-y-5 rounded-xl border border-borda bg-branco p-7"
    >
      <span className="grid size-11 shrink-0 place-items-center rounded-lg bg-ouro-100 text-ouro-700">
        <CreditCard aria-hidden="true" className="size-5" />
      </span>
      <div className="min-w-0 flex-[1_1_420px]">
        <h2 id="t-assinar" className="text-titulo-s text-tinta-900">
          {leitura ? "Pague a fatura em aberto" : "Sua fatura está pronta"}
        </h2>
        <p className="mt-1 text-corpo-m text-tinta-600">
          A página de pagamento é do Asaas, nosso parceiro de cobrança: lá você escolhe Pix, boleto
          ou cartão. Assim que o pagamento for confirmado, o plano {leitura ? "volta" : "fica"}{" "}
          ativo sozinho.
        </p>
      </div>
      <a
        href={url}
        rel="noopener noreferrer"
        className={variantesBotao({ variant: "cta", size: "grande" })}
      >
        {leitura ? "Pagar e liberar" : "Pagar a fatura"}
      </a>
    </section>
  );
}

function mensagemDoAssinar(erro: unknown): string {
  if (erro instanceof ApiErro) {
    // 502/503: a mensagem do servidor não chega à tela (cliente.ts); o texto é nosso.
    if (erro.status === 503) {
      return "O Asaas não respondeu a tempo. Espere um minuto e tente de novo: nada será cobrado em dobro.";
    }
    if (erro.status === 502) {
      return "O Asaas recusou o cadastro da assinatura. Confira o CPF ou CNPJ, ou fale com a gente.";
    }
    return erro.mensagem;
  }
  return "Algo deu errado. Tente de novo.";
}

/** Assinar com o Asaas: CPF ou CNPJ da nota e ida para a página da fatura. */
function AssinarComAsaas({ p }: { p: ResumoPlano }) {
  const leitura = p.estado === "somente_leitura";
  const [documento, setDocumento] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [porEmail, setPorEmail] = useState(false);
  const assinar = useAssinarPlano();

  const enviar = (e: FormEvent) => {
    e.preventDefault();
    const digitos = documento.replace(/\D/g, "");
    if (digitos.length !== 11 && digitos.length !== 14) {
      setErro("Digite o CPF (11 números) ou o CNPJ (14 números).");
      return;
    }
    setErro(null);
    assinar.mutate(documento, {
      onSuccess: ({ url_pagamento }) => {
        if (url_pagamento) window.location.assign(url_pagamento);
        else setPorEmail(true);
      },
      onError: (falha) => setErro(mensagemDoAssinar(falha)),
    });
  };

  return (
    <section
      id="assinar"
      aria-labelledby="t-assinar"
      className="scroll-mt-8 rounded-xl border border-borda bg-branco p-7"
    >
      <div className="flex flex-wrap gap-x-5 gap-y-3">
        <span className="grid size-11 shrink-0 place-items-center rounded-lg bg-ouro-100 text-ouro-700">
          <CreditCard aria-hidden="true" className="size-5" />
        </span>
        <div className="min-w-0 flex-[1_1_420px]">
          <h2 id="t-assinar" className="text-titulo-s text-tinta-900">
            {leitura ? "Assine de novo" : "Assine o Intelligence"}
          </h2>
          <p className="mt-1 text-corpo-m text-tinta-600">
            {precoCurto(p.intelligence.preco_mensal)} por mês, sem fidelidade. Você paga por Pix,
            boleto ou cartão na página do Asaas, nosso parceiro de cobrança. Os dados do cartão não
            passam pelo Agro MRO.
          </p>
        </div>
      </div>
      {porEmail ? (
        <p role="status" className="mt-5 text-corpo-m font-semibold text-verde-700">
          Assinatura criada. A fatura chega no seu e-mail em instantes.
        </p>
      ) : (
        <form
          onSubmit={enviar}
          noValidate
          className="mt-5 flex flex-wrap items-start gap-x-5 gap-y-4"
        >
          <Campo
            rotulo="CPF ou CNPJ para a nota fiscal"
            name="documento"
            inputMode="numeric"
            autoComplete="off"
            value={documento}
            onChange={(e) => setDocumento(e.target.value)}
            erro={erro}
            ajuda="Só os números ou com pontos, como preferir."
            className="min-w-0 flex-[1_1_280px]"
          />
          <button
            type="submit"
            disabled={assinar.isPending}
            className={cn(variantesBotao({ variant: "cta", size: "grande" }), "sm:mt-[26px]")}
          >
            {assinar.isPending
              ? "Abrindo a fatura…"
              : `Assinar por ${precoCurto(p.intelligence.preco_mensal)}/mês`}
          </button>
        </form>
      )}
    </section>
  );
}

/** Qual bloco de assinar ou pagar aparece (só para o dono; nunca no ativo nem no bloqueado). */
function Assinar({ p }: { p: ResumoPlano }) {
  if (!p.assinatura_disponivel) return <AssinarPorEmail p={p} />;
  const url = p.assinatura?.pagar_url;
  if (url) return <PagarFatura url={url} leitura={p.estado === "somente_leitura"} />;
  return <AssinarComAsaas p={p} />;
}

const FORMAS: Record<NonNullable<FaturaPlano["forma"]>, string> = {
  PIX: "Pix",
  BOLETO: "Boleto",
  CREDIT_CARD: "Cartão de crédito",
  DEBIT_CARD: "Cartão de débito",
  UNDEFINED: "A escolher",
};

const SITUACOES: Record<FaturaPlano["situacao"], { texto: string; classe: string }> = {
  paga: { texto: "✓ Paga", classe: "bg-verde-100 text-verde-700" },
  pendente: { texto: "Em aberto", classe: "bg-creme-100 text-tinta-600" },
  vencida: { texto: "● Vencida", classe: "bg-status-ruptura-bg text-status-ruptura-texto" },
  estornada: { texto: "Estornada", classe: "bg-status-alerta-bg text-status-alerta-texto" },
};

/** Faturas da assinatura (as mais novas primeiro, como o backend manda). */
function Faturas({ faturas, podePagar }: { faturas: FaturaPlano[]; podePagar: boolean }) {
  if (faturas.length === 0) return null;
  return (
    <section aria-labelledby="t-faturas" className="rounded-xl border border-borda bg-branco p-7">
      <h2 id="t-faturas" className="text-titulo-s text-tinta-900">
        Faturas
      </h2>
      <div className="relative mt-4 overflow-x-auto">
        <table className="w-full min-w-[520px] text-left text-[14px]">
          <thead className="text-rotulo uppercase text-tinta-500">
            <tr>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Vencimento
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Valor
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Forma
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Situação
              </th>
              <th scope="col" className="py-2 font-semibold">
                <span className="sr-only">Ação</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {faturas.map((f) => {
              const s = SITUACOES[f.situacao];
              return (
                <tr key={f.id} className="border-t border-borda">
                  <td className="py-3 pr-4 tabular-nums">{data(f.vencimento)}</td>
                  <td className="py-3 pr-4 tabular-nums">{moeda(f.valor)}</td>
                  <td className="py-3 pr-4">{f.forma ? FORMAS[f.forma] : "—"}</td>
                  <td className="py-3 pr-4">
                    <span
                      className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold", s.classe)}
                    >
                      {s.texto}
                    </span>
                    {f.pago_em && <span className="ml-2 text-tinta-500">em {data(f.pago_em)}</span>}
                  </td>
                  <td className="py-3 text-right">
                    {podePagar && f.url && (
                      <a
                        href={f.url}
                        rel="noopener noreferrer"
                        className="font-semibold text-verde-700"
                        aria-label={`Pagar a fatura de ${data(f.vencimento)}`}
                      >
                        Pagar
                      </a>
                    )}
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

/**
 * Cancelar fica no fim da tela, longe de qualquer botão principal (Fitts), com confirmação.
 * O plano segue ativo até o fim do período pago; depois, somente leitura (decisão do Hugo).
 */
function CancelarAssinatura() {
  const [aberta, setAberta] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const cancelar = useCancelarAssinatura();
  return (
    <section aria-labelledby="t-cancelar" className="flex flex-col gap-2">
      <h2 id="t-cancelar" className="text-titulo-s text-tinta-900">
        Cancelar a assinatura
      </h2>
      <p className="text-corpo-s text-tinta-600">
        Não há multa. O plano segue ativo até o fim do mês já pago; depois a conta fica em somente
        leitura e seus dados continuam aqui.
      </p>
      {erro && (
        <p role="alert" className="text-corpo-s font-medium text-status-ruptura-texto">
          {erro}
        </p>
      )}
      <div>
        <button
          type="button"
          disabled={cancelar.isPending}
          onClick={() => setAberta(true)}
          className={variantesBotao({ variant: "secundario" })}
        >
          {cancelar.isPending ? "Cancelando…" : "Cancelar assinatura"}
        </button>
      </div>
      <Confirmacao
        aberta={aberta}
        aoMudar={setAberta}
        titulo="Cancelar a assinatura?"
        descricao="Nenhuma nova cobrança será feita. Você usa tudo até o fim do período pago; depois a conta fica em somente leitura."
        textoConfirmar="Cancelar assinatura"
        textoCancelar="Manter assinatura"
        variante="perigo"
        aoConfirmar={() => {
          setErro(null);
          cancelar.mutate(undefined, {
            onError: (falha) =>
              setErro(
                falha instanceof ApiErro && falha.status !== 503
                  ? falha.mensagem
                  : "O Asaas não respondeu. Tente de novo em um minuto.",
              ),
          });
        }}
      />
    </section>
  );
}

function Conteudo({ p }: { p: ResumoPlano }) {
  // Quem assina é o dono da conta. Pelo papel, não pela permissão: o somente leitura corta
  // gerenciar_espaco, e é justamente ali que o dono precisa pagar.
  const { papel } = useSessao();
  const dono = papel === "dono";
  const frase = fraseDaConclusao(p.conclusao, FRASES);
  const a = p.assinatura;
  const cancelavel =
    dono &&
    p.estado !== "bloqueado" &&
    p.assinatura_disponivel &&
    (a?.estado === "ativa" || a?.estado === "aguardando_pagamento");
  return (
    <>
      <CabecalhoPagina rotulo={ROTULO} titulo={TITULO} contexto={contexto(p.estado)} />
      {p.estado === "bloqueado" ? (
        <AvisoBloqueado />
      ) : p.estado === "somente_leitura" ? (
        <AvisoLeitura podeAssinar={dono} cancelada={a?.estado === "cancelada"} />
      ) : (
        frase && <FaixaConclusao frase={frase} />
      )}
      {p.estado === "demonstracao" ? <ComparePlanos p={p} /> : <CartaoIntelligence p={p} />}
      {(p.estado === "demonstracao" || p.estado === "somente_leitura") && dono && <Assinar p={p} />}
      <Faturas faturas={p.faturas} podePagar={dono && p.estado !== "bloqueado"} />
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
      {cancelavel && <CancelarAssinatura />}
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
